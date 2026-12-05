"""Адаптер Telegram Login OIDC: discovery, PKCE, обмен кода, проверка ID token.

Authlib/joserfc + httpx (Q3). Discovery и JWKS берутся только у доверенного
issuer из typed config; raw SDK-ответ не покидает адаптер.
"""

import base64
import json
from typing import Any, final
from urllib.parse import urlencode

import httpx
from joserfc import jwk, jwt
from joserfc.errors import JoseError, MissingKeyError
from structlog.stdlib import get_logger

from apps.accounts.exceptions import IdentityVerificationError, ProviderUnavailableError
from apps.accounts.ports import Clock, VerifiedIdentity
from config.runtime import AppSettings

_SCOPE = "openid profile"
_ALGORITHMS = ("RS256",)
_CLOCK_SKEW_SECONDS = 60
_HTTP_CLIENT_ERROR = 400
_HTTP_SERVER_ERROR = 500
_METADATA_TTL_SECONDS = 3600
_JWKS_TTL_SECONDS = 3600
_MAX_TELEGRAM_ID = (1 << 63) - 1
_MAX_TELEGRAM_ID_DIGITS = len(str(_MAX_TELEGRAM_ID))
_logger = get_logger("cms.auth")


def _token_kid(id_token: str) -> str | None:
    """Прочитать kid из заголовка JWT без проверки подписи (для ротации JWKS)."""
    try:
        header = id_token.split(".", 1)[0]
        padded = header + "=" * (-len(header) % 4)
        decoded = json.loads(base64.urlsafe_b64decode(padded))
    except ValueError, TypeError:
        return None
    kid = decoded.get("kid") if isinstance(decoded, dict) else None
    return kid if isinstance(kid, str) else None


