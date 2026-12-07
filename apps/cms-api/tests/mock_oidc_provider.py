"""Состоятельный mock OIDC-провайдер для прогона реального адаптера через весь flow.

Отличие от ``FakeOidcPort``: здесь не подменяется порт, а ``TelegramOidcAdapter``
работает поверх ``httpx.MockTransport`` — discovery, JWKS и token endpoint отвечают
подписанными RS256-токенами. Проверяется, что адаптер не разваливается в связке
с контроллерами и сессиями (AC-4/AC-6 в части mock-провайдера).
"""

import base64
import hashlib
import time
from urllib.parse import parse_qs, urlsplit

import httpx
from joserfc import jwk, jwt
from pydantic import SecretStr

from apps.accounts.adapters.telegram_oidc import TelegramOidcAdapter
from apps.accounts.ports import SystemClock

ISSUER = "https://oauth.telegram.org"
CLIENT_ID = "cms-client-id"


def _settings():
    return type(
        "OidcSettings",
        (),
        {
            "telegram_oidc_client_id": CLIENT_ID,
            "telegram_oidc_client_secret": SecretStr("secret"),
            "telegram_oidc_issuer": ISSUER,
            "telegram_oidc_redirect_uri": "https://sreda.sielom.ru/api/v1/auth/telegram/callback/",
        },
    )()


class StatefulMockOidcProvider:
    """Discovery + JWKS + token endpoint с подписью и «памятью» nonce."""

    def __init__(self) -> None:
        self.key = jwk.RSAKey.generate_key(2048, parameters={"kid": "test-kid", "alg": "RS256", "use": "sig"})
        self.public = self.key.as_dict(private=False)
        self.nonce: str | None = None
        self.subject = "telegram-sub-1"
        self.telegram_id = 123456789
        self.token_status = 200
        self.paths: list[str] = []
        # PKCE: challenge приходит из authorization URL, verifier — из тела /token.
        self.code_challenge: str | None = None

    def _claims(self) -> dict:
        now = int(time.time())
        return {
            "iss": ISSUER,
            "aud": CLIENT_ID,
            "sub": self.subject,
            "id": self.telegram_id,
            "name": "Аня",
            "preferred_username": "anya",
            "nonce": self.nonce or "nonce-not-set",
            "iat": now - 10,
            "exp": now + 300,
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        """Ответить на discovery/JWKS/token как настоящий провайдер."""
        path = urlsplit(str(request.url)).path
        self.paths.append(path)
        if path.endswith("/.well-known/openid-configuration"):
            return httpx.Response(
                200,
                json={
                    "issuer": ISSUER,
                    "authorization_endpoint": f"{ISSUER}/authorize",
                    "token_endpoint": f"{ISSUER}/token",
                    "jwks_uri": f"{ISSUER}/jwks",
                },
            )
        if path.endswith("/jwks"):
            return httpx.Response(200, json={"keys": [self.public]})
        if path.endswith("/token"):
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant"})
            self._assert_token_request(request)
            token = jwt.encode({"alg": "RS256", "kid": "test-kid", "typ": "JWT"}, self._claims(), self.key)
            return httpx.Response(200, json={"id_token": token, "token_type": "Bearer"})
        return httpx.Response(404)

    def _assert_token_request(self, request: httpx.Request) -> None:
        """Проверить PKCE S256, redirect URI и HTTP Basic на стороне фикстуры."""
        form = parse_qs(request.content.decode())
        verifier = form.get("code_verifier", [""])[0]
        expected_challenge = (
            base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        )
        assert self.code_challenge is not None, "code_challenge не установлен из authorization URL"
        assert expected_challenge == self.code_challenge, "verifier не соответствует S256 challenge"
        assert form.get("redirect_uri") == ["https://sreda.sielom.ru/api/v1/auth/telegram/callback/"], (
            "неверный redirect_uri"
        )
        expected_basic = "Basic " + base64.b64encode(f"{CLIENT_ID}:secret".encode()).decode()
        assert request.headers.get("Authorization") == expected_basic, "неверная Basic-аутентификация"

    def build_adapter(self) -> TelegramOidcAdapter:
        """Собрать настоящий адаптер на MockTransport."""
        client = httpx.AsyncClient(transport=httpx.MockTransport(self.handler))
        return TelegramOidcAdapter(_settings(), SystemClock(), client)
