"""Unified 5-strategy UI policy resolver -> UICapabilities flags."""
from __future__ import annotations

import json
from pathlib import Path

from digoo.domain import UICapabilities
from digoo.storage import ir_store, state_store

UI_MODES = (
    "design-first",
    "design-prototype-reuse",
    "requirements-direct",
    "mixed",
    "no-ui",
)

DEFAULT_MIXED_VISUAL_PLATFORMS = frozenset({"app", "android", "ios", "harmonyos", "mini-program", "h5"})
DEFAULT_MIXED_DIRECT_PLATFORMS = frozenset({"web", "desktop", "pda"})


def normalize_ui_mode(value: str) -> str:
    raw = str(value or "").strip().lower().replace("_", "-")
    if raw in UI_MODES:
        return raw
    aliases = {
        "ui-first": "design-first",
        "prototype-reuse": "design-prototype-reuse",
        "direct": "requirements-direct",
        "hybrid": "mixed",
        "none": "no-ui",
    }
    return aliases.get(raw, "")


def resolve_ui_capabilities(root: Path, change_id: str | None = None) -> UICapabilities:
    """Resolve effective UI capabilities for the project or a specific Change."""
    base = Path(root)
    mode = ""
    platform_modes: dict[str, str] = {}
    source = "default"

    # 1. Project state ui_mode
    if state_store.has_state(base):
        try:
            proj = state_store.load_project_state(base)
            m = normalize_ui_mode(str(proj.get("ui_mode") or ""))
            if m:
                mode = m
                source = "project-state"
            if isinstance(proj.get("ui_platform_modes"), dict):
                platform_modes = {
                    str(k).lower(): normalize_ui_mode(str(v))
                    for k, v in proj["ui_platform_modes"].items()
                    if normalize_ui_mode(str(v))
                }
        except Exception:
            pass

    # 2. Baseline manifest fallback
    manifest = base / "docs" / "architecture" / "baseline-manifest.json"
    if not mode and manifest.is_file():
        try:
            mdoc = json.loads(manifest.read_text(encoding="utf-8"))
            m = normalize_ui_mode(str((mdoc or {}).get("ui_mode") or ""))
            if m:
                mode = m
                source = "baseline-manifest"
        except Exception:
            pass

    # 3. Per-Change override (change state or Change IR)
    change_platforms: list[str] = []
    if change_id:
        cpath = state_store.change_state_path(base, change_id)
        if cpath.is_file():
            try:
                cdoc = state_store.load_change_state(base, change_id)
                m = normalize_ui_mode(str(cdoc.get("ui_mode_override") or ""))
                if m:
                    mode = m
                    source = "change-state"
            except Exception:
                pass
        ir_path = ir_store.change_ir_path(base, change_id)
        if ir_path.is_file():
            try:
                cidoc = json.loads(ir_path.read_text(encoding="utf-8"))
                m = normalize_ui_mode(str((cidoc or {}).get("ui_mode") or ""))
                if m:
                    mode = m
                    source = "change-ir"
                change_platforms = [str(p).lower() for p in (cidoc.get("target_platforms") or [])]
            except Exception:
                pass

    if not mode:
        mode = "design-first"

    if mode == "no-ui":
        return UICapabilities(
            effective_ui_mode="no-ui",
            has_frontend_ui=False,
            has_visual_design=False,
            has_visual_fidelity_checks=False,
            source=source,
        )

    if mode == "requirements-direct":
        return UICapabilities(
            effective_ui_mode="requirements-direct",
            has_frontend_ui=True,
            has_visual_design=False,
            has_visual_fidelity_checks=False,
            direct_platforms=tuple(p for p in change_platforms if p in ir_store.UI_PLATFORMS),
            source=source,
        )

    if mode == "design-prototype-reuse":
        return UICapabilities(
            effective_ui_mode="design-prototype-reuse",
            has_frontend_ui=True,
            has_visual_design=True,
            has_visual_fidelity_checks=False,
            visual_platforms=tuple(p for p in change_platforms if p in ir_store.UI_PLATFORMS),
            source=source,
        )

    if mode == "mixed":
        ui_plats = [p for p in change_platforms if p in ir_store.UI_PLATFORMS]
        if not ui_plats and not change_platforms:
            # Project-level default when no change platforms yet
            return UICapabilities(
                effective_ui_mode="mixed",
                has_frontend_ui=True,
                has_visual_design=True,
                has_visual_fidelity_checks=True,
                visual_platforms=tuple(sorted(DEFAULT_MIXED_VISUAL_PLATFORMS)),
                direct_platforms=tuple(sorted(DEFAULT_MIXED_DIRECT_PLATFORMS)),
                source=source,
            )
        if not ui_plats:
            return UICapabilities(
                effective_ui_mode="no-ui",
                has_frontend_ui=False,
                has_visual_design=False,
                has_visual_fidelity_checks=False,
                source=f"{source}:non-ui-platforms",
            )
        visual: list[str] = []
        direct: list[str] = []
        fidelity = False
        for p in ui_plats:
            pm = platform_modes.get(p) or ("design-first" if p in DEFAULT_MIXED_VISUAL_PLATFORMS else "requirements-direct")
            if pm in ("design-first", "design-prototype-reuse"):
                visual.append(p)
                if pm == "design-first":
                    fidelity = True
            else:
                direct.append(p)
        return UICapabilities(
            effective_ui_mode="mixed",
            has_frontend_ui=True,
            has_visual_design=bool(visual),
            has_visual_fidelity_checks=fidelity,
            visual_platforms=tuple(visual),
            direct_platforms=tuple(direct),
            source=source,
        )

    # Default: design-first
    if change_platforms and not any(p in ir_store.UI_PLATFORMS for p in change_platforms):
        return UICapabilities(
            effective_ui_mode="no-ui",
            has_frontend_ui=False,
            has_visual_design=False,
            has_visual_fidelity_checks=False,
            source=f"{source}:non-ui-platforms",
        )
    return UICapabilities(
        effective_ui_mode="design-first",
        has_frontend_ui=True,
        has_visual_design=True,
        has_visual_fidelity_checks=True,
        visual_platforms=tuple(p for p in change_platforms if p in ir_store.UI_PLATFORMS),
        source=source,
    )