@final
class TelegramOidcAdapter:
    """Сетевой адаптер OIDC в APP-scope: HTTP-клиент переиспользуется."""

    def __init__(self, settings: AppSettings, clock: Clock, client: httpx.AsyncClient | None = None) -> None:
        self._settings = settings
        self._clock = clock
        self._client = client or httpx.AsyncClient(timeout=httpx.Timeout(10.0, connect=5.0))
        self._metadata: dict[str, Any] | None = None
        self._metadata_at = 0
        self._key_set: jwk.KeySet | None = None
        self._key_set_at = 0

    async def aclose(self) -> None:
        """Закрыть HTTP-клиент при shutdown контейнера."""
        await self._client.aclose()

    async def build_authorization_url(self, *, state: str, nonce: str, code_challenge: str) -> str:
        """Собрать URL согласия с PKCE S256 и одноразовыми state/nonce."""
        metadata = await self._load_metadata()
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self._settings.telegram_oidc_client_id,
                "redirect_uri": self._settings.telegram_oidc_redirect_uri,
                "scope": _SCOPE,
                "state": state,
                "nonce": nonce,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
        )
        return f"{metadata['authorization_endpoint']}?{query}"

    async def exchange_code(self, *, code: str, code_verifier: str, nonce: str) -> VerifiedIdentity:
        """Обменять код вне бизнес-транзакции и вернуть проверенную identity."""
        metadata = await self._load_metadata()
        try:
            response = await self._client.post(
                metadata["token_endpoint"],
                data={
                    "grant_type": "authorization_code",
                    "code": code,
                    "redirect_uri": self._settings.telegram_oidc_redirect_uri,
                    "client_id": self._settings.telegram_oidc_client_id,
                    "code_verifier": code_verifier,
                },
                auth=(
                    self._settings.telegram_oidc_client_id,
                    self._settings.telegram_oidc_client_secret.get_secret_value(),
                ),
            )
        except httpx.HTTPError as exc:
            _logger.warning("telegram_token_connection_failed", cause=type(exc).__name__)
            raise ProviderUnavailableError from exc

        if response.status_code >= _HTTP_SERVER_ERROR:
            _logger.warning("telegram_token_http_error", upstream_status=response.status_code)
            raise ProviderUnavailableError
        if response.status_code >= _HTTP_CLIENT_ERROR:
            _logger.warning("telegram_token_http_error", upstream_status=response.status_code)
            raise IdentityVerificationError
        try:
            id_token = response.json()["id_token"]
        except (ValueError, KeyError, TypeError) as exc:
            raise IdentityVerificationError from exc
        if not isinstance(id_token, str) or not id_token:
            _logger.warning("telegram_token_invalid_id_token")
            raise IdentityVerificationError

        claims = await self._verify_id_token(id_token, nonce=nonce)
        return VerifiedIdentity(
            subject=claims["sub"],
            issuer=claims["iss"],
            telegram_id=claims["telegram_id"],
            name=claims["name"],
            preferred_username=claims["preferred_username"],
        )

    async def _verify_id_token(self, id_token: str, *, nonce: str) -> dict[str, Any]:
        """Проверить подпись по JWKS, iss/aud/срок/nonce и обязательные claims."""
        key_set = await self._load_key_set()
        kid = _token_kid(id_token)
        if kid is not None and kid not in {getattr(key, "kid", None) for key in key_set.keys}:
            # Ротация JWKS: один контролируемый refetch при неизвестном kid.
            key_set = await self._load_key_set(force_refresh=True)
        try:
            token = jwt.decode(id_token, key_set, algorithms=_ALGORITHMS)
            registry = jwt.JWTClaimsRegistry(
                now=self._clock.timestamp(),
                leeway=_CLOCK_SKEW_SECONDS,
                iss={"essential": True, "value": self._settings.telegram_oidc_issuer},
                aud={"essential": True, "value": self._settings.telegram_oidc_client_id},
                exp={"essential": True},
                iat={"essential": True},
                sub={"essential": True},
                nonce={"essential": True, "value": nonce},
            )
            registry.validate(token.claims)
        except JoseError as exc:
            raise IdentityVerificationError from exc

        claims = token.claims
        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            _logger.warning("telegram_id_token_invalid_claim", claim="sub")
            raise IdentityVerificationError
        # Q9: Telegram документирует числовой `id` из scope profile.
        raw_id = claims.get("id")
        if (
            isinstance(raw_id, str)
            and len(raw_id) <= _MAX_TELEGRAM_ID_DIGITS
            and raw_id.isascii()
            and raw_id.isdecimal()
        ):
            raw_id = int(raw_id)
        if isinstance(raw_id, bool) or not isinstance(raw_id, int) or not 0 < raw_id <= _MAX_TELEGRAM_ID:
            _logger.warning(
                "telegram_id_token_invalid_claim",
                claim="id",
                claim_present="id" in claims,
                claim_type=type(claims.get("id")).__name__,
            )
            raise IdentityVerificationError
        return {
            "sub": subject,
            "iss": claims["iss"],
            "telegram_id": raw_id,
            "name": str(claims.get("name") or ""),
            "preferred_username": str(claims.get("preferred_username") or ""),
        }

    async def _load_metadata(self) -> dict[str, Any]:
        """Discovery только с доверенного issuer из конфигурации (с TTL)."""
        if self._metadata is not None and self._metadata_at + _METADATA_TTL_SECONDS > self._clock.timestamp():
            return self._metadata
        issuer = self._settings.telegram_oidc_issuer.rstrip("/")
        try:
            response = await self._client.get(f"{issuer}/.well-known/openid-configuration")
            response.raise_for_status()
            metadata = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderUnavailableError from exc
        if not isinstance(metadata, dict):
            raise ProviderUnavailableError
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri", "issuer"):
            if not isinstance(metadata.get(key), str):
                raise ProviderUnavailableError
        if metadata["issuer"].rstrip("/") != issuer:
            raise IdentityVerificationError
        self._metadata = metadata
        self._metadata_at = self._clock.timestamp()
        return metadata

    async def _load_key_set(self, *, force_refresh: bool = False) -> jwk.KeySet:
        """JWKS доверенного issuer с TTL и контролируемым обновлением."""
        if (
            self._key_set is not None
            and not force_refresh
            and self._key_set_at + _JWKS_TTL_SECONDS > self._clock.timestamp()
        ):
            return self._key_set
        metadata = await self._load_metadata()
        try:
            response = await self._client.get(metadata["jwks_uri"])
            response.raise_for_status()
            self._key_set = jwk.KeySet.import_key_set(response.json())
        except httpx.HTTPError as exc:
            # Недоступность JWKS — это 503 провайдера, а не невалидная identity.
            raise ProviderUnavailableError from exc
        except (ValueError, MissingKeyError, JoseError) as exc:
            raise IdentityVerificationError from exc
        self._key_set_at = self._clock.timestamp()
        return self._key_set
