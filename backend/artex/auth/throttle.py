"""In-process login throttling.

Limits repeated failed logins per username + client IP. This is a single-process
guard (documented in docs/SECURITY.md): with multiple API workers each process
keeps its own counters. PBKDF2 still protects the stored passwords; this guard
protects the online login path.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass

from ..config import get_settings


@dataclass
class _Entry:
    failures: int = 0
    first_failure: float = 0.0
    locked_until: float = 0.0


class LoginThrottle:
    def __init__(self, max_attempts: int = 5, window_seconds: int = 300,
                 lockout_seconds: int = 300) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.lockout_seconds = lockout_seconds
        self._entries: dict[str, _Entry] = {}
        self._lock = threading.Lock()

    def retry_after(self, key: str) -> int:
        """Seconds the caller must wait, or 0 if a login may be tried now."""
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return 0
            if entry.locked_until > now:
                return max(1, int(entry.locked_until - now + 0.999))
            # Window elapsed: forget the old failures.
            if entry.first_failure and now - entry.first_failure > self.window_seconds:
                del self._entries[key]
            return 0

    def fail(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            entry = self._entries.get(key)
            if entry is None or (entry.first_failure
                                 and now - entry.first_failure > self.window_seconds):
                entry = _Entry(failures=0, first_failure=now)
                self._entries[key] = entry
            entry.failures += 1
            if entry.failures >= self.max_attempts:
                entry.locked_until = now + self.lockout_seconds

    def reset(self, key: str) -> None:
        with self._lock:
            self._entries.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._entries.clear()


_s = get_settings()
_login_throttle = LoginThrottle(
    max_attempts=_s.login_max_attempts,
    window_seconds=_s.login_window_seconds,
    lockout_seconds=_s.login_lockout_seconds,
)


def get_login_throttle() -> LoginThrottle:
    return _login_throttle
