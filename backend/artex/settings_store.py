"""Stored safe settings, read by the running system (not just the API).

Phase 4 stored these groups. Phase 5 makes the runtime read them: the job queue
uses `workers.concurrency`, runners check `budgets`, the Trinity run path reads
`approval_policy`, and the router is built from the enabled `ai_providers`.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .models import AppSetting

DEFAULTS: dict[str, dict] = {
    "ai_providers": {"items": []},
    "workers": {"concurrency": 2},
    "budgets": {"monthly_usd": 100.0, "per_assessment_usd": 20.0,
                "max_tokens_per_task": 4000, "max_tasks_per_run": 20},
    "approval_policy": {"require_operator_for_writes": True,
                        "require_confirmation": True,
                        "allowed_intensities": ["passive", "safe"]},
    "scope_rules": {"default_intensity": "safe", "deny_private_ranges": True,
                    "allowed_ports": [80, 443], "max_targets": 20},
    "noise_profile": {"level": "low", "rate_limit_per_second": 2.0,
                      "timeout_seconds": 10},
}

SETTING_GROUPS = tuple(DEFAULTS)


def get_group(session: Session, key: str) -> dict:
    row = session.get(AppSetting, key)
    if row is None or not row.value:
        return dict(DEFAULTS[key])
    value = dict(row.value)
    if key == "ai_providers" and "items" in value:
        # The API stores the list wrapped; readers want the list itself.
        return {**value, "items": value["items"]}
    return value


def providers(session: Session) -> list[dict]:
    value = get_group(session, "ai_providers")
    items = value.get("items", value if isinstance(value, list) else [])
    return [p for p in items if p.get("enabled", True)]


def concurrency(session: Session) -> int:
    try:
        return max(1, min(16, int(get_group(session, "workers")["concurrency"])))
    except (KeyError, TypeError, ValueError):
        return 2


def budgets(session: Session) -> dict:
    return get_group(session, "budgets")


def approval_policy(session: Session) -> dict:
    return get_group(session, "approval_policy")


def scope_rules(session: Session) -> dict:
    return get_group(session, "scope_rules")
