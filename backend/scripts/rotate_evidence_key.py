"""Re-encrypt stored evidence and captured bodies with the active key.

Use this after you change ARTEX_EVIDENCE_KEY: rows written with the old key stop
opening with the new one, so they must be rotated first.

Run (from backend/):

    . .venv/bin/activate
    ARTEX_EVIDENCE_KEY=<new key hex> python scripts/rotate_evidence_key.py \
        --old-key-file /path/to/old.key [--dry-run]

The new key is always the active one (ARTEX_EVIDENCE_KEY, or the dev key file).
The old key is read from --old-key (hex) or --old-key-file. Keep the old key
until the counts show every row was re-encrypted.
"""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from artex.db import SessionLocal  # noqa: E402
from artex.security.crypto import (  # noqa: E402
    load_key,
    rotate_keys,
)


def _read_old_key(args) -> bytes:
    if args.old_key:
        return bytes.fromhex(args.old_key)
    with open(args.old_key_file, "rb") as fh:
        raw = fh.read().strip()
    if len(raw) == 64:
        try:
            return bytes.fromhex(raw.decode("ascii"))
        except ValueError:
            pass
    if len(raw) != 32:
        raise SystemExit("the old key file must hold 32 raw bytes or 64 hex characters")
    return raw


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-key", help="old key as 64 hex characters")
    parser.add_argument("--old-key-file", help="file holding the old key")
    parser.add_argument("--dry-run", action="store_true",
                        help="count what would change, write nothing")
    args = parser.parse_args()
    if not args.old_key and not args.old_key_file:
        raise SystemExit("pass --old-key or --old-key-file")
    old_key = _read_old_key(args)
    new_key = load_key()
    if old_key == new_key:
        raise SystemExit("the old key and the active key are the same; nothing to rotate")
    with SessionLocal() as session:
        counts = rotate_keys(session, old_key, new_key, dry_run=args.dry_run)
    print(("would rotate " if args.dry_run else "rotated ") + str(counts))
    if counts["unreadable"]:
        print(f"WARNING: {counts['unreadable']} rows could not be opened with the "
              "old key and were left unchanged", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
