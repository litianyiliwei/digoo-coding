"""Deterministic review packets, SHA-256 handoff manifests, and Markdown handoff renderer."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.domain import GateReport
from digoo.spec import WorkflowSpec, load_workflow_spec
from digoo.storage import ir_store, paths, state_store


def review_packet_path(root: Path, stage_id: str, change_id: str | None = None) -> Path:
    return state_store.evidence_dir(root, change_id) / f"{stage_id}-review.json"


def stage_evidence_path(root: Path, stage_id: str, change_id: str | None = None) -> Path:
    return state_store.evidence_dir(root, change_id) / f"{stage_id}.json"


def handoff_manifest_path(root: Path, from_stage: str, to_stage: str, change_id: str | None = None) -> Path:
    return state_store.evidence_dir(root, change_id) / f"handoff-{from_stage}--{to_stage}.json"


def handoff_markdown_path(root: Path, stage_id: str, change_id: str | None = None) -> Path:
    return state_store.evidence_dir(root, change_id) / f"{stage_id}-handoff.md"


def _dynamic_stage06_prototype_paths(root: Path, change_id: str | None) -> list[str]:
    """Return local workspace-relative prototype paths referenced by Change IR `design_source` / `pages[].prototype_ref`."""
    if not change_id:
        return []
    ir_path = ir_store.change_ir_path(root, change_id)
    if not ir_path.is_file():
        return []
    try:
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(ch, dict):
        return []
    refs: list[str] = []
    ds = ch.get("design_source")
    if isinstance(ds, dict):
        raw = str(ds.get("reference") or "").strip()
        if raw and not ir_store.is_external_design_ref(raw):
            refs.append(raw.split("#", 1)[0].split("?", 1)[0].rstrip("/"))
    for p in ch.get("pages") or []:
        if isinstance(p, dict):
            raw = str(p.get("prototype_ref") or "").strip()
            if raw and not ir_store.is_external_design_ref(raw):
                refs.append(raw.split("#", 1)[0].split("?", 1)[0].rstrip("/"))
    out: list[str] = []
    seen: set[str] = set()
    for r in refs:
        if r and r not in seen:
            seen.add(r)
            out.append(r)
    return out


def collect_stage_artifacts(
    root: Path,
    spec: WorkflowSpec,
    stage_id: str,
    change_id: str | None = None,
    *,
    active_flags: dict[str, bool] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Collect declared stage outputs (files and directories) with SHA-256 hashes."""
    st = spec.stages_by_id[stage_id]
    flags = active_flags or {}
    collected: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    missing: list[str] = []
    base = Path(root).resolve()

    for art in st.artifacts:
        if art.when and not flags.get(art.when, False):
            continue
        candidates = [spec.expand_path(art.path, change_id)] + [
            spec.expand_path(a, change_id) for a in art.alt_paths
        ]
        rel = next(
            (c for c in candidates if (base / c.rstrip("/")).exists()),
            candidates[0],
        )
        full = base / rel.rstrip("/")
        if not full.exists():
            if art.required:
                missing.append(rel)
            continue
        norm_rel = rel.rstrip("/")
        if norm_rel in seen_paths:
            continue
        seen_paths.add(norm_rel)
        is_dir = full.is_dir()
        entry: dict[str, Any] = {
            "path": norm_rel + ("/" if is_dir else ""),
            "is_dir": is_dir,
            "volatile": art.volatile,
            "mutable_by_design": art.mutable_by_design,
            "sha256": "" if art.volatile else paths.sha256_path(full),
        }
        collected.append(entry)

    # Stage 06: also pin custom local design_source.reference / pages[].prototype_ref
    if stage_id == "06-ui-review" and flags.get("has_frontend_ui", False):
        for ref_rel in _dynamic_stage06_prototype_paths(base, change_id):
            if ref_rel in seen_paths:
                continue
            try:
                full, safe_rel = paths.safe_resolve_under(base, ref_rel)
            except Exception:
                continue
            if not full.exists():
                missing.append(safe_rel)
                continue
            seen_paths.add(safe_rel)
            is_dir = full.is_dir()
            collected.append(
                {
                    "path": safe_rel + ("/" if is_dir else ""),
                    "is_dir": is_dir,
                    "volatile": False,
                    "mutable_by_design": False,
                    "sha256": paths.sha256_path(full),
                }
            )
    return collected, missing


def write_stage_evidence(
    root: Path,
    stage_id: str,
    reports: list[GateReport],
    artifacts: list[dict[str, Any]],
    *,
    change_id: str | None = None,
) -> Path:
    """Backward-compatible wrapper: writes the single unified `<stage-id>-review.json` packet."""
    return write_review_packet(root, stage_id, "", artifacts, reports, change_id=change_id)


