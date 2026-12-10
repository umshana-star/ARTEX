"""AES-GCM encryption for write-only secret settings.

The key comes from ARTEX_EVIDENCE_KEY (64 hex chars). When it is not set, a key
file is created once with 0600 permissions next to the backend so local use does
not silently store plaintext. Secrets are never logged and never returned.
"""
from __future__ import annotations

import base64
import os
import secrets as _secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from ..config import get_settings


def _key() -> bytes:
    settings = get_settings()
    raw = settings.evidence_key
    if raw:
        try:
            key = bytes.fromhex(raw)
        except ValueError:
            key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        if len(key) != 32:
            raise RuntimeError("ARTEX_EVIDENCE_KEY must decode to 32 bytes")
        return key

    path = settings.secret_key_file
    if os.path.exists(path):
        with open(path, "rb") as fh:
            return fh.read()
    key = _secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(key)
    return key


def encrypt_secret(value: str) -> str:
    nonce = _secrets.token_bytes(12)
    ct = AESGCM(_key()).encrypt(nonce, value.encode("utf-8"), None)
    return base64.urlsafe_b64encode(nonce + ct).decode("ascii")


def decrypt_secret(blob: str) -> str:
    raw = base64.urlsafe_b64decode(blob.encode("ascii"))
    return AESGCM(_key()).decrypt(raw[:12], raw[12:], None).decode("utf-8")


def hint_for(value: str) -> str:
    """Only enough to recognise the key: last four characters."""
    return f"…{value[-4:]}" if len(value) >= 4 else "set"
