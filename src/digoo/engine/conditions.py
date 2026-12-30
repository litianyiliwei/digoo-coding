"""Single source of truth for workflow `when` condition flags and evaluation."""
from __future__ import annotations

from pathlib import Path

from digoo.storage import ir_store

KNOWN_CONDITIONS: frozenset[str] = frozenset(
    {
        "has_frontend_ui",
        "has_api",
        "has_quality_gates",
        "has_governance_ir",
    }
)


def resolve_flags(
    root: Path,
    change_id: str | None = None,
    *,
    has_frontend_ui: bool | None = None,
) -> dict[str, bool]:
    """Compute canonical condition flags used by DAG, gates, handoff, guard, and context."""
    base = Path(root)
    ui_flag = (
        has_frontend_ui
        if has_frontend_ui is not None
        else ir_store.change_has_frontend_ui(base, change_id)
    )
    return {
        "has_frontend_ui": bool(ui_flag),
        "has_api": bool(ir_store.change_has_api(base, change_id)),
        "has_quality_gates": (base / "docs" / "architecture" / "quality-gates.json").is_file(),
        "has_governance_ir": ir_store.governance_ir_path(base).is_file(),
    }


def is_active(when: str | None, flags: dict[str, bool]) -> bool:
    """Return True when an optional `when` condition is unset or evaluates truthy."""
    if not when:
        return True
    return bool(flags.get(when, False))
