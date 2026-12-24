"""Automatic binary UI policy resolver (`design-first` | `no-ui`) -> UICapabilities flags.

No manual user UI-mode selection:
  - If a Change (or project domain IR) involves frontend page development
    (`has_frontend_ui: true` or any UI platform in `target_platforms`) -> `design-first`
  - Otherwise -> `no-ui`
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.domain import UICapabilities
from digoo.storage import ir_store

UI_MODES = ("design-first", "no-ui")


def normalize_ui_mode(value: str) -> str:
    raw = str(value or "").strip().lower().replace("_", "-")
    if raw in UI_MODES:
        return raw
    aliases = {
        "ui-first": "design-first",
        "none": "no-ui",
    }
    return aliases.get(raw, "")


def _ui_platforms_from(raw_platforms: Any) -> tuple[str, ...]:
    if not isinstance(raw_platforms, list):
        return ()
    return tuple(str(p).strip().lower() for p in raw_platforms if str(p).strip().lower() in ir_store.UI_PLATFORMS)


def _caps_for(has_ui: bool, *, visual_platforms: tuple[str, ...] = (), source: str) -> UICapabilities:
    if has_ui:
        return UICapabilities(
            effective_ui_mode="design-first",
            has_frontend_ui=True,
            has_visual_design=True,
            has_visual_fidelity_checks=True,
            visual_platforms=visual_platforms,
            direct_platforms=(),
            source=source,
        )
    return UICapabilities(
        effective_ui_mode="no-ui",
        has_frontend_ui=False,
        has_visual_design=False,
        has_visual_fidelity_checks=False,
        visual_platforms=(),
        direct_platforms=(),
        source=source,
    )


def resolve_ui_capabilities(root: Path, change_id: str | None = None) -> UICapabilities:
    """Automatically derive `design-first` vs `no-ui` from requirements IR.

    Resolution order:
      1. Change IR (`.digoo/ir/changes/<change-id>.json`):
         - explicit boolean `has_frontend_ui`
         - else non-empty `target_platforms` (any UI platform -> `design-first`, else `no-ui`)
         - else presence of `pages` or `ui_actions`
      2. Roadmap IR (`.digoo/ir/roadmap.json`) matching `change_id` (`has_frontend_ui` / `target_platforms`)
      3. Project Domain IR (`.digoo/ir/domain.json`) `target_platforms`
      4. Default: `no-ui`
    """
    base = Path(root)

    if change_id:
        ir_path = ir_store.change_ir_path(base, change_id)
        if ir_path.is_file():
            try:
                cidoc = json.loads(ir_path.read_text(encoding="utf-8"))
                if isinstance(cidoc, dict):
                    ui_plats = _ui_platforms_from(cidoc.get("target_platforms"))
                    explicit = cidoc.get("has_frontend_ui")
                    if isinstance(explicit, bool):
                        return _caps_for(
                            explicit,
                            visual_platforms=ui_plats if explicit else (),
                            source="change-ir:has_frontend_ui",
                        )
                    raw_plats = cidoc.get("target_platforms")
                    if isinstance(raw_plats, list) and any(str(p).strip() for p in raw_plats):
                        return _caps_for(
                            bool(ui_plats),
                            visual_platforms=ui_plats,
                            source="change-ir:target_platforms",
                        )
                    if cidoc.get("pages") or cidoc.get("ui_actions"):
                        return _caps_for(True, visual_platforms=ui_plats, source="change-ir:pages")
            except Exception:
                pass

        rm_path = ir_store.roadmap_ir_path(base)
        if rm_path.is_file():
            try:
                rmdoc = json.loads(rm_path.read_text(encoding="utf-8"))
                matched = next(
                    (c for c in (rmdoc.get("changes") or []) if isinstance(c, dict) and c.get("id") == change_id),
                    None,
                )
                if matched:
                    ui_plats = _ui_platforms_from(matched.get("target_platforms"))
                    explicit = matched.get("has_frontend_ui")
                    if isinstance(explicit, bool):
                        return _caps_for(
                            explicit,
                            visual_platforms=ui_plats if explicit else (),
                            source="roadmap-ir:has_frontend_ui",
                        )
                    raw_plats = matched.get("target_platforms")
                    if isinstance(raw_plats, list) and any(str(p).strip() for p in raw_plats):
                        return _caps_for(
                            bool(ui_plats),
                            visual_platforms=ui_plats,
                            source="roadmap-ir:target_platforms",
                        )
            except Exception:
                pass

    dom_path = ir_store.domain_ir_path(base)
    if dom_path.is_file():
        try:
            dom = json.loads(dom_path.read_text(encoding="utf-8"))
            if isinstance(dom, dict):
                raw_plats = dom.get("target_platforms")
                if isinstance(raw_plats, list) and any(str(p).strip() for p in raw_plats):
                    ui_plats = _ui_platforms_from(raw_plats)
                    return _caps_for(
                        bool(ui_plats),
                        visual_platforms=ui_plats,
                        source="domain-ir:target_platforms",
                    )
        except Exception:
            pass

    return _caps_for(False, source="default")
