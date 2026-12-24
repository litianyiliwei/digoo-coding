"""Deterministic review packets, SHA-256 handoff manifests, and Markdown handoff renderer."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from digoo.domain import GateReport
from digoo.spec import WorkflowSpec, load_workflow_spec
from digoo.storage import paths, state_store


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
        "## Gate Results (In-Process)",
        "",
        "| Gate | Status | Advisory | Duration | Detail |",
        "|---|---|---|---:|---|",
    ]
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