def write_review_packet(
    root: Path,
    stage_id: str,
    summary: str,
    artifacts: list[dict[str, Any]],
    reports: list[GateReport],
    *,
    change_id: str | None = None,
    reviewer_focus: str = "",
) -> Path:
    from digoo import __version__
    from digoo.spec import load_workflow_spec
    import hashlib

    path = review_packet_path(root, stage_id, change_id)
    spec = load_workflow_spec()
    status = "PASS" if all(r.passed for r in reports) else "FAIL"
    clean_summary = summary.strip()
    clean_focus = reviewer_focus.strip()
    # Deterministic content hash excludes volatile timestamps (`created_at`) and `duration_ms`
    content_payload = {
        "stage_id": stage_id,
        "change_id": change_id,
        "status": status,
        "summary": clean_summary,
        "reviewer_focus": clean_focus,
        "artifacts": [
            {
                "path": a.get("path"),
                "sha256": a.get("sha256"),
                "volatile": bool(a.get("volatile")),
                "mutable_by_design": bool(a.get("mutable_by_design")),
            }
            for a in artifacts
        ],
        "checks": [
            {
                "id": r.gate_id,
                "status": r.status.value,
                "advisory": r.advisory,
                "codes": [d.code for d in r.diagnostics],
            }
            for r in reports
        ],
    }
    content_sha = hashlib.sha256(
        json.dumps(content_payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    doc: dict[str, Any] = {
        "schema_version": "2.0",
        "engine_version": __version__,
        "spec_sha256": spec.raw_sha256,
        "content_sha256": content_sha,
        "stage_id": stage_id,
        "change_id": change_id,
        "created_at": state_store.now_iso(),
        "status": status,
        "summary": clean_summary,
        "artifacts": artifacts,
        "checks": [r.to_dict() for r in reports],
    }
    if clean_focus:
        doc["reviewer_focus"] = clean_focus
    state_store.atomic_write_json(path, doc)
    return path


def verify_artifact_hashes(root: Path, artifacts: list[dict[str, Any]]) -> list[str]:
    """Fail-closed SHA-256 verification of non-volatile, non-mutable artifacts."""
    errors: list[str] = []
    base = Path(root).resolve()
    for item in artifacts:
        rel = str(item.get("path") or "")
        try:
            full, _ = paths.safe_resolve_under(base, rel)
        except Exception as exc:
            errors.append(f"Unsafe artifact path {rel!r}: {exc}")
            continue
        if not full.exists():
            errors.append(f"Missing pinned artifact: {rel}")
            continue
        if item.get("volatile") or item.get("mutable_by_design"):
            continue
        expected = str(item.get("sha256") or "")
        actual = paths.sha256_path(full)
        if expected and actual != expected:
            # Allow baseline-manifest.json when it matches the authoritative FROZEN baseline pin
            # (freeze_baseline updates status/frozen_at immediately after Stage 03 approval,
            # and amend-baseline legitimately advances the frozen manifest_sha256).
            if rel == "docs/architecture/baseline-manifest.json" and state_store.has_state(base):
                try:
                    proj = state_store.load_project_state(base)
                    bl = proj.get("baseline") or {}
                    if (
                        str(bl.get("status") or "").upper() == "FROZEN"
                        and str(bl.get("manifest_sha256") or "").strip() == actual
                    ):
                        continue
                except Exception:
                    pass
            errors.append(f"Artifact modified after review freeze: {rel} (expected={expected[:12]}, actual={actual[:12]})")
    return errors


def write_handoff_manifest(
    root: Path,
    from_stage: str,
    to_stage: str,
    artifacts: list[dict[str, Any]],
    *,
    approver: str = "",
    skipped: bool = False,
    skip_reason: str = "",
    change_id: str | None = None,
) -> Path:
    path = handoff_manifest_path(root, from_stage, to_stage, change_id)
    pkt = review_packet_path(root, from_stage, change_id)
    doc: dict[str, Any] = {
        "from_stage": from_stage,
        "to_stage": to_stage,
        "change_id": change_id,
        "created_at": state_store.now_iso(),
        "skipped": skipped,
        "skip_reason": skip_reason,
        "approval": {
            "status": "skipped" if skipped else "approved",
            "approver": approver,
            "approved_at": state_store.now_iso(),
        },
    }
    if not skipped and pkt.is_file():
        base = Path(root).resolve()
        doc["review_packet"] = pkt.relative_to(base).as_posix()
        doc["review_packet_sha256"] = paths.sha256_file(pkt)
    else:
        doc["artifacts"] = artifacts
    state_store.atomic_write_json(path, doc)
    return path


def verify_handoff_manifest(root: Path, path: Path) -> list[str]:
    if not path.is_file():
        return [f"Missing incoming handoff manifest: {path.name}"]
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [f"Invalid handoff manifest JSON ({path.name}): {exc}"]
    if doc.get("skipped"):
        if not str(doc.get("skip_reason") or "").strip():
            return [f"Skip manifest {path.name} missing skip_reason"]
        return []
    approval = doc.get("approval") or {}
    if approval.get("status") != "approved" or not str(approval.get("approver") or "").strip():
        return [f"Handoff manifest {path.name} lacks recorded human approval"]
    pkt_rel = str(doc.get("review_packet") or "").strip()
    if pkt_rel:
        base = Path(root).resolve()
        try:
            pkt_path, _ = paths.safe_resolve_under(base, pkt_rel)
        except Exception as exc:
            return [f"Unsafe review_packet path in {path.name}: {exc}"]
        if not pkt_path.is_file():
            return [f"Missing review packet referenced by {path.name}: {pkt_rel}"]
        expected_sha = str(doc.get("review_packet_sha256") or "").strip()
        actual_pkt_sha = paths.sha256_file(pkt_path)
        if expected_sha and actual_pkt_sha != expected_sha:
            return [f"Review packet tampered after handoff approval: {pkt_rel}"]
        # Cross-check against protected state approvals_history when pinned
        from_stage = str(doc.get("from_stage") or "").strip()
        cid = doc.get("change_id") or None
        if from_stage and state_store.has_state(base):
            try:
                state_doc = (
                    state_store.load_change_state(base, str(cid))
                    if cid and state_store.change_state_path(base, str(cid)).is_file()
                    else state_store.load_project_state(base)
                )
                hist = [
                    a
                    for a in (state_doc.get("approvals_history") or [])
                    if isinstance(a, dict) and a.get("step_id") == from_stage and a.get("review_packet_sha256")
                ]
                if hist:
                    pinned_sha = str(hist[-1]["review_packet_sha256"]).strip()
                    if actual_pkt_sha != pinned_sha:
                        return [
                            f"Review packet tampered vs protected state approval pin: {pkt_rel} "
                            f"(expected={pinned_sha[:12]}, actual={actual_pkt_sha[:12]})"
                        ]
            except Exception:
                pass
        try:
            pkt_doc = json.loads(pkt_path.read_text(encoding="utf-8"))
        except Exception as exc:
            return [f"Invalid review packet JSON ({pkt_rel}): {exc}"]
        return verify_artifact_hashes(root, pkt_doc.get("artifacts") or [])
    return verify_artifact_hashes(root, doc.get("artifacts") or [])


def _render_discovery_transparency_section(doc: dict[str, Any]) -> list[str]:
    """Render concise Requirements Discovery & Competitor Research review summary for Stages 02 and 05."""
    sections: list[str] = []
    disc = doc.get("requirements_discovery")
    res = doc.get("competitor_research")
    if not isinstance(disc, dict) and not isinstance(res, dict):
        return sections
    sections.extend(["## Discovery & Competitor Research", ""])
    if isinstance(disc, dict):
        qcount = len([q for q in (disc.get("questions_asked") or []) if isinstance(q, dict)])
        sections.append(
            f"- **Requirements Discovery**: `{disc.get('status', 'UNKNOWN')}` "
            f"({qcount} Q&A recorded) — {disc.get('summary', '-')}"
        )
    if isinstance(res, dict):
        rstatus = str(res.get("status") or "UNKNOWN").upper()
        if rstatus == "NOT_APPLICABLE":
            sections.append(f"- **Competitor Research**: `NOT_APPLICABLE` — {res.get('reason', '-')}")
        else:
            pnames = [
                str(p.get("name") or "").strip()
                for p in (res.get("products") or [])
                if isinstance(p, dict) and str(p.get("name") or "").strip()
            ]
            plist = f" ({', '.join(pnames)})" if pnames else ""
            sections.append(
                f"- **Competitor Research**: `{rstatus}`{plist} — {res.get('summary', '-')}"
            )
    sections.append("")
    return sections


def _render_external_interfaces_review_section(doc: dict[str, Any]) -> list[str]:
    """Render concise external interface materials review summary for Stages 03 and 07."""
    eir = doc.get("external_interfaces_review")
    if not isinstance(eir, dict):
        return []
    estatus = str(eir.get("status") or "UNKNOWN").upper()
    lines = ["## External Interface Materials", ""]
    if estatus in ("NONE", "DEFERRED_TO_STAGE_07"):
        lines.append(f"- **Status**: `{estatus}` — {eir.get('reason', '-')}")
    else:
        mcount = len([m for m in (eir.get("materials") or []) if isinstance(m, dict)])
        qcount = len([q for q in (eir.get("questions_asked") or []) if isinstance(q, dict)])
        lines.append(
            f"- **Status**: `{estatus}` ({mcount} material(s), {qcount} Q&A recorded) — {eir.get('summary', '-')}"
        )
    if eir.get("existing_materials"):
        lines.append(f"- **Existing Materials Reviewed**: {', '.join(str(x) for x in eir['existing_materials'])}")
    lines.append("")
    return lines


def _render_development_mode_section(doc: dict[str, Any]) -> list[str]:
    """Render concise development mode & existing codebase understanding summary for Stages 03 and 07."""
    dm = doc.get("development_mode")
    if not isinstance(dm, dict):
        return []
    mode = str(dm.get("mode") or "UNKNOWN").lower()
    qcount = len([q for q in (dm.get("questions_asked") or []) if isinstance(q, dict)])
    inh_note = ", inherited from Stage 03 baseline" if dm.get("inherited_from_baseline") else ""
    lines = [
        "## Development Mode",
        "",
        f"- **Mode**: `{mode}` (`{dm.get('status', 'UNKNOWN')}`, {qcount} Q&A recorded{inh_note}) — {dm.get('summary', '-')}",
    ]
    cu = dm.get("codebase_understanding")
    if isinstance(cu, dict):
        rpaths = ", ".join(str(x) for x in (cu.get("reviewed_paths") or []) if str(x).strip()) or "-"
        lines.append(
            f"- **Codebase Understanding**: `{cu.get('status', 'UNKNOWN')}` (reviewed: {rpaths}) — {cu.get('summary', '-')}"
        )
    lines.append("")
    return lines


def _render_tech_stack_transparency_section(mdoc: dict[str, Any]) -> list[str]:
    """Render concise Stage 03 development mode, tech stack & external interface confirmation summary for reviewers."""
    ts = mdoc.get("tech_stack_selection")
    lines: list[str] = _render_development_mode_section(mdoc)
    if isinstance(ts, dict):
        qcount = len([q for q in (ts.get("questions_asked") or []) if isinstance(q, dict)])
        lines.extend([
            "## Tech Stack Selection",
            "",
            f"- **Status**: `{ts.get('status', 'UNKNOWN')}` ({qcount} Q&A recorded) — {ts.get('summary', '-')}",
        ])
        if ts.get("existing_stack"):
            lines.append(f"- **Existing Stack**: {', '.join(str(x) for x in ts['existing_stack'])}")
        choices = [c for c in (ts.get("choices") or []) if isinstance(c, dict)]
        if choices:
            lines.extend(["", "| Layer | Selection | Rationale |", "|---|---|---|"])
            for c in choices:
                lines.append(
                    f"| `{c.get('layer', '-')}` | {c.get('selection', '-')} | {c.get('rationale', '-')} |"
                )
        lines.append("")
    lines.extend(_render_external_interfaces_review_section(mdoc))
    xcs = [x for x in (mdoc.get("cross_cutting") or []) if isinstance(x, dict)]
    if xcs:
        lines.extend([
            "## Cross-Cutting Conventions",
            "",
            "| ID | Kind | Applies To | Enforcement | Anchor | Policy |",
            "|---|---|---|---|---|---|",
        ])
        for xc in xcs:
            applies = ", ".join(str(a) for a in (xc.get("applies_to") or [])) or "-"
            lines.append(
                f"| `{xc.get('id', '-')}` | `{xc.get('kind', '-')}` | `{applies}` | "
                f"`{xc.get('enforcement', '-')}` | `{xc.get('anchor') or '-'}` | {xc.get('policy', '-')} |"
            )
        lines.append("")
    return lines


def _render_prototype_consistency_section(ch: dict[str, Any]) -> list[str]:
    """Render concise Stage 06 design source & prototype-vs-requirements reconciliation summary."""
    ds = ch.get("design_source")
    pcr = ch.get("prototype_consistency_review")
    if not isinstance(ds, dict) and not isinstance(pcr, dict):
        return []
    lines = ["## Prototype-Requirements Consistency Review", ""]
    if isinstance(ds, dict):
        ds_desc = str(ds.get("mode") or "")
        if ds_desc == "generated":
            gen = str(ds.get("generator") or "")
            ds_desc = f"{ds_desc} ({gen}: {ds.get('mcp_server', '')})" if gen == "mcp" else f"{ds_desc} ({gen})"
        if ds.get("reference"):
            ds_desc = f"{ds_desc} — {ds['reference']}"
        lines.append(f"- **Design Source**: `{ds_desc}`")
    if isinstance(pcr, dict):
        discs = [d for d in (pcr.get("discrepancies") or []) if isinstance(d, dict)]
        count_note = (
            f"{len(discs)} discrepancy item(s) confirmed & resolved"
            if discs
            else "0 discrepancies found"
        )
        lines.append(f"- **Status**: `{pcr.get('status', 'UNKNOWN')}` ({count_note}) — {pcr.get('summary', '-')}")
        if pcr.get("checked_against"):
            lines.append(
                f"- **Checked Against**: {', '.join(str(x) for x in pcr['checked_against'])}"
            )
        if discs:
            lines.extend([
                "",
                "| ID | Dimension | Requirement vs Prototype | User Confirmation | Resolution | Modified Artifacts | Status |",
                "|---|---|---|---|---|---|---|",
            ])
            for d in discs:
                ans = d.get("user_answer") or d.get("answer") or "-"
                mods = ", ".join(f"`{m}`" for m in (d.get("modified_artifacts") or [])) or "-"
                lines.append(
                    f"| `{d.get('id', '-')}` | `{d.get('dimension') or '-'}` | "
                    f"Req: {d.get('requirement_desc', '-')} / Proto: {d.get('prototype_desc', '-')} | "
                    f"Q: {d.get('question', '-')} -> A: {ans} | "
                    f"`{d.get('resolution', '-')}` | {mods} | `{d.get('status', '-')}` |"
                )
    lines.append("")
    return lines


def _render_change_transparency_sections(root: Path, stage_id: str, change_id: str | None) -> list[str]:
    """Render concise reviewer transparency blocks for Stages 02, 03, 05, 06, and 07-10."""
    base = Path(root)
    if stage_id == "02-requirements":
        dom_path = ir_store.domain_ir_path(base)
        if not dom_path.is_file():
            return []
        try:
            dom = json.loads(dom_path.read_text(encoding="utf-8"))
        except Exception:
            return []
        return _render_discovery_transparency_section(dom) if isinstance(dom, dict) else []

    if stage_id == "03-architecture":
        mpath = base / "docs" / "architecture" / "baseline-manifest.json"
        if not mpath.is_file():
            return []
        try:
            mdoc = json.loads(mpath.read_text(encoding="utf-8"))
        except Exception:
            return []
        return _render_tech_stack_transparency_section(mdoc) if isinstance(mdoc, dict) else []

    if not change_id or stage_id not in ("05-feature-spec", "06-ui-review", "07-detailed-design", "08-implementation", "09-independent-verify", "10-acceptance"):
        return []
    ir_path = ir_store.change_ir_path(base, change_id)
    if not ir_path.is_file():
        return []
    try:
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(ch, dict):
        return []

    if stage_id == "05-feature-spec":
        return _render_discovery_transparency_section(ch)

    if stage_id == "06-ui-review":
        return _render_prototype_consistency_section(ch)

    sections: list[str] = []
    if stage_id == "07-detailed-design":
        sections.extend(_render_development_mode_section(ch))
        sections.extend(_render_external_interfaces_review_section(ch))

    uxds = [u for u in (ch.get("ux_deviations") or []) if isinstance(u, dict)]
    if uxds:
        sections.extend([
            "## UX Deviations (Action Required)",
            "",
            "| ID | Prototype Ref | Original UX | Proposed UX | Reason | Approved By |",
            "|---|---|---|---|---|---|",
        ])
        for idx, u in enumerate(uxds, start=1):
            sections.append(
                f"| `{u.get('id') or f'UXD-{idx:03d}'}` | `{u.get('prototype_ref', '-')}` | "
                f"{u.get('original_ux', '-')} | {u.get('proposed_ux', '-')} | "
                f"{u.get('reason', '-')} | `{u.get('approved_by') or 'UNAPPROVED'}` |"
            )
        sections.append("")

    journeys = [j for j in (ch.get("user_journeys") or []) if isinstance(j, dict)]
    if journeys:
        action_map = {str(a.get("id") or ""): a for a in (ch.get("ui_actions") or []) if isinstance(a, dict)}
        sections.extend([
            "## User Journeys",
            "",
            "| Journey | Critical | Entry | Clicks | Triggers | API Sequence | Terminal State | Behavior Tests |",
            "|---|---|---|---:|---|---|---|---|",
        ])
        for j in journeys:
            steps = [s for s in (j.get("steps") or []) if isinstance(s, dict)]
            trigs = [str(s.get("trigger_action_id") or "") for s in steps if s.get("trigger_action_id")]
            seq: list[str] = []
            for s in steps:
                if s.get("expected_api_calls"):
                    seq.extend(str(x) for x in s["expected_api_calls"])
                elif s.get("trigger_action_id") in action_map:
                    seq.extend(ir_store.action_operations(action_map[s["trigger_action_id"]]))
            sections.append(
                f"| `{j.get('id', '')}` | `{str(bool(j.get('critical'))).lower()}` | `{j.get('entry_page', '-')}` | "
                f"{len(steps)} | {', '.join(trigs) or '-'} | {' -> '.join(seq) or '-'} | "
                f"`{j.get('expected_terminal_state', '-')}` | {', '.join(str(x) for x in (j.get('verified_by_tc_ids') or [])) or '-'} |"
            )
        sections.append("")

    # Test Level Breakdown from receipts / evidence JSON
    if stage_id in ("08-implementation", "09-independent-verify", "10-acceptance"):
        counts: dict[str, int] = {"unit": 0, "integration": 0, "component": 0, "e2e": 0, "smoke": 0}
        rec_source = ""
        for st_key in ("09-independent-verify", "08-implementation"):
            rp = base / ".digoo" / "state" / "receipts" / change_id / (
                "independent-test-receipt.json" if st_key == "09-independent-verify" else "test-execution-receipt.json"
            )
            if not rp.is_file():
                rp = base / "changes" / change_id / "evidence" / (
                    "independent-test-receipt.json" if st_key == "09-independent-verify" else "test-execution-receipt.json"
                )
            if rp.is_file():
                try:
                    rec = json.loads(rp.read_text(encoding="utf-8"))
                    if isinstance(rec, dict) and isinstance(rec.get("layer_counts"), dict):
                        for k in counts:
                            counts[k] = int(rec["layer_counts"].get(k) or 0)
                        rec_source = rp.name
                        break
                except Exception:
                    pass
        if not rec_source:
            for evname in ("independent-verification.json", "builder-verification.json"):
                ep = base / "changes" / change_id / "evidence" / evname
                if ep.is_file():
                    try:
                        ev = json.loads(ep.read_text(encoding="utf-8"))
                        for r in (ev.get("tc_results") or []):
                            if isinstance(r, dict) and str(r.get("status") or "").upper() == "PASS":
                                lvl = str(r.get("executed_level") or "").strip().lower()
                                if lvl in counts:
                                    counts[lvl] += 1
                        if any(counts.values()):
                            rec_source = evname
                            break
                    except Exception:
                        pass
        has_ui = ir_store.change_has_frontend_ui(base, change_id)
        sections.extend([
            "## Test Level Breakdown",
            "",
            f"- **Source**: `{rec_source or 'none recorded'}`",
            "",
            "| Unit | Integration | Component | E2E | Smoke |",
            "|---:|---:|---:|---:|---:|",
            f"| {counts['unit']} | {counts['integration']} | {counts['component']} | {counts['e2e']} | {counts['smoke']} |",
            "",
        ])
        if has_ui and counts["component"] == 0 and counts["e2e"] == 0:
            sections.append(
                "> **WARNING**: Frontend UI Change has **0 executed component/e2e behavioral tests**!"
            )
            sections.append("")

    # Real-environment verification & browser replay tables (Stage 09 / 10)
    if stage_id in ("09-independent-verify", "10-acceptance"):
        iv_path = base / "changes" / change_id / "evidence" / "independent-verification.json"
        if iv_path.is_file():
            try:
                iv_doc = json.loads(iv_path.read_text(encoding="utf-8"))
            except Exception:
                iv_doc = {}
            venv = iv_doc.get("verification_env") if isinstance(iv_doc, dict) else None
            if isinstance(venv, dict):
                vsvcs = venv.get("verified_services") or []
                svc_labels = [
                    str(s.get("name") or s.get("service") or "") if isinstance(s, dict) else str(s)
                    for s in vsvcs
                ]
                svc_labels = [x for x in svc_labels if x.strip()]
                sections.extend([
                    "## Real-Environment Verification",
                    "",
                    f"- **Mode**: `{venv.get('mode', '-')}` | **Used Stubs**: `{str(venv.get('used_stubs')).lower()}` | **Target**: `{venv.get('target', '-')}`",
                ])
                if svc_labels:
                    sections.append(f"- **Verified Services**: {', '.join(svc_labels)}")
                td_sources = venv.get("test_data_sources") or []
                td_labels = [
                    str(s.get("name") or s.get("source") or s.get("ref") or "") if isinstance(s, dict) else str(s)
                    for s in td_sources
                ]
                td_labels = [x for x in td_labels if x.strip()]
                if td_labels or venv.get("test_data_status"):
                    td_st = f"`{venv.get('test_data_status')}`" if venv.get("test_data_status") else "`PROVIDED`"
                    td_detail = f" — {', '.join(td_labels)}" if td_labels else ""
                    sections.append(f"- **Test Data**: {td_st}{td_detail}")
                ext_chks = [x for x in (venv.get("external_interface_checks") or []) if isinstance(x, dict)]
                if ext_chks:
                    sections.extend([
                        "",
                        "| External Interface | Mode | Target | Used Stubs | Verdict |",
                        "|---|---|---|---|---|",
                    ])
                    for chk in ext_chks:
                        sections.append(
                            f"| `{chk.get('id', '-')}` | `{chk.get('mode', '-')}` | `{chk.get('target', '-')}` | "
                            f"`{str(chk.get('used_stubs')).lower()}` | `{chk.get('verdict', '-')}` |"
                        )
                sections.append("")

        vis_path = base / "changes" / change_id / "evidence" / "visual-check.json"
        if vis_path.is_file():
            try:
                vis_doc = json.loads(vis_path.read_text(encoding="utf-8"))
                ic_list = [x for x in (vis_doc.get("interactive_checks") or []) if isinstance(x, dict)]
            except Exception:
                ic_list = []
            if ic_list:
                sections.extend([
                    "## Browser Replay Verification",
                    "",
                    "| Journey | Page | Final URL | Network Calls | DOM State | Artifact | Verdict |",
                    "|---|---|---|---|---|---|---|",
                ])
                for ic in ic_list:
                    net_str = " -> ".join(str(x) for x in (ic.get("network_calls") or [])) or "-"
                    art = str(ic.get("trace_path") or ic.get("screenshot_path") or "-")
                    sections.append(
                        f"| `{ic.get('journey_id', '-')}` | `{ic.get('page_id', '-')}` | "
                        f"`{ic.get('final_url', '-')}` | `{net_str}` | `{ic.get('observed_dom_state', '-')}` | "
                        f"`{art}` | `{ic.get('verdict', '-')}` |"
                    )
                sections.append("")

    return sections


def render_handoff_markdown(
    root: Path,
    stage_id: str,
    summary: str,
    artifacts: list[dict[str, Any]],
    reports: list[GateReport],
    *,
    change_id: str | None = None,
    reviewer_focus: str = "",
) -> Path:
    """Render a concise deterministic Stage Handoff Report with a populated Reviewer Focus section."""
    spec = load_workflow_spec()
    st = spec.stages_by_id[stage_id]
    scope_flag = f" --change-id {change_id}" if change_id else ""
    focus_text = reviewer_focus.strip() or (
        f"Review gate outcomes and pinned artifacts for `{st.id}` ({summary.strip()})."
    )
    lines = [
        f"# Stage Handoff Report — `{st.id}` ({st.title})",
        "",
        f"- **Scope**: `{change_id or 'project'}`",
        f"- **Summary**: {summary.strip()}",
        f"- **Generated At**: `{state_store.now_iso()}`",
        "",
        "## Reviewer Focus",
        "",
        focus_text,
        "",
    ]
    lines.extend(_render_change_transparency_sections(root, stage_id, change_id))
    lines.extend([
        "## Gate Results (In-Process)",
        "",
        "| Gate | Status | Advisory | Duration | Detail |",
        "|---|---|---|---:|---|",
    ])
    for r in reports:
        detail = r.summary or r.reason or "ok"
        lines.append(
            f"| `{r.gate_id}` | `{r.status.value}` | `{str(r.advisory).lower()}` | {r.duration_ms:.1f} ms | {detail} |"
        )
    lines.extend(["", "## Pinned Artifacts (SHA-256)", "", "| Path | Mode | SHA-256 |", "|---|---|---|"])
    for a in artifacts:
        mode = "volatile" if a.get("volatile") else ("mutable" if a.get("mutable_by_design") else "pinned")
        sha = (a.get("sha256") or "-")[:12]
        lines.append(f"| `{a['path']}` | `{mode}` | `{sha}` |")

    lines.extend(
        [
            "",
            "## Next Action (After Explicit User Approval)",
            "",
            f'```bash\ndigoo workflow approve --step {st.id}{scope_flag} --approver "<user>" --transition\n```',
            "",
        ]
    )
    out = handoff_markdown_path(root, stage_id, change_id)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    return out


AUTO_IV_MD_MARKER = "<!-- digoo:auto-generated:independent-verification -->"


def render_independent_verification_markdown(
    root: Path,
    change_id: str,
    *,
    force: bool = False,
) -> Path | None:
    """Auto-render `changes/<change-id>/evidence/independent-verification.md` from the JSON verdict.

    Leaves any human/reviewer-authored report untouched unless `force=True` or the file already
    carries `AUTO_IV_MD_MARKER`.
    """
    base = Path(root).resolve()
    ev_path = base / "changes" / change_id / "evidence" / "independent-verification.json"
    rep_path = base / "changes" / change_id / "evidence" / "independent-verification.md"
    if not ev_path.is_file():
        return None
    if rep_path.is_file() and not force:
        try:
            existing = rep_path.read_text(encoding="utf-8")
        except Exception:
            return None
        if AUTO_IV_MD_MARKER not in existing:
            return None
    try:
        doc = json.loads(ev_path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(doc, dict):
        return None

    verdict = str(doc.get("verdict") or "UNKNOWN").upper()
    if verdict == "PENDING":
        return None

    lines = [
        AUTO_IV_MD_MARKER,
        f"# Independent Verification Report — `{change_id}`",
        "",
        f"- **Verdict**: `{verdict}`",
        f"- **Builder**: `{doc.get('builder_identity') or '-'}`",
        f"- **Reviewer**: `{doc.get('reviewer_identity') or '-'}`",
        f"- **Diff SHA-256**: `{doc.get('diff_sha256') or '-'}`",
    ]
    if doc.get("receipt_ref"):
        lines.append(f"- **Receipt**: `{doc['receipt_ref']}`")
    if doc.get("smoke_status"):
        lines.append(f"- **Smoke Status**: `{doc['smoke_status']}`")

    venv = doc.get("verification_env")
    if isinstance(venv, dict) and venv:
        lines.extend([
            "",
            "## Verification Environment",
            "",
            f"- **Mode**: `{venv.get('mode') or '-'}`",
            f"- **Target**: `{venv.get('target') or '-'}`",
            f"- **Used Stubs**: `{str(bool(venv.get('used_stubs', False))).lower()}`",
        ])
        ext_checks = [x for x in (venv.get("external_interface_checks") or []) if isinstance(x, dict)]
        if ext_checks:
            lines.extend(["", "| Interface | Mode | Target | Used Stubs | Verdict |", "|---|---|---|---|---|"])
            for chk in ext_checks:
                lines.append(
                    f"| `{chk.get('id', '-')}` | `{chk.get('mode', '-')}` | `{chk.get('target', '-')}` | "
                    f"`{str(bool(chk.get('used_stubs', False))).lower()}` | `{chk.get('verdict', '-')}` |"
                )

    test_runs = [x for x in (doc.get("test_runs") or []) if isinstance(x, dict)]
    if test_runs:
        lines.extend(["", "## Test Runs", "", "| Name | Status |", "|---|---|"])
        for tr in test_runs:
            lines.append(f"| `{tr.get('name', '-')}` | `{tr.get('status', '-')}` |")

    tc_results = [x for x in (doc.get("tc_results") or []) if isinstance(x, dict)]
    if tc_results:
        lines.extend(["", "## Test Case Results", "", "| TC | Declared | Executed | Test File | Status |", "|---|---|---|---|---|"])
        for tc in tc_results:
            lines.append(
                f"| `{tc.get('tc_id', '-')}` | `{tc.get('declared_level', '-')}` | "
                f"`{tc.get('executed_level', '-')}` | `{tc.get('test_file', '-')}` | `{tc.get('status', '-')}` |"
            )

    jrn_checks = [x for x in (doc.get("journey_checks") or []) if isinstance(x, dict)]
    if jrn_checks:
        lines.extend(["", "## Journey Checks", "", "| Journey | Test File | Trace | Verdict |", "|---|---|---|---|"])
        for jc in jrn_checks:
            lines.append(
                f"| `{jc.get('journey_id', '-')}` | `{jc.get('verified_by_test_file', '-')}` | "
                f"{jc.get('reachability_trace') or '-'} | `{jc.get('verdict', '-')}` |"
            )

    notes = str(doc.get("summary") or doc.get("notes") or "").strip()
    findings = [str(f).strip() for f in (doc.get("findings") or []) if str(f).strip()]
    if notes or findings:
        lines.extend(["", "## Summary & Findings", ""])
        if notes:
            lines.append(notes)
        for f in findings:
            lines.append(f"- {f}")

    lines.append("")
    rep_path.parent.mkdir(parents=True, exist_ok=True)
    rep_path.write_text("\n".join(lines), encoding="utf-8")
    return rep_path
