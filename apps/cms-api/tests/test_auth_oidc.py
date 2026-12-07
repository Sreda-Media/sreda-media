"""AC-4: контракт проверки OIDC identity на локальной фикстуре с подписанными токенами."""

import asyncio
from datetime import UTC, datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from joserfc import jwk, jwt
from pydantic import SecretStr

from apps.accounts.adapters.telegram_oidc import TelegramOidcAdapter
from apps.accounts.exceptions import IdentityVerificationError, ProviderUnavailableError
from tests.conftest import FixedClock

ISSUER = "https://oauth.telegram.org"
CLIENT_ID = "cms-client-id"
CLOCK = FixedClock(datetime(2026, 12, 4, 12, 0, tzinfo=UTC))


class KeyPair:
    """Локальная пара RSA-ключей и JWKS доверенного issuer."""

    def __init__(self, kid: str = "test-kid") -> None:
        self.kid = kid
        self.private = jwk.RSAKey.generate_key(2048, parameters={"kid": kid, "alg": "RS256", "use": "sig"})
        self.public = self.private.as_dict(private=False)

    def sign(self, claims: dict) -> str:
        return jwt.encode({"alg": "RS256", "kid": self.kid, "typ": "JWT"}, claims, self.private)


def make_settings(**overrides):
    """Typed-конфиг адаптера без чтения глобальных settings."""
    values = {
        "telegram_oidc_client_id": CLIENT_ID,
        "telegram_oidc_client_secret": SecretStr("secret"),
        "telegram_oidc_issuer": ISSUER,
        "telegram_oidc_redirect_uri": "https://sreda.sielom.ru/api/v1/auth/telegram/callback/",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def valid_claims(keys: KeyPair, **overrides) -> dict:
    base = {
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "sub": "telegram-sub-1",
        "id": 123456789,
        "name": "Аня",
        "preferred_username": "anya",
        "nonce": "nonce-1",
        "iat": CLOCK.timestamp() - 10,
        "exp": CLOCK.timestamp() + 300,
    }
    base.update(overrides)
    return base


def make_adapter(*, keys: KeyPair, claims: dict | None = None, token_status: int = 200, issuer: str = ISSUER):
    """Собрать адаптер на MockTransport с discovery, JWKS и token endpoint."""
    claims = claims if claims is not None else valid_claims(keys)
    metadata = {
        "issuer": issuer,
        "authorization_endpoint": f"{ISSUER}/authorize",
        "token_endpoint": f"{ISSUER}/token",
        "jwks_uri": f"{ISSUER}/jwks",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = urlsplit(str(request.url)).path
        if path.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, json=metadata)
        if path.endswith("/jwks"):
            return httpx.Response(200, json={"keys": [keys.public]})
        if path.endswith("/token"):
            assert parse_qs(request.content.decode("ascii"))["client_id"] == [CLIENT_ID]
            if token_status != 200:
                return httpx.Response(token_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"id_token": keys.sign(claims), "token_type": "Bearer"})
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return TelegramOidcAdapter(make_settings(), CLOCK, client)


def run(coro):
    return asyncio.run(coro)


def test_authorization_url_contains_pkce_state_and_nonce():
    keys = KeyPair()
    adapter = make_adapter(keys=keys)
    try:
        url = run(adapter.build_authorization_url(state="s", nonce="n", code_challenge="c"))
        query = parse_qs(urlsplit(url).query)
        assert query["response_type"] == ["code"]
        assert query["scope"] == ["openid profile"]
        assert query["code_challenge_method"] == ["S256"]
        assert query["code_challenge"] == ["c"]
        assert query["state"] == ["s"]
        assert query["nonce"] == ["n"]
        assert query["redirect_uri"] == ["https://sreda.sielom.ru/api/v1/auth/telegram/callback/"]
    finally:
        run(adapter.aclose())


def test_jwks_refreshes_when_provider_rotates_keys():
    current = KeyPair()
    jwks_loads = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal jwks_loads
        if request.url.path == "/jwks":
            jwks_loads += 1
            return httpx.Response(200, json={"keys": [current.public]})
        if request.url.path == "/token":
            return httpx.Response(200, json={"id_token": current.sign(valid_claims(current))})
        return httpx.Response(
            200,
            json={
                "issuer": ISSUER,
                "authorization_endpoint": f"{ISSUER}/authorize",
                "token_endpoint": f"{ISSUER}/token",
                "jwks_uri": f"{ISSUER}/jwks",
            },
        )

    async def verify_rotation():
        nonlocal current
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = TelegramOidcAdapter(make_settings(), CLOCK, client)
            for expected_loads in (1, 2):
                verified = await adapter.exchange_code(code="code", code_verifier="verifier", nonce="nonce-1")
                assert verified.subject == "telegram-sub-1"
                assert jwks_loads == expected_loads
                current = KeyPair(kid="rotated")

    run(verify_rotation())


