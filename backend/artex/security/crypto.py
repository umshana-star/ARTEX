"""Evidence encryption at rest (AES-GCM).

Every stored body or evidence payload is written as an envelope:

    v1:<key id>:<base64url(nonce || ciphertext)>

The key id is the first 12 hex characters of SHA-256 over the key. It lets a row
be checked against the active key, so a wrong key fails with a clear error and a
key rotation can tell old rows from new ones.

The key comes from ARTEX_EVIDENCE_KEY. In dev and test a 0600 key file is created
once. In production a missing key is a startup error, never a silent fallback.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import secrets as _secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import Text, text
from sqlalchemy.types import TypeDecorator

from ..config import Settings, get_settings

PREFIX = "v1"
AAD = b"artex-evidence-v1"
KEY_ID_LEN = 12


class EvidenceKeyError(RuntimeError):
    """The key is missing or malformed. Raised at startup in production."""


class DecryptionError(RuntimeError):
    """The stored value can not be opened with the active key."""


# --------------------------------------------------------------------- key ---

def _decode_key(raw: str) -> bytes:
    try:
        key = bytes.fromhex(raw)
    except ValueError:
        try:
            key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        except (ValueError, binascii.Error) as exc:
            raise EvidenceKeyError("ARTEX_EVIDENCE_KEY is not valid hex or base64") from exc
    if len(key) != 32:
        raise EvidenceKeyError("ARTEX_EVIDENCE_KEY must decode to 32 bytes")
    return key


def _file_key(path: str) -> bytes:
    if os.path.exists(path):
        with open(path, "rb") as fh:
            key = fh.read()
        if len(key) != 32:
            raise EvidenceKeyError(f"the key file {path} must hold 32 bytes")
        return key
    key = _secrets.token_bytes(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(key)
    return key


def key_from_settings(settings: Settings) -> bytes:
    if settings.evidence_key:
        return _decode_key(settings.evidence_key)
    if settings.env == "prod":
        raise EvidenceKeyError(
            "ARTEX_EVIDENCE_KEY is required when ARTEX_ENV=prod: evidence and "
            "captured bodies can not be written without it")
    return _file_key(settings.secret_key_file)


def load_key() -> bytes:
    """The active evidence key. Read on every call, so a test can swap it."""
    return key_from_settings(get_settings())


def key_id(key: bytes) -> str:
    return hashlib.sha256(key).hexdigest()[:KEY_ID_LEN]


def check_startup_key(settings: Settings | None = None) -> None:
    """Refuse to start in production without a key. Dev and test may use the file."""
    key_from_settings(settings or get_settings())


# ---------------------------------------------------------------- encrypt ---

def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii")


def _b64d(raw: str) -> bytes:
    return base64.urlsafe_b64decode(raw.encode("ascii"))


def encrypt_text(plain: str, key: bytes | None = None, aad: bytes = AAD) -> str:
    k = key or load_key()
    nonce = _secrets.token_bytes(12)
    ct = AESGCM(k).encrypt(nonce, plain.encode("utf-8"), aad)
    return f"{PREFIX}:{key_id(k)}:{_b64e(nonce + ct)}"


def is_envelope(blob: str | None) -> bool:
    return isinstance(blob, str) and blob.startswith(f"{PREFIX}:")


def decrypt_text(blob: str, key: bytes | None = None, aad: bytes = AAD,
                 allow_plain: bool = False) -> str | None:
    """Open an envelope. A wrong key raises DecryptionError, never garbage."""
    if blob is None:
        return None
    if not is_envelope(blob):
        if allow_plain:
            return blob
        raise DecryptionError("the stored value is not an encrypted envelope")
    try:
        _, _kid, payload = blob.split(":", 2)
        raw = _b64d(payload)
    except (ValueError, binascii.Error) as exc:
        raise DecryptionError("the stored record is damaged") from exc
    k = key or load_key()
    try:
        return AESGCM(k).decrypt(raw[:12], raw[12:], aad).decode("utf-8")
    except (InvalidTag, ValueError) as exc:
        raise DecryptionError(
            "the stored record can not be decrypted with the active evidence key"
        ) from exc


def encrypt_json(value, key: bytes | None = None) -> str | None:
    if value is None:
        return None
    return encrypt_text(json.dumps(value, sort_keys=True, default=str), key=key)


def decrypt_json(blob: str | None, key: bytes | None = None):
    if blob is None:
        return None
    raw = decrypt_text(blob, key=key, allow_plain=True)
    if raw is None:
        return None
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise DecryptionError("the stored record is not valid JSON") from exc


class EncryptedText(TypeDecorator):
    """A text column written as an AES-GCM envelope, read back as plain text."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt_text(str(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return decrypt_text(value, allow_plain=True)


class EncryptedJSON(TypeDecorator):
    """A JSON document written as an AES-GCM envelope, read back as a dict.

    Plain JSON rows written before Phase 6 are still readable (allow_plain), so
    the migration needs no data rewrite to stay backward compatible.
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt_json(value)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return decrypt_json(value)


# ---------------------------------------------------------------- rotation ---

ROTATE_TARGETS = (
    ("evidence", ("data",)),
    ("http_exchanges", ("request_body", "response_body")),
)


def rotate_keys(session, old_key: bytes, new_key: bytes,
                *, dry_run: bool = False) -> dict[str, int]:
    """Re-encrypt every stored envelope from the old key to the new one.

    Raw SQL is used on purpose: it works with the envelope strings, not the ORM
    decoded values. A row that is not an envelope (legacy plaintext) is encrypted
    with the new key. A row the old key can not open is left alone and counted.
    """
    counts = {"reencrypted": 0, "legacy": 0, "unreadable": 0, "rows": 0}
    for table, columns in ROTATE_TARGETS:
        for column in columns:
            rows = session.execute(
                text(f"SELECT id, {column} FROM {table}")).all()
            for row_id, blob in rows:
                counts["rows"] += 1
                if blob is None:
                    continue
                if is_envelope(blob):
                    try:
                        plain = decrypt_text(blob, key=old_key)
                    except DecryptionError:
                        counts["unreadable"] += 1
                        continue
                else:
                    plain = blob
                    counts["legacy"] += 1
                new_blob = encrypt_text(plain, key=new_key)
                counts["reencrypted"] += 1
                if not dry_run:
                    session.execute(
                        text(f"UPDATE {table} SET {column} = :v WHERE id = :id"),
                        {"v": new_blob, "id": row_id})
    if not dry_run:
        session.commit()
    return counts
