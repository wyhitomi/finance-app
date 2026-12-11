"""Token generation/hashing and symmetric encryption of secrets at rest."""

import base64
import hashlib
import os
import secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.config import get_settings


def new_token(prefix: str = "") -> str:
    """Random URL-safe token (256 bits)."""
    return prefix + secrets.token_urlsafe(32)


def hash_token(token: str) -> bytes:
    """Tokens are stored only as SHA-256; they are high-entropy so no salt is needed."""
    return hashlib.sha256(token.encode()).digest()


def _key() -> bytes:
    raw = get_settings().encryption_key
    try:
        key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
    except ValueError as exc:
        raise RuntimeError("FINAPP_ENCRYPTION_KEY is not valid base64") from exc
    if len(key) != 32:
        raise RuntimeError("FINAPP_ENCRYPTION_KEY must decode to 32 bytes")
    return key


def encrypt(plaintext: bytes, context: bytes) -> bytes:
    """AES-256-GCM; `context` is bound as associated data (e.g. the user id)."""
    nonce = os.urandom(12)
    return nonce + AESGCM(_key()).encrypt(nonce, plaintext, context)


def decrypt(blob: bytes, context: bytes) -> bytes:
    return AESGCM(_key()).decrypt(blob[:12], blob[12:], context)
