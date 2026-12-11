"""AES-GCM encryption for write-only secret settings.

The key comes from ARTEX_EVIDENCE_KEY (64 hex chars). When it is not set, a key
file is created once with 0600 permissions next to the backend so local use does
not silently store plaintext. Secrets are never logged and never returned.
"""
from __future__ import annotations

import base64
import secrets as _secrets

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .crypto import load_key as _key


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
