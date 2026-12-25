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


def collect_stage_artifacts(
    root: Path,
    spec: WorkflowSpec,
    stage_id: str,
    change_id: str | None = None,
    *,
    active_flags: dict[str, bool] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Collect declared stage outputs with SHA-256 hashes (volatile/mutable marked explicitly)."""
    st = spec.stages_by_id[stage_id]
    flags = active_flags or {}
    collected: list[dict[str, Any]] = []
    missing: list[str] = []

    for art in st.artifacts:
        if art.when and not flags.get(art.when, False):
            continue
        candidates = [spec.expand_path(art.path, change_id)] + [
            spec.expand_path(a, change_id) for a in art.alt_paths
        ]
        rel = next((c for c in candidates if (Path(root) / c).is_file()), candidates[0])
        full = Path(root) / rel
        if not full.is_file():
            if art.required:
                missing.append(rel)
            continue
        entry: dict[str, Any] = {
            "path": rel,
            "volatile": art.volatile,
            "mutable_by_design": art.mutable_by_design,
            "sha256": "" if art.volatile else paths.sha256_file(full),
        }
        collected.append(entry)
    return collected, missing


def write_stage_evidence(
    root: Path,
    stage_id: str,
    reports: list[GateReport],
    artifacts: list[dict[str, Any]],
    *,
    change_id: str | None = None,
) -> Path:
    path = stage_evidence_path(root, stage_id, change_id)
    doc = {
        "stage_id": stage_id,
        "change_id": change_id,
        "generated_at": state_store.now_iso(),
        "status": "PASS" if all(r.passed for r in reports) else "FAIL",
        "checks": [r.to_dict() for r in reports],
        "artifacts": artifacts,
    }
    state_store.atomic_write_json(path, doc)
    return path


def write_review_packet(
    root: Path,
    stage_id: str,
    summary: str,
    artifacts: list[dict[str, Any]],
    reports: list[GateReport],
    *,
    change_id: str | None = None,
) -> Path:
    path = review_packet_path(root, stage_id, change_id)
    doc = {
        "stage_id": stage_id,
        "change_id": change_id,
        "created_at": state_store.now_iso(),
        "summary": summary.strip(),
        "artifacts": artifacts,
        "checks": [r.to_dict() for r in reports],
    }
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
        if not full.is_file():
            errors.append(f"Missing pinned artifact: {rel}")
            continue
        if item.get("volatile") or item.get("mutable_by_design"):
            continue
        expected = str(item.get("sha256") or "")
        actual = paths.sha256_file(full)
        if expected and actual != expected:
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
    doc = {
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
        "artifacts": artifacts,
    }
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
    return verify_artifact_hashes(root, doc.get("artifacts") or [])


def _render_change_transparency_sections(root: Path, stage_id: str, change_id: str | None) -> list[str]:
    """Render concise reviewer transparency blocks: UX Deviations, User Journeys, and Test Level Breakdown."""
    if not change_id or stage_id not in ("07-detailed-design", "08-implementation", "09-independent-verify", "10-acceptance"):
        return []
    base = Path(root)
    ir_path = ir_store.change_ir_path(base, change_id)
    if not ir_path.is_file():
        return []
    try:
        ch = json.loads(ir_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(ch, dict):
        return []

    sections: list[str] = []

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
        for fname in ("independent-test-receipt.json", "test-execution-receipt.json"):
            rp = base / "changes" / change_id / "evidence" / fname
            if rp.is_file():
                try:
                    rec = json.loads(rp.read_text(encoding="utf-8"))
                    if isinstance(rec, dict) and isinstance(rec.get("layer_counts"), dict):
                        for k in counts:
                            counts[k] = int(rec["layer_counts"].get(k) or 0)
                        rec_source = fname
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

    # Browser replay verification table from visual-check.json (Stage 09 / 10)
    if stage_id in ("09-independent-verify", "10-acceptance"):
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
) -> Path:
    """Render a concise deterministic Stage Handoff Report with an explicit Reviewer Focus slot."""
    spec = load_workflow_spec()
    st = spec.stages_by_id[stage_id]
    scope_flag = f" --change-id {change_id}" if change_id else ""
    lines = [
        f"# Stage Handoff Report — `{st.id}` ({st.title})",
        "",
        f"- **Scope**: `{change_id or 'project'}`",
        f"- **Summary**: {summary.strip()}",
        f"- **Generated At**: `{state_store.now_iso()}`",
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
            "## Reviewer Focus",
            "",
            "- Key decisions / trade-offs: _(fill before ending turn)_",
            "- Known risks or open questions: _(fill before ending turn)_",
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