@pytest.mark.parametrize(
    "overrides",
    [
        {"nonce": "other-nonce"},
        {"iss": "https://evil.example"},
        {"aud": "other-client"},
        {"exp": CLOCK.timestamp() - 3600},
        {"sub": ""},
        {"id": "not-an-int"},
        {"id": True},
        {"id": "0"},
        {"id": "9223372036854775808"},
    ],
)
def test_invalid_claims_are_rejected(overrides):
    keys = KeyPair()
    claims = valid_claims(keys, **overrides)
    adapter = make_adapter(keys=keys, claims=claims)
    try:
        with pytest.raises(IdentityVerificationError):
            run(adapter.exchange_code(code="code", code_verifier="verifier", nonce="nonce-1"))
    finally:
        run(adapter.aclose())


def test_missing_required_claim_is_rejected():
    keys = KeyPair()
    claims = valid_claims(keys)
    del claims["id"]
    adapter = make_adapter(keys=keys, claims=claims)
    try:
        with pytest.raises(IdentityVerificationError):
            run(adapter.exchange_code(code="code", code_verifier="verifier", nonce="nonce-1"))
    finally:
        run(adapter.aclose())


def test_foreign_signature_is_rejected():
    keys = KeyPair()
    attacker = KeyPair()
    claims = valid_claims(keys)
    metadata = {
        "issuer": ISSUER,
        "authorization_endpoint": f"{ISSUER}/authorize",
        "token_endpoint": f"{ISSUER}/token",
        "jwks_uri": f"{ISSUER}/jwks",
    }

    def handler(request: httpx.Request) -> httpx.Response:
        path = urlsplit(str(request.url)).path
        if path.endswith("/.well-known/openid-configuration"):
            return httpx.Response(200, json=metadata)
        if path.endswith("/jwks"):
            return httpx.Response(200, json={"keys": [keys.public]})
        return httpx.Response(200, json={"id_token": attacker.sign(claims)})

    adapter = TelegramOidcAdapter(make_settings(), CLOCK, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    try:
        with pytest.raises(IdentityVerificationError):
            run(adapter.exchange_code(code="code", code_verifier="verifier", nonce="nonce-1"))
    finally:
        run(adapter.aclose())


@pytest.mark.parametrize("status", [400, 401, 403])
def test_provider_4xx_maps_to_identity_failure(status):
    keys = KeyPair()
    adapter = make_adapter(keys=keys, token_status=status)
    try:
        with pytest.raises(IdentityVerificationError):
            run(adapter.exchange_code(code="code", code_verifier="verifier", nonce="nonce-1"))
    finally:
        run(adapter.aclose())


@pytest.mark.parametrize("status", [500, 502, 503])
def test_provider_5xx_maps_to_unavailable(status):
    keys = KeyPair()
    adapter = make_adapter(keys=keys, token_status=status)
    try:
        with pytest.raises(ProviderUnavailableError):
            run(adapter.exchange_code(code="code", code_verifier="verifier", nonce="nonce-1"))
    finally:
        run(adapter.aclose())


def test_discovery_issuer_must_match_pinned_config():
    keys = KeyPair()
    adapter = make_adapter(keys=keys, issuer="https://evil.example")
    try:
        with pytest.raises(IdentityVerificationError):
            run(adapter.exchange_code(code="code", code_verifier="verifier", nonce="nonce-1"))
    finally:
        run(adapter.aclose())


def test_network_failure_maps_to_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down", request=request)

    adapter = TelegramOidcAdapter(make_settings(), CLOCK, httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    try:
        with pytest.raises(ProviderUnavailableError):
            run(adapter.exchange_code(code="code", code_verifier="verifier", nonce="nonce-1"))
    finally:
        run(adapter.aclose())


@pytest.mark.parametrize("telegram_id", [123456789, "123456789"])
def test_valid_identity_is_typed_and_does_not_leak_raw_response(telegram_id):
    keys = KeyPair()
    adapter = make_adapter(keys=keys, claims=valid_claims(keys, id=telegram_id))
    try:
        identity = run(adapter.exchange_code(code="code", code_verifier="verifier", nonce="nonce-1"))
        assert identity.subject == "telegram-sub-1"
        assert identity.telegram_id == 123456789
        assert identity.name == "Аня"
        assert identity.preferred_username == "anya"
        assert identity.issuer == ISSUER
        assert set(identity.__dataclass_fields__) == {
            "subject",
            "issuer",
            "telegram_id",
            "name",
            "preferred_username",
        }
    finally:
        run(adapter.aclose())
