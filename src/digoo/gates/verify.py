"""Native project toolchain test & quality-gate executor."""
from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

from digoo.domain import Diagnostic, Severity


def run_quality_gates_config(root: Path) -> list[Diagnostic]:
    """Run stack test/typecheck/lint commands declared in docs/architecture/quality-gates.json.

    When quality-gates.json is absent, returns empty diagnostics (explicitly opt-in for early repos).
    """
    qg_path = Path(root) / "docs" / "architecture" / "quality-gates.json"
    if not qg_path.is_file():
        return []
    try:
        cfg = json.loads(qg_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [Diagnostic("QUALITY_GATES_PARSE", Severity.ERROR, str(exc), path="docs/architecture/quality-gates.json")]

    stacks = cfg.get("stacks") or []
    if not isinstance(stacks, list):
        return [Diagnostic("QUALITY_GATES_FORMAT", Severity.ERROR, "stacks must be a list")]

    diags: list[Diagnostic] = []
    for stack in stacks:
        if not isinstance(stack, dict):
            continue
        sid = str(stack.get("id") or "stack")
        cwd = Path(root) / str(stack.get("path") or ".")
        timeout = int(stack.get("timeout_seconds") or 300)
        for key in ("typecheck_cmd", "lint_cmd", "test_cmd"):
            cmd = str(stack.get(key) or "").strip()
            if not cmd:
                continue
            try:
                proc = subprocess.run(
                    cmd,
                    shell=True,
                    cwd=str(cwd),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=timeout,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                diags.append(
                    Diagnostic(
                        "TOOLCHAIN_TIMEOUT",
                        Severity.ERROR,
                        f"Stack {sid} {key} timed out after {timeout}s: {cmd}",
                    )
                )
                continue
            if proc.returncode != 0:
                tail = ((proc.stdout or "") + (proc.stderr or "")).strip().splitlines()[-3:]
                diags.append(
                    Diagnostic(
                        "TOOLCHAIN_CMD_FAILED",
                        Severity.ERROR,
                        f"Stack {sid} {key} exited {proc.returncode}: {' | '.join(tail)}",
                        fix_hint=f"Re-run `{cmd}` in `{cwd}` and fix failures.",
                    )
                )
    return diags


def validate_quality_gates_file(root: Path) -> list[Diagnostic]:
    qg_path = Path(root) / "docs" / "architecture" / "quality-gates.json"
    if not qg_path.is_file():
        return []
    try:
        doc: Any = json.loads(qg_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return [Diagnostic("QG_PARSE", Severity.ERROR, str(exc), path="docs/architecture/quality-gates.json")]
    stacks = doc.get("stacks") if isinstance(doc, dict) else None
    if not isinstance(stacks, list) or not stacks:
        return [
            Diagnostic(
                "QG_EMPTY",
                Severity.ERROR,
                "quality-gates.json must declare at least one stack entry",
                path="docs/architecture/quality-gates.json",
            )
        ]
    diags: list[Diagnostic] = []
    for st in stacks:
        if not isinstance(st, dict) or not st.get("id") or not st.get("test_cmd"):
            diags.append(
                Diagnostic(
                    "QG_STACK_INVALID",
                    Severity.ERROR,
                    "Each stack in quality-gates.json requires 'id' and 'test_cmd'",
                    path="docs/architecture/quality-gates.json",
                )
            )
    return diags
