"""Build the model router from the stored, enabled provider profiles.

Proof that settings drive behaviour: a profile saved in Settings becomes a
ModelSpec in the router's registry, and the highest-priority enabled profile wins
for every role. With no enabled profile the router keeps its offline fallback.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from .. import settings_store
from .registry import ROLES, ModelRegistry, ModelSpec, default_registry
from .router import ModelRouter


def registry_from_settings(session: Session) -> ModelRegistry:
    reg = ModelRegistry()
    priority = 10
    for profile in settings_store.providers(session):
        name = str(profile.get("name", "")).strip()
        provider = profile.get("provider", "offline")
        if not name or provider not in ("offline", "claude", "modal", "openai_compatible"):
            continue
        reg.register(
            ModelSpec(
                key=f"settings:{name}",
                provider=provider,
                model_id=str(profile.get("model") or "unset-model"),
                roles=list(ROLES),
                endpoint=profile.get("base_url") or None,
                priority=priority,
                notes="enabled provider profile from Settings",
            ),
            replace=True,
        )
        priority += 1
    return reg


def settings_with_budgets(session: Session):
    """Env settings with the saved budget caps, for the router's guard."""
    from ..config import get_settings

    settings = get_settings()
    b = settings_store.budgets(session)
    try:
        settings = settings.model_copy(update={
            "budget_monthly_usd": float(b["monthly_usd"]),
            "budget_per_assessment_usd": float(b["per_assessment_usd"]),
        })
    except Exception:  # noqa: BLE001 — keep env defaults if the row is odd
        pass
    return settings


def router_for_session(session: Session) -> ModelRouter:
    """A router that reads the saved settings at call time (not at import)."""
    base = default_registry(settings_with_budgets(session))
    reg = registry_from_settings(session)
    for spec in reg.all():
        base.register(spec, replace=True)
    return ModelRouter(registry=base)
