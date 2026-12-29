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


def _render_tech_stack_transparency_section(mdoc: dict[str, Any]) -> list[str]:
    """Render concise Stage 03 tech stack & external interface confirmation summary for reviewers."""
    ts = mdoc.get("tech_stack_selection")
    lines: list[str] = []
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
    return lines


def _render_change_transparency_sections(root: Path, stage_id: str, change_id: str | None) -> list[str]:
    """Render concise reviewer transparency blocks for Stages 02, 03, 05, and 07-10."""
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

    if not change_id or stage_id not in ("05-feature-spec", "07-detailed-design", "08-implementation", "09-independent-verify", "10-acceptance"):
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

    sections: list[str] = []
    if stage_id == "07-detailed-design":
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
