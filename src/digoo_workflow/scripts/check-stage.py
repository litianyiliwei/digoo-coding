#!/usr/bin/env python3
"""Unified single-command stage gate runner (Stages 01-10).

Automatically resolves `governance_profile` (`lite` vs `standard`),
`code-layout.json` strategy (`footprint` / `module-packages` / `none`),
UI / API presence, and conditional gates, then executes every applicable
gate for the requested stage and prints actionable remediation on failure.

Usage:
  python scripts/check-stage.py --step 06 --change-id <change-id>
  python scripts/check-stage.py --step 02-requirements-analysis
  python scripts/check-stage.py --step 07 --change-id <change-id> --dry-run
  python scripts/check-stage.py --step 07 --change-id <change-id> --json
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from digoo_workflow import paths as _digoo_paths  # noqa: E402

SCRIPTS_DIR = Path(__file__).resolve().parent
DEFAULT_ROOT = _digoo_paths.project_root()
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

STEP_ALIASES: dict[str, str] = {
    "1": "01-project-bootstrap",
    "01": "01-project-bootstrap",
    "01-project-bootstrap": "01-project-bootstrap",
    "2": "02-requirements-analysis",
    "02": "02-requirements-analysis",
    "02-requirements-analysis": "02-requirements-analysis",
    "3": "03-project-architecture-baseline",
    "03": "03-project-architecture-baseline",
    "03-project-architecture-baseline": "03-project-architecture-baseline",
    "4": "04-proposal-planning",
    "04": "04-proposal-planning",
    "04-proposal-planning": "04-proposal-planning",
    "5": "05-feature-requirements",
    "05": "05-feature-requirements",
    "05-feature-requirements": "05-feature-requirements",
    "6": "06-figma-design-review",
    "06": "06-figma-design-review",
    "06-figma-design-review": "06-figma-design-review",
    "7": "07-detailed-design",
    "07": "07-detailed-design",
    "07-detailed-design": "07-detailed-design",
    "8": "08-implementation-orchestrator",
    "08": "08-implementation-orchestrator",
    "08-implementation-orchestrator": "08-implementation-orchestrator",
    "9": "09-independent-verification",
    "09": "09-independent-verification",
    "09-independent-verification": "09-independent-verification",
    "10": "10-acceptance-audit",
    "10-acceptance-audit": "10-acceptance-audit",
}

CHANGE_SCOPED_STEPS = {
    "05-feature-requirements",
    "06-figma-design-review",
    "07-detailed-design",
    "08-implementation-orchestrator",
    "09-independent-verification",
    "10-acceptance-audit",
}

# Scripts that explicitly accept `--root <dir>`.
ROOT_FLAG_SCRIPTS = {
    "check-acceptance.py",
    "check-architecture-baseline.py",
    "check-backend-wiring.py",
    "check-baseline-impact.py",
    "check-capabilities.py",
    "check-change-footprint.py",
    "check-code-review.py",
    "check-design-sections.py",
    "check-design-tokens.py",
    "check-field-consistency.py",
    "check-figma-audit.py",
    "check-independent-verification.py",
    "check-interface-catalog.py",
    "check-method-evidence.py",
    "check-modules.py",
    "check-openapi-schema.py",
    "check-output-context.py",
    "check-quality-gates.py",
    "check-reference-research.py",
    "check-required-files.py",
    "check-requirements.py",
    "check-test-cases.py",
    "check-ui-actions.py",
    "verify-before-completion.py",
}


@dataclass
class GateItem:
    id: str
    command: list[str] | None = None
    skip_reason: str = ""
    hint: str = ""
    advisory: bool = False


@dataclass
class GateResult:
    id: str
    status: str  # PASS | FAIL | WARN | SKIP | PLANNED
    command: str = ""
    reason: str = ""
    hint: str = ""
    exit_code: int = 0
    output: str = ""
    advisory: bool = False


def resolve_step(raw: str) -> str:
    key = (raw or "").strip().lower()
    if key in STEP_ALIASES:
        return STEP_ALIASES[key]
    raise ValueError(f"Unknown stage {raw!r}; expected 01..10 or a full stage ID")


def layout_strategy(root: Path) -> str:
    layout = root / "docs" / "architecture" / "code-layout.json"
    if not layout.is_file():
        return "footprint"
    try:
        data = json.loads(layout.read_text(encoding="utf-8"))
        val = str(data.get("strategy") or "").strip().lower()
        return val or "footprint"
    except Exception:
        return "footprint"


def baseline_is_frozen(root: Path) -> bool:
    manifest = root / "docs" / "architecture" / "baseline-manifest.json"
    if not manifest.is_file():
        return False
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        return str(data.get("status") or "").strip().upper() == "FROZEN"
    except Exception:
        return False


def change_has_ui(root: Path, change_id: str) -> bool:
    return bool(gm.resolve_ui_context(root, change_id).get("has_frontend_ui"))


def change_has_visual_design(root: Path, change_id: str) -> bool:
    return bool(gm.resolve_ui_context(root, change_id).get("has_visual_design"))


def change_has_api(root: Path, change_id: str) -> bool:
    openapi = root / "openspec" / "changes" / change_id / "api" / "openapi.yaml"
    if not openapi.is_file():
        return False
    text = openapi.read_text(encoding="utf-8", errors="replace")
    return not bool(re.search(r"x-api-scope:\s*none\b", text))


def proposal_has_roadmap_amendment(root: Path, change_id: str) -> bool:
    proposal = root / "openspec" / "changes" / change_id / "proposal.md"
    if not proposal.is_file():
        return False
    text = proposal.read_text(encoding="utf-8", errors="replace")
    return bool(re.search(r"^##\s+(?:Roadmap Amendments|路线图修订)\b", text, re.M))


def py_cmd(root: Path, script_name: str, extra_args: list[str]) -> list[str]:
    local = root / "scripts" / script_name
    script_path = local if local.is_file() else (SCRIPTS_DIR / script_name)
    cmd = [sys.executable, str(script_path)]
    if script_name == "check-toolchain.py":
        cmd.extend(["--project-root", str(root)])
    elif script_name in ROOT_FLAG_SCRIPTS and root.resolve() != DEFAULT_ROOT.resolve():
        cmd.extend(["--root", str(root)])
    cmd.extend(extra_args)
    return cmd


def maybe_method_evidence_gate(root: Path, step: str, profile: str, change_id: str | None) -> GateItem:
    ev_path = (
        root / "workflow" / "evidence" / change_id / f"{step}.json"
        if change_id
        else root / "workflow" / "evidence" / "project" / f"{step}.json"
    )
    if not ev_path.is_file():
        return GateItem(
            id="method-evidence",
            skip_reason="optional under unified governance (evidence file absent)",
        )
    try:
        ev_doc = json.loads(ev_path.read_text(encoding="utf-8"))
    except Exception:
        ev_doc = {}
    if not isinstance(ev_doc, dict) or not ev_doc.get("methods"):
        return GateItem(
            id="method-evidence",
            skip_reason="optional under unified governance (no methods block)",
        )
    return GateItem(
        id="method-evidence",
        command=py_cmd(root, "check-method-evidence.py", ["--step", step, "--evidence", str(ev_path)]),
        hint="Fix methods[] entries in stage evidence JSON.",
    )


def maybe_openspec_validate(change_id: str) -> GateItem:
    exe = shutil.which("openspec")
    if not exe:
        return GateItem(
            id="openspec-validate",
            skip_reason="openspec CLI not installed in PATH",
        )
    return GateItem(
        id="openspec-validate",
        command=[exe, "validate", change_id, "--strict"],
        hint="Fix OpenSpec delta spec / proposal formatting reported by openspec validate.",
    )


def plan_gates(
    *,
    root: Path,
    step: str,
    change_id: str | None,
    profile: str,
    strategy: str,
    require_frozen: bool = False,
    require_superpowers: bool = False,
    static_identity: str = "",
    tokens: list[str] | None = None,
    base_url: str = "",
) -> list[GateItem]:
    gates: list[GateItem] = []

    if step == "01-project-bootstrap":
        gates.append(GateItem(
            id="package",
            command=py_cmd(root, "check-package.py", []),
            hint="Fix toolkit/skill/prompt contract error reported by check-package.py.",
        ))
        tc_args = ["--strict"]
        if require_superpowers:
            tc_args.append("--require-superpowers")
        gates.append(GateItem(
            id="toolchain",
            command=py_cmd(root, "check-toolchain.py", tc_args),
            hint="Replace PENDING in docs/project/toolchain-report.md with real versions or N/A + reason.",
        ))

    elif step == "02-requirements-analysis":
        gates.append(GateItem(
            id="requirements",
            command=py_cmd(root, "check-requirements.py", ["--strict"]),
            hint="Fix FLOW/NODE/DO/BR/target-platform closure issues in docs/product/*.",
        ))
        if not (root / "docs" / "product" / "BASELINE-INDEX.md").is_file():
            gates.append(GateItem(id="baseline-index", skip_reason="BASELINE-INDEX.md absent (optional under unified governance)"))
        else:
            gates.append(GateItem(
                id="baseline-index",
                command=py_cmd(root, "gen-baseline-index.py", ["--check"]),
                hint="Regenerate docs/product/BASELINE-INDEX.md via `python scripts/gen-baseline-index.py --write`.",
            ))
        gates.append(GateItem(
            id="output-context",
            command=py_cmd(root, "check-output-context.py", ["--stage", "02"]),
            hint="Keep docs/product/BASELINE-BRIEF.md within summary budget.",
        ))
        if not (root / "docs" / "product" / "reference-research.md").is_file():
            gates.append(GateItem(id="reference-research", skip_reason="reference-research.md absent (optional under unified governance)"))
        else:
            gates.append(GateItem(
                id="reference-research",
                command=py_cmd(root, "check-reference-research.py", ["--strict"]),
                hint="Complete docs/product/reference-research.md with real URLs and Section 9 deviation confirmation.",
            ))
        gates.append(maybe_method_evidence_gate(root, step, profile, None))

    elif step == "03-project-architecture-baseline":
        gates.append(GateItem(
            id="required-files",
            command=py_cmd(root, "check-required-files.py", ["--strict"]),
            hint="Ensure all required baseline docs exist without TODO/TBD/PENDING placeholders.",
        ))
        gates.append(GateItem(
            id="architecture-baseline",
            command=py_cmd(root, "check-architecture-baseline.py", ["--strict"]),
            hint="Fix architecture baseline sections in docs/architecture/*.",
        ))
        if (root / "docs" / "architecture" / "quality-gates.json").is_file():
            gates.append(GateItem(
                id="quality-gates",
                command=py_cmd(root, "check-quality-gates.py", ["--strict"]),
                hint="Fix docs/architecture/quality-gates.json stack/tool/test coverage.",
            ))
        else:
            gates.append(GateItem(id="quality-gates", skip_reason="docs/architecture/quality-gates.json absent (not adopted)"))
        audit_args = ["audit"]
        if require_frozen or baseline_is_frozen(root):
            audit_args.append("--require-frozen")
        gates.append(GateItem(
            id="baseline-audit",
            command=py_cmd(root, "baseline-governance.py", audit_args),
            hint="Run baseline-governance.py freeze / refresh hashes and check constraint-registry.json.",
        ))
        gates.append(maybe_method_evidence_gate(root, step, profile, None))

    elif step == "04-proposal-planning":
        gates.append(GateItem(
            id="roadmap",
            command=py_cmd(root, "check-roadmap.py", ["--strict"]),
            hint="Fix docs/product/proposal-roadmap.md DAG, dependencies, target platforms, or Ordering Rationale.",
        ))
        if strategy == "module-packages":
            gates.append(GateItem(
                id="capabilities",
                command=py_cmd(root, "check-capabilities.py", []),
                hint="Sync docs/product/capabilities.csv with proposal-roadmap.md.",
            ))
            gates.append(GateItem(
                id="modules",
                command=py_cmd(root, "check-modules.py", []),
                hint="Sync docs/product/modules.csv with code-layout.json.",
            ))
        else:
            gates.append(GateItem(id="capabilities", skip_reason=f"strategy={strategy} (module-packages only)"))
            gates.append(GateItem(id="modules", skip_reason=f"strategy={strategy} (module-packages only)"))
        gates.append(maybe_method_evidence_gate(root, step, profile, None))

    elif step == "05-feature-requirements":
        assert change_id
        gates.append(GateItem(
            id="requirements-change",
            command=py_cmd(root, "check-requirements.py", ["--change", change_id, "--strict"]),
            hint="Fix proposal.md, specs/*/spec.md, or design/user-stories.md (Target platforms, CRUD matrix, AC scenarios).",
        ))
        gates.append(maybe_openspec_validate(change_id))
        gates.append(GateItem(
            id="baseline-impact",
            command=py_cmd(root, "check-baseline-impact.py", [change_id]),
            hint="Fix design/baseline-impact.md classification and conclusion.",
        ))
        gates.append(GateItem(
            id="baseline-binding",
            command=py_cmd(root, "baseline-governance.py", ["check-change", "--change-id", change_id, "--phase", "requirement"]),
            hint="Run `python scripts/baseline-governance.py init-binding --change-id " + change_id + "` and satisfy active constraints.",
        ))
        if strategy == "module-packages":
            gates.append(GateItem(id="capabilities", command=py_cmd(root, "check-capabilities.py", [])))
            gates.append(GateItem(id="modules", command=py_cmd(root, "check-modules.py", [])))
        else:
            gates.append(GateItem(id="capabilities", skip_reason=f"strategy={strategy} (module-packages only)"))
            gates.append(GateItem(id="modules", skip_reason=f"strategy={strategy} (module-packages only)"))
        if proposal_has_roadmap_amendment(root, change_id):
            gates.append(GateItem(id="roadmap-amendment", command=py_cmd(root, "check-roadmap.py", ["--strict"])))
        else:
            gates.append(GateItem(id="roadmap-amendment", skip_reason="no Roadmap Amendments in proposal.md"))
        gates.append(maybe_method_evidence_gate(root, step, profile, change_id))

    elif step == "06-figma-design-review":
        assert change_id
        ui_ctx = gm.resolve_ui_context(root, change_id)
        audit = root / "openspec" / "changes" / change_id / "design" / "figma-audit.md"
        if ui_ctx["has_visual_design"] or audit.is_file():
            gates.append(GateItem(
                id="ui-design-audit",
                command=py_cmd(root, "check-figma-audit.py", ["--change", change_id, "--strict", "--require-framework"]),
                hint="Fix PAGE index, Requirements Coverage, or 6-dimension Requirements-UI Consistency Check in design/figma-audit.md and design/evidence/ui-review.md.",
            ))
        else:
            skip_mode = "no-ui" if not ui_ctx["has_frontend_ui"] else "requirements-direct"
            gates.append(GateItem(
                id="ui-design-audit",
                skip_reason=(
                    f"ui_mode={ui_ctx['effective_ui_mode']} (no Stage 06 visual design; close via "
                    f"`python scripts/workflow.py skip-stage --step 06-figma-design-review "
                    f"--change-id {change_id} --mode {skip_mode} --reason \"...\"`)"
                ),
            ))
        gates.append(maybe_method_evidence_gate(root, step, profile, change_id))

    elif step == "07-detailed-design":
        assert change_id
        ui_ctx = gm.resolve_ui_context(root, change_id)
        cdir = root / "openspec" / "changes" / change_id
        ddir = cdir / "design"
        trace = cdir / "traceability.csv"
        openapi = cdir / "api" / "openapi.yaml"
        api_map = ddir / "api-io-mapping.csv"
        io_cat = ddir / "io-catalog.csv"
        iface_cat = ddir / "interface-catalog.csv"
        audit = ddir / "figma-audit.md"

        gates.append(GateItem(
            id="design-sections",
            command=py_cmd(root, "check-design-sections.py", ["--change", change_id, "--strict"]),
            hint="Fix required design.md sections, Implementation Slice, or responsive rules.",
        ))
        gates.append(GateItem(
            id="test-cases",
            command=py_cmd(root, "check-test-cases.py", ["--change", change_id, "--strict"]),
            hint="Ensure design/test-cases.csv covers every AC/PAGE/operationId with valid columns.",
        ))
        if trace.is_file():
            gates.append(GateItem(
                id="traceability",
                command=py_cmd(root, "check-traceability.py", ["--file", str(trace), "--strict"]),
                hint="Regenerate traceability.csv via `python scripts/gen-traceability.py --change " + change_id + "`.",
            ))
            gates.append(GateItem(
                id="api-traceability",
                command=py_cmd(root, "check-api-traceability.py", ["--change", change_id, "--strict"]),
                hint="Align operationIds between api/openapi.yaml and traceability.csv.",
            ))
        else:
            gates.append(GateItem(id="traceability", skip_reason="traceability.csv absent (optional under unified governance)"))
            gates.append(GateItem(id="api-traceability", skip_reason="traceability.csv absent (optional under unified governance)"))
        if iface_cat.is_file():
            gates.append(GateItem(
                id="interface-catalog",
                command=py_cmd(root, "check-interface-catalog.py", ["--change", change_id, "--strict"]),
            ))
        else:
            gates.append(GateItem(id="interface-catalog", skip_reason="design/interface-catalog.csv absent"))
        if audit.is_file() or ui_ctx["has_visual_design"]:
            gates.append(GateItem(
                id="ui-design-audit",
                command=py_cmd(root, "check-figma-audit.py", ["--change", change_id, "--strict", "--require-framework"]),
            ))
        else:
            gates.append(GateItem(
                id="ui-design-audit",
                skip_reason=f"design/figma-audit.md absent (ui_mode={ui_ctx['effective_ui_mode']})",
            ))
        if ui_ctx["has_frontend_ui"]:
            gates.append(GateItem(
                id="ui-actions",
                command=py_cmd(root, "check-ui-actions.py", ["--change", change_id, "--strict"]),
                hint="Map every interactive control and lifecycle hook in design/ui-actions.csv.",
            ))
        else:
            gates.append(GateItem(id="ui-actions", skip_reason=f"no frontend UI (ui_mode={ui_ctx['effective_ui_mode']})"))
        if change_has_api(root, change_id):
            gates.append(GateItem(
                id="openapi-schema",
                command=py_cmd(root, "check-openapi-schema.py", [str(openapi)]),
                hint="Define concrete field-level properties for every 2xx JSON response in api/openapi.yaml.",
            ))
            gates.append(GateItem(
                id="field-consistency-design",
                command=py_cmd(root, "check-field-consistency.py", ["--change", change_id, "--design-only"]),
                hint="Bind every OpenAPI field in design.md Field Inventory to a real table.column or DERIVED source.",
            ))
            if api_map.is_file() and io_cat.is_file():
                gates.append(GateItem(
                    id="api-io-mapping",
                    command=py_cmd(root, "check-api-io-mapping.py", [str(openapi), str(api_map), str(io_cat), "--strict"]),
                ))
            else:
                gates.append(GateItem(id="api-io-mapping", skip_reason="api-io-mapping.csv/io-catalog.csv absent (optional under unified governance)"))
        else:
            gates.append(GateItem(id="openapi-schema", skip_reason="no active HTTP API (absent or x-api-scope: none)"))
            gates.append(GateItem(id="field-consistency-design", skip_reason="no active HTTP API"))
            gates.append(GateItem(id="api-io-mapping", skip_reason="no active HTTP API"))
        gates.append(GateItem(
            id="baseline-impact",
            command=py_cmd(root, "check-baseline-impact.py", [change_id, "--strict"]),
            hint="Record design recheck (NO_IMPACT/REBASE_REQUIRED) in design/baseline-impact.md.",
        ))
        gates.append(GateItem(
            id="baseline-binding",
            command=py_cmd(root, "baseline-governance.py", ["check-change", "--change-id", change_id, "--phase", "design"]),
            hint="Populate design evidence in design/baseline-binding.json.",
        ))
        gates.append(GateItem(
            id="change-footprint-declaration",
            command=py_cmd(root, "check-change-footprint.py", [change_id, "--declaration-only"]),
            hint="Ensure ### Implementation Slice in design.md declares Owned/Integration paths cleanly.",
        ))
        gates.append(maybe_method_evidence_gate(root, step, profile, change_id))

    elif step == "08-implementation-orchestrator":
        assert change_id
        vbc_args = [change_id]
        if static_identity:
            vbc_args.extend(["--static-identity", static_identity])
        gates.append(GateItem(
            id="verify-before-completion",
            command=py_cmd(root, "verify-before-completion.py", vbc_args),
            hint="Fix failing tests, UI/backend wiring, smoke, or static gates reported by verify-before-completion.py.",
        ))
        gates.append(GateItem(
            id="baseline-binding",
            command=py_cmd(root, "baseline-governance.py", ["check-change", "--change-id", change_id, "--phase", "implementation"]),
            hint="Record implementation evidence in design/baseline-binding.json.",
        ))
        gates.append(GateItem(
            id="change-footprint",
            command=py_cmd(root, "check-change-footprint.py", [change_id]),
            hint="Keep edits inside Owned/Integration paths or declare non-frozen tweaks in design/footprint-delta.json for Stage 09 review.",
        ))
        gates.append(maybe_method_evidence_gate(root, step, profile, change_id))

    elif step == "09-independent-verification":
        assert change_id
        ev_dir = root / "openspec" / "changes" / change_id / "design" / "evidence"
        gates.append(GateItem(
            id="change-footprint-verify",
            command=py_cmd(root, "check-change-footprint.py", [change_id, "--verify"]),
            hint="Confirm working tree diff_sha256 matches Stage 08 implementation-diff.json (and approve any footprint-delta.json).",
        ))
        gates.append(GateItem(
            id="code-review",
            command=py_cmd(root, "check-code-review.py", ["--change", change_id, "--strict"]),
            hint="Complete unified independent code review in design/evidence/code-review.md (Reviewer/Verifier != Builder).",
        ))
        gates.append(GateItem(
            id="independent-verification",
            command=py_cmd(
                root,
                "check-independent-verification.py",
                [
                    "--report", str(ev_dir / "independent-verification-report.md"),
                    "--evidence", str(ev_dir / "independent-verification.json"),
                ],
            ),
            hint="Fix independent-verification.json / report verdict, test_runs, or acceptance_checks.",
        ))
        gates.append(GateItem(
            id="output-context",
            command=py_cmd(root, "check-output-context.py", ["--stage", "09", "--change", change_id]),
            hint="Keep independent-verification-report.md concise (<= 150 lines).",
        ))
        # Stage 09 advisory (non-blocking) visual UI checks: run when visual artifacts
        # and CLI targets are supplied; WARN/SKIP never blocks Stage 09 -> 10.
        ui_ctx = gm.resolve_ui_context(root, change_id)
        design_dir = root / "openspec" / "changes" / change_id / "design"
        if ui_ctx["has_visual_design"]:
            has_token_source = (design_dir / "figma-audit.md").is_file() or (design_dir / "ui-html" / "tokens.css").is_file()
            if tokens and has_token_source:
                tok_args = ["--change", change_id]
                for t in tokens:
                    tok_args.extend(["--tokens", t])
                gates.append(GateItem(
                    id="advisory-design-tokens",
                    command=py_cmd(root, "check-design-tokens.py", tok_args),
                    hint="Advisory visual diff only (non-blocking); review in Stage 10 acceptance.",
                    advisory=True,
                ))
            else:
                gates.append(GateItem(
                    id="advisory-design-tokens",
                    skip_reason="advisory visual check (non-blocking); pass --tokens <token.css> when comparing CSS tokens",
                    advisory=True,
                ))
            layout_csv = design_dir / "figma-layout.csv"
            if base_url and layout_csv.is_file():
                out_rel = f"openspec/changes/{change_id}/design/evidence/independent-figma-layout-check.json"
                gates.append(GateItem(
                    id="advisory-figma-layout",
                    command=py_cmd(root, "check-figma-layout.py", ["--change", change_id, "--base-url", base_url, "--out", out_rel]),
                    hint="Advisory DOM geometry diff only (non-blocking); review in Stage 10 acceptance.",
                    advisory=True,
                ))
            else:
                gates.append(GateItem(
                    id="advisory-figma-layout",
                    skip_reason="advisory visual check (non-blocking); provide opt-in design/figma-layout.csv and --base-url <url> to run",
                    advisory=True,
                ))
        else:
            gates.append(GateItem(
                id="advisory-design-tokens",
                skip_reason=f"no visual design (ui_mode={ui_ctx['effective_ui_mode']})",
                advisory=True,
            ))
            gates.append(GateItem(
                id="advisory-figma-layout",
                skip_reason=f"no visual design (ui_mode={ui_ctx['effective_ui_mode']})",
                advisory=True,
            ))
        gates.append(maybe_method_evidence_gate(root, step, profile, change_id))

    elif step == "10-acceptance-audit":
        assert change_id
        gates.append(GateItem(
            id="acceptance",
            command=py_cmd(root, "check-acceptance.py", [change_id]),
            hint="Fix design/evidence/acceptance.md sign-off and Stage 09 PASS citations.",
        ))
        gates.append(GateItem(
            id="baseline-binding",
            command=py_cmd(root, "baseline-governance.py", ["check-change", "--change-id", change_id, "--phase", "acceptance"]),
            hint="Populate acceptance_verification in design/baseline-binding.json.",
        ))
        gates.append(maybe_openspec_validate(change_id))
        gates.append(GateItem(
            id="output-context",
            command=py_cmd(root, "check-output-context.py", ["--stage", "10", "--change", change_id]),
            hint="Keep design/evidence/acceptance.md concise (<= 120 lines).",
        ))
        gates.append(maybe_method_evidence_gate(root, step, profile, change_id))

    return gates


def execute_gates(root: Path, gates: list[GateItem], *, dry_run: bool) -> list[GateResult]:
    results: list[GateResult] = []
    for item in gates:
        if item.skip_reason:
            results.append(GateResult(id=item.id, status="SKIP", reason=item.skip_reason, advisory=item.advisory))
            continue
        assert item.command is not None
        cmd_str = " ".join(item.command)
        if dry_run:
            results.append(GateResult(id=item.id, status="PLANNED", command=cmd_str, hint=item.hint, advisory=item.advisory))
            continue
        proc = subprocess.run(item.command, cwd=root, capture_output=True, text=True)
        combined = (proc.stdout or "") + (proc.stderr or "")
        status = "PASS" if proc.returncode == 0 else ("WARN" if item.advisory else "FAIL")
        results.append(GateResult(
            id=item.id,
            status=status,
            command=cmd_str,
            hint=item.hint,
            exit_code=proc.returncode,
            output=combined.strip(),
            advisory=item.advisory,
        ))
    return results


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Run all applicable machine gates for a workflow stage.")
    p.add_argument("--step", required=True, help="Stage number (01..10) or full stage ID.")
    p.add_argument("--change-id", "--change", dest="change_id", default="", help="Change ID (required for stages 05..10).")
    p.add_argument("--root", default=str(DEFAULT_ROOT), help="Project root directory.")
    p.add_argument("--dry-run", action="store_true", help="Print resolved gate plan without executing commands.")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON output.")
    p.add_argument("--require-frozen", action="store_true", help="Stage 03: enforce frozen baseline.")
    p.add_argument("--require-superpowers", action="store_true", help="Stage 01: require external Superpowers plugin.")
    p.add_argument("--static-identity", default="", help="Stage 08: pass --static-identity to verify-before-completion.py.")
    p.add_argument("--tokens", action="append", default=[], help="Stage 09 (advisory): CSS token file(s) for check-design-tokens.py.")
    p.add_argument("--base-url", default="", help="Stage 09 (advisory): running frontend base URL for opt-in check-figma-layout.py.")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        step = resolve_step(args.step)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    change_id = args.change_id.strip() or None
    if step in CHANGE_SCOPED_STEPS:
        if not change_id:
            print(f"ERROR: stage {step} requires --change-id <change-id>", file=sys.stderr)
            return 2
        if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", change_id):
            print(f"ERROR: invalid change-id {change_id!r}", file=sys.stderr)
            return 2

    root = Path(args.root).resolve()
    profile = gm.get_governance_profile(root)
    strategy = layout_strategy(root)
    ui_mode = gm.resolve_ui_context(root, change_id)["effective_ui_mode"]
    gates = plan_gates(
        root=root,
        step=step,
        change_id=change_id,
        profile=profile,
        strategy=strategy,
        require_frozen=args.require_frozen,
        require_superpowers=args.require_superpowers,
        static_identity=args.static_identity,
        tokens=args.tokens,
        base_url=args.base_url,
    )
    results = execute_gates(root, gates, dry_run=args.dry_run)
    failed = [r for r in results if r.status == "FAIL"]

    if args.json:
        payload: dict[str, Any] = {
            "step": step,
            "change_id": change_id,
            "profile": profile,
            "ui_mode": ui_mode,
            "strategy": strategy,
            "dry_run": args.dry_run,
            "status": "PLANNED" if args.dry_run else ("FAIL" if failed else "PASS"),
            "checks": [
                {
                    "id": r.id,
                    "status": r.status,
                    "advisory": r.advisory,
                    "command": r.command,
                    "reason": r.reason,
                    "hint": r.hint,
                    "exit_code": r.exit_code,
                    "output": r.output,
                }
                for r in results
            ],
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 1 if failed else 0

    header = f"STAGE_CHECK step={step} profile={profile} ui_mode={ui_mode} strategy={strategy}"
    if change_id:
        header += f" change={change_id}"
    if args.dry_run:
        header += " mode=dry-run"
    print(header)
    for r in results:
        if r.status == "SKIP":
            print(f"  [SKIP] {r.id}: {r.reason}")
        elif r.status == "PLANNED":
            print(f"  [PLAN] {r.id}: {r.command}")
        elif r.status == "PASS":
            summary = r.output.splitlines()[-1] if r.output else "ok"
            tag = "PASS/ADVISORY" if r.advisory else "PASS"
            print(f"  [{tag}] {r.id}: {summary}")
        elif r.status == "WARN":
            print(f"  [WARN/ADVISORY] {r.id} (exit {r.exit_code}, non-blocking)")
            for line in r.output.splitlines():
                print(f"         {line}")
            if r.hint:
                print(f"         HINT: {r.hint}")
        else:
            print(f"  [FAIL] {r.id} (exit {r.exit_code})")
            for line in r.output.splitlines():
                print(f"         {line}")
            if r.hint:
                print(f"         HINT: {r.hint}")

    if args.dry_run:
        planned = sum(1 for r in results if r.status == "PLANNED")
        skipped = sum(1 for r in results if r.status == "SKIP")
        print(f"STAGE_CHECK_DRY_RUN ({planned} planned, {skipped} skipped)")
        return 0
    if failed:
        print(f"STAGE_CHECK_FAILED ({len(failed)} failed: {', '.join(r.id for r in failed)})")
        return 1
    passed = sum(1 for r in results if r.status == "PASS")
    warned = sum(1 for r in results if r.status == "WARN")
    skipped = sum(1 for r in results if r.status == "SKIP")
    warn_part = f", {warned} advisory warning(s)" if warned else ""
    print(f"STAGE_CHECK_PASSED ({passed} passed{warn_part}, {skipped} skipped)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
