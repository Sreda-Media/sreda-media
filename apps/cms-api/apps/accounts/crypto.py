"""Криптографические примитивы приглашений и PKCE (спека §§ 2–3)."""

import base64
import hashlib
import secrets

TOKEN_BYTES = 32  # 256 бит энтропии
VERIFIER_BYTES = 64


def generate_invite_token() -> str:
    """Случайный opaque-токен; в БД сохраняется только digest."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def digest_invite_token(raw_token: str) -> str:
    """SHA-256 digest для поиска приглашения без хранения raw-токена."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_pkce() -> tuple[str, str]:
    """Вернуть (verifier, challenge) для PKCE S256."""
    verifier = secrets.token_urlsafe(VERIFIER_BYTES)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


def generate_state() -> str:
    """Одноразовый state попытки входа."""
    return secrets.token_urlsafe(TOKEN_BYTES)


def generate_nonce() -> str:
    """Одноразовый nonce ID token."""
    return secrets.token_urlsafe(TOKEN_BYTES)
