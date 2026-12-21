#!/usr/bin/env python3
"""Single-command Stage 08 entry setup and compact work card generator.

Runs the required Stage 08 Phase 1 setup steps in one fail-closed pass:
  1. workflow.py check-entry --step 08-implementation-orchestrator --change-id <id>
  2. baseline-governance.py check-change --change-id <id> --phase design
  3. implementation-snapshot.py <id>
  4. code-context.py <id> (when strategy != none)

Then prints a compact Stage 08 Work Card (< 1.5 KB) with slice boundaries,
scope counts (tasks/API/UI/tests), and recommended worker split.

Usage:
  python scripts/stage08-init.py <change-id> [--force-snapshot --reason "<why>"] [--skip-entry-checks] [--root <dir>]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
def _resolve_script(base: Path, name: str) -> Path:
    candidate = base / "scripts" / name
    return candidate if candidate.is_file() else SCRIPTS_DIR / name


def _run_step(label: str, cmd: list[str], cwd: Path) -> tuple[bool, str]:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    combined = (proc.stdout or "") + (("\n" + proc.stderr) if proc.stderr else "")
    return proc.returncode == 0, combined.strip()


def _count_tasks(tasks_path: Path) -> tuple[int, int]:
    if not tasks_path.is_file():
        return 0, 0
    text = tasks_path.read_text(encoding="utf-8", errors="replace")
    todo = len(re.findall(r"(?m)^\s*-\s*\[\s\]\s+", text))
    done = len(re.findall(r"(?m)^\s*-\s*\[[xX]\]\s+", text))
    return todo, done


def _count_openapi_ops(openapi_path: Path) -> int:
    if not openapi_path.is_file():
        return 0
    text = openapi_path.read_text(encoding="utf-8", errors="replace")
    return len(re.findall(r"(?m)^\s*operationId\s*:", text))


def _load_csv_quiet(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    try:
        with path.open(newline="", encoding="utf-8-sig") as handle:
            return list(csv.DictReader(handle))
    except OSError:
        return []


def build_work_card(base: Path, change_id: str) -> str:
    change_dir = base / "openspec" / "changes" / change_id
    design_dir = change_dir / "design"
    gov_profile = gm.get_governance_profile(base)
    ui_ctx = gm.resolve_ui_context(base, change_id)
    try:
        strategy = gm.strategy(root=base)
    except RuntimeError:
        strategy = "none"

    design_path = change_dir / "design.md"
    parsed = gm.parse_slice(design_path.read_text(encoding="utf-8", errors="replace")) if design_path.is_file() else {}
    owned = [p for p in (parsed.get("owned") or []) if p and not p.upper().startswith("N/A")]
    integration = [e.get("path", "") for e in (parsed.get("integration") or []) if e.get("path")]

    todo_tasks, done_tasks = _count_tasks(change_dir / "tasks.md")
    op_count = _count_openapi_ops(change_dir / "api" / "openapi.yaml")

    ui_rows = _load_csv_quiet(design_dir / "ui-actions.csv")
    ui_pages = sorted({(r.get("page_id") or "").strip() for r in ui_rows if (r.get("page_id") or "").strip()})

    tc_rows = _load_csv_quiet(design_dir / "test-cases.csv")
    auto_tcs = 0
    manual_tcs = 0
    for r in tc_rows:
        if (r.get("status") or "").strip().lower() == "n/a":
            continue
        if (r.get("level") or "").strip().lower() == "manual" or (r.get("automation") or "").strip().lower().startswith("manual"):
            manual_tcs += 1
        elif (r.get("test_id") or "").strip():
            auto_tcs += 1

    gates_path = base / "docs" / "architecture" / "quality-gates.json"
    stacks: list[str] = []
    if gates_path.is_file():
        try:
            gdoc = json.loads(gates_path.read_text(encoding="utf-8"))
            for s in gdoc.get("stacks") or []:
                if isinstance(s, dict):
                    stacks.append(f"{s.get('id', '?')}({s.get('root', '.')})")
        except (OSError, json.JSONDecodeError):
            pass

    lines = [
        f"# Stage 08 Work Card: `{change_id}`",
        f"- Governance: `{gov_profile}` | UI mode: `{ui_ctx['effective_ui_mode']}` | Strategy: `{strategy}` | Stacks: {', '.join(stacks) if stacks else 'unconfigured'}",
        f"- Slice Owned paths: {', '.join(owned) if owned else 'N/A'}",
        f"- Slice Integration paths: {', '.join(integration) if integration else 'none'}",
        f"- Scope: tasks `{todo_tasks}` open / `{done_tasks}` done | OpenAPI ops `{op_count}` | UI `{len(ui_rows)}` controls across `{len(ui_pages)}` page(s) | Tests `{auto_tcs}` auto / `{manual_tcs}` manual",
        "- Core coding reads (load per active slice, not all at once):",
        f"  - `openspec/changes/{change_id}/tasks.md` + active section of `openspec/changes/{change_id}/design.md`",
    ]
    if op_count:
        lines.append(f"  - Backend: `openspec/changes/{change_id}/api/openapi.yaml` + backend rows of `design/test-cases.csv`")
    if ui_ctx["has_frontend_ui"] and (ui_rows or ui_pages):
        if ui_ctx["has_visual_design"]:
            ui_ref = "design/figma-code/<PAGE>.<ext>" if (design_dir / "figma-code").is_dir() else "design/ui-html/"
            lines.append(
                f"  - Frontend ({', '.join(ui_pages)}): `design/ui-actions.csv` + `{ui_ref}` + frontend rows of `design/test-cases.csv`"
            )
        else:
            lines.append(
                f"  - Frontend ({', '.join(ui_pages)}, requirements-direct): `design/ui-actions.csv` + `design.md` routes/events + frontend rows of `design/test-cases.csv`"
            )
    stack_refs = gm.detect_stack_references(base)
    if stack_refs:
        short_refs = ", ".join(f"`{r}`" for r in stack_refs)
        lines.append(f"- Stack refs (load active stack only): {short_refs}")
    if len(stacks) > 1 or len(ui_pages) > 2 or todo_tasks > 10:
        lines.append(
            "- Context split hint: multi-stack, multi-page, or milestone-sized tasks — execute Phase 2 in focused batches (e.g. schema/backend -> frontend -> integration) via `code-context.py <id> --stack <root>`."
        )
    lines.append(
        f"- Finish: `verify-before-completion.py {change_id} --static-identity <builder>` -> `check-change-footprint.py {change_id}` -> `request-review` (unified independent code review + verification runs in Stage 09)."
    )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("change_id", metavar="change-id")
    parser.add_argument("--force-snapshot", action="store_true", help="Pass --force to implementation-snapshot.py on rework")
    parser.add_argument("--reason", default="", help="Reason required when --force-snapshot is used")
    parser.add_argument("--skip-entry-checks", action="store_true", help="Skip workflow/baseline entry checks (for offline work-card preview only)")
    parser.add_argument("--root", type=Path, default=None, help="Project root directory")
    args = parser.parse_args(argv)

    base = args.root.resolve() if args.root is not None else ROOT
    change_id = args.change_id.strip()
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", change_id):
        print(f"ERROR: invalid change-id {change_id!r}", file=sys.stderr)
        return 2

    if not args.skip_entry_checks:
        ok, out = _run_step(
            "check-entry",
            [sys.executable, str(_resolve_script(base, "workflow.py")), "check-entry", "--step", "08-implementation-orchestrator", "--change-id", change_id],
            base,
        )
        if not ok:
            print("STAGE08_INIT_BLOCKED: workflow.py check-entry failed:\n" + out, file=sys.stderr)
            return 1

        if (base / "docs" / "architecture" / "baseline-manifest.json").is_file():
            ok, out = _run_step(
                "baseline-governance",
                [sys.executable, str(_resolve_script(base, "baseline-governance.py")), "check-change", "--change-id", change_id, "--phase", "design"],
                base,
            )
            if not ok:
                print("STAGE08_INIT_BLOCKED: baseline-governance check-change failed:\n" + out, file=sys.stderr)
                return 1

        snap_cmd = [sys.executable, str(_resolve_script(base, "implementation-snapshot.py")), change_id]
        if args.force_snapshot:
            snap_cmd.extend(["--force", "--reason", args.reason or "rework"])
        ok, out = _run_step("implementation-snapshot", snap_cmd, base)
        if not ok:
            print("STAGE08_INIT_BLOCKED: implementation-snapshot.py failed:\n" + out, file=sys.stderr)
            return 1

        ok, out = _run_step(
            "code-context",
            [sys.executable, str(_resolve_script(base, "code-context.py")), change_id, "--root", str(base)],
            base,
        )
        if not ok:
            print("STAGE08_INIT_BLOCKED: code-context.py failed:\n" + out, file=sys.stderr)
            return 1

    print(build_work_card(base, change_id), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
