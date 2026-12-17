#!/usr/bin/env python3
"""Cross-platform pre-completion verification gate (Windows / macOS / Linux).

Usage:
  python scripts/verify-before-completion.py <change-id>
    [--openapi <file>] [--test-dir <dir>]...
    [--skip-tests] [--skip-smoke] [--skip-static]
    [--stack <id>]... [--all-stacks]
    [--static-output <path>] [--static-identity <name>]
    [--root <path>]
  python scripts/verify-before-completion.py <change-id> --smoke-only
    [--stack <id>]... [--all-stacks] [--root <path>]
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_common

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TEST_TIMEOUT_SECONDS = 600
DEFAULT_SMOKE_TIMEOUT_SECONDS = 120

SCAN_SUFFIXES = {
    ".md", ".java", ".kt", ".ts", ".tsx", ".js", ".jsx",
    ".py", ".go", ".yaml", ".yml", ".json", ".sql", ".sh",
}
MARKER_RE = re.compile(r"TODO|FIXME|XXX")
UI_NA_RE = re.compile(r"^- (?:设计来源状态|Design source status)[:：]\s*N/A\s*$", re.M)


def _find_tool(name: str) -> str | None:
    return shutil.which(name)


def _resolve_script(base: Path, name: str) -> Path:
    candidate = base / "scripts" / name
    if candidate.is_file():
        return candidate
    return Path(__file__).resolve().parent / name


def _to_posix_rel(path: Path, base: Path) -> str:
    try:
        return path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        return str(path).replace("\\", "/")


def _positive_int(value, default: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        return default
    return value


def _ui_is_declared(base: Path, change_id: str) -> bool:
    design_dir = base / "openspec" / "changes" / change_id / "design"
    audit = design_dir / "figma-audit.md"
    if audit.is_file():
        try:
            text = audit.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return True
        return not UI_NA_RE.search(text)
    return (
        (design_dir / "ui-actions.csv").is_file()
        or (design_dir / "figma-layout.csv").is_file()
        or (design_dir / "figma-code").is_dir()
    )


def _run_shell_command(
    command: str, cwd: Path, *, timeout: int, capture: bool = False
) -> tuple[int, str, bool]:
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(cwd),
            stdout=subprocess.PIPE if capture else None,
            stderr=subprocess.STDOUT if capture else None,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
        return proc.returncode, proc.stdout or "", False
    except subprocess.TimeoutExpired as exc:
        raw_out = exc.stdout if exc.stdout is not None else exc.output
        if isinstance(raw_out, bytes):
            out = raw_out.decode("utf-8", errors="replace")
        else:
            out = str(raw_out or "")
        out = out + f"\n[TIMEOUT after {timeout}s]\n"
        return 124, out, True


def _run(cmd: list[str], cwd: Path, *, check_output: bool = False) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(cwd),
        capture_output=check_output,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


def _run_test_dir(test_dir: Path) -> int:
    if not test_dir.is_dir():
        print(f"ERROR: test directory not found: {test_dir}", file=sys.stderr)
        return 2
    if (test_dir / "package.json").is_file():
        npm = _find_tool("npm")
        if not npm:
            print("ERROR: npm not found on PATH", file=sys.stderr)
            return 2
        return _run([npm, "test"], test_dir).returncode
    if (test_dir / "pyproject.toml").is_file() or (test_dir / "pytest.ini").is_file() or (test_dir / "setup.py").is_file():
        pytest_bin = _find_tool("pytest")
        cmd = [pytest_bin] if pytest_bin else [sys.executable, "-m", "pytest"]
        return _run(cmd, test_dir).returncode
    if (test_dir / "pom.xml").is_file():
        mvn = _find_tool("mvn")
        if not mvn:
            print("ERROR: mvn not found on PATH", file=sys.stderr)
            return 2
        return _run([mvn, "test"], test_dir).returncode
    if (test_dir / "build.gradle").is_file() or (test_dir / "build.gradle.kts").is_file():
        gradlew = test_dir / ("gradlew.bat" if os.name == "nt" else "gradlew")
        cmd = [str(gradlew), "test"] if gradlew.is_file() else [_find_tool("gradle") or "gradle", "test"]
        return _run(cmd, test_dir).returncode
    if (test_dir / "go.mod").is_file():
        go_bin = _find_tool("go")
        if not go_bin:
            print("ERROR: go not found on PATH", file=sys.stderr)
            return 2
        return _run([go_bin, "test", "./..."], test_dir).returncode
    print(f"ERROR: unrecognized test project in {test_dir}", file=sys.stderr)
    return 2


def verify(args: argparse.Namespace) -> int:
    if getattr(args, "smoke_only", False):
        return run_smoke_only(args)
    base = args.root.resolve() if args.root is not None else ROOT
    change_id = args.change_id

    git_bin = _find_tool("git")
    if not git_bin:
        print("git is required for diff checks", file=sys.stderr)
        return 2
    openspec_bin = _find_tool("openspec")
    if not openspec_bin:
        print("OpenSpec CLI is required for completion verification.", file=sys.stderr)
        return 2

    # 1. OpenSpec strict validation
    rc = _run([openspec_bin, "validate", change_id, "--strict"], base).returncode
    if rc != 0:
        return rc

    # 2. Git whitespace / conflict marker checks
    for diff_cmd in ([git_bin, "diff", "--check"], [git_bin, "diff", "--cached", "--check"]):
        rc = _run(diff_cmd, base).returncode
        if rc != 0:
            return rc

    # 3. Warn on TODO/FIXME/XXX in changed text files
    changed: set[str] = set()
    for list_cmd in (
        [git_bin, "diff", "--name-only"],
        [git_bin, "diff", "--cached", "--name-only"],
        [git_bin, "ls-files", "--others", "--exclude-standard"],
    ):
        proc = _run(list_cmd, base, check_output=True)
        if proc.returncode == 0:
            for line in proc.stdout.splitlines():
                line = line.strip()
                if line:
                    changed.add(line)
    for rel in sorted(changed):
        fpath = base / rel
        if not fpath.is_file() or fpath.suffix.lower() not in SCAN_SUFFIXES:
            continue
        try:
            text = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        hits = [
            f"{idx}:{line}"
            for idx, line in enumerate(text.splitlines(), 1)
            if MARKER_RE.search(line)
        ]
        if hits:
            for hit in hits:
                print(hit)
            print(f"WARN: unresolved marker in {rel}")

    # 4. Optional OpenAPI validation
    if args.openapi:
        validate_sh = base / "scripts" / "validate-openapi.sh"
        bash_bin = _find_tool("bash")
        if validate_sh.is_file() and bash_bin:
            rc = _run([bash_bin, str(validate_sh), args.openapi], base).returncode
            if rc != 0:
                return rc
        else:
            openapi_path = (base / args.openapi).resolve()
            if not openapi_path.is_file() or openapi_path.stat().st_size == 0:
                print(f"ERROR: OpenAPI file missing or empty: {args.openapi}", file=sys.stderr)
                return 2

    # Resolve affected stacks when quality-gates.json is present
    gates_doc, gates_error = _load_gates_doc(base)
    if gates_error is not None:
        return gates_error
    has_gates = gates_doc is not None
    affected_stacks: list[dict] = []
    if has_gates:
        affected_stacks, stack_error = _resolve_stacks_for_run(
            base, change_id, gates_doc, args
        )
        if stack_error is not None:
            return stack_error
    elif getattr(args, "all_stacks", False) or getattr(args, "stack", None):
        print(
            "ERROR: --all-stacks/--stack require docs/architecture/quality-gates.json",
            file=sys.stderr,
        )
        return 2

    # 5. Tests & test execution closure
    if args.skip_tests:
        print(
            "WARNING: tests explicitly skipped by --skip-tests. Do not treat this run as full verification."
        )
    elif not has_gates:
        if not args.test_dir:
            print(
                "Provide at least one --test-dir or explicitly use --skip-tests; tests are not silently skipped.",
                file=sys.stderr,
            )
            return 2
        for raw_dir in args.test_dir:
            td = (base / raw_dir).resolve()
            rc = _run_test_dir(td)
            if rc != 0:
                return rc
    else:
        if not affected_stacks:
            print(
                "ERROR: could not determine affected stacks from changed files or the Change "
                "Implementation Slice paths; select stacks with --stack <id> or --all-stacks, "
                "or explicitly pass --skip-tests/--skip-smoke.",
                file=sys.stderr,
            )
            return 2
        covered_dirs: set[Path] = set()
        for stack in affected_stacks:
            stack_id = str(stack.get("id") or stack.get("root") or "unknown")
            stack_root_rel = str(stack.get("root") or ".")
            stack_dir = (base / stack_root_rel).resolve()
            covered_dirs.add(stack_dir)
            test_cfg = stack.get("test")
            if (
                isinstance(test_cfg, dict)
                and isinstance(test_cfg.get("command"), str)
                and test_cfg["command"].strip()
            ):
                timeout = _positive_int(
                    test_cfg.get("timeout_seconds"), DEFAULT_TEST_TIMEOUT_SECONDS
                )
                rc, _out, timed_out = _run_shell_command(
                    test_cfg["command"].strip(), stack_dir, timeout=timeout, capture=False
                )
                if timed_out:
                    print(
                        f"ERROR: test command for affected stack {stack_id!r} timed out after {timeout}s",
                        file=sys.stderr,
                    )
                    return 1
                if rc != 0:
                    print(
                        f"ERROR: test command failed for affected stack {stack_id!r} (exit {rc})",
                        file=sys.stderr,
                    )
                    return rc
            else:
                rc = _run_test_dir(stack_dir)
                if rc != 0:
                    print(
                        f"ERROR: affected stack {stack_id!r} ({stack_root_rel}) has no test.command "
                        f"and fallback test execution failed",
                        file=sys.stderr,
                    )
                    return 1
        for raw_dir in args.test_dir:
            td = (base / raw_dir).resolve()
            if td in covered_dirs:
                continue
            rc = _run_test_dir(td)
            if rc != 0:
                return rc

        test_cases_csv = base / "openspec" / "changes" / change_id / "design" / "test-cases.csv"
        has_report_format = any(
            isinstance(stack.get("test"), dict)
            and bool(str(stack["test"].get("report_format") or "").strip())
            for stack in affected_stacks
        )
        if test_cases_csv.is_file() and has_report_format:
            rc = _run(
                [
                    sys.executable,
                    str(_resolve_script(base, "check-test-execution.py")),
                    "--change",
                    change_id,
                    "--root",
                    str(base),
                    "--strict",
                ],
                base,
            ).returncode
            if rc != 0:
                return rc

    # 6. Smoke checks (when configured on affected stacks)
    if args.skip_smoke:
        print(
            "WARNING: smoke checks explicitly skipped by --skip-smoke. Do not treat this run as full verification."
        )
    elif has_gates:
        if not affected_stacks:
            print(
                "ERROR: could not determine affected stacks from changed files or the Change "
                "Implementation Slice paths; cannot run smoke checks. Select stacks with "
                "--stack <id> or --all-stacks, or explicitly pass --skip-smoke.",
                file=sys.stderr,
            )
            return 2
        rc, _smoke_ran = _run_smoke_checks(
            base,
            change_id,
            affected_stacks,
            gates_doc,
            bool(getattr(args, "require_smoke", False)),
        )
        if rc != 0:
            return rc

    # 7. UI wiring gate (when UI is declared for this Change)
    if _ui_is_declared(base, change_id):
        rc = _run(
            [
                sys.executable,
                str(_resolve_script(base, "check-ui-wiring.py")),
                "--change",
                change_id,
                "--root",
                str(base),
                "--strict",
            ],
            base,
        ).returncode
        if rc != 0:
            return rc

    # 7b. Backend wiring gate (when OpenAPI contract exists for this Change)
    openapi_contract = base / "openspec" / "changes" / change_id / "api" / "openapi.yaml"
    if openapi_contract.is_file():
        rc = _run(
            [
                sys.executable,
                str(_resolve_script(base, "check-backend-wiring.py")),
                "--change",
                change_id,
                "--root",
                str(base),
            ],
            base,
        ).returncode
        if rc != 0:
            return rc

        # 7c. Cross-layer DB <-> Backend <-> OpenAPI <-> Frontend field consistency gate
        rc = _run(
            [
                sys.executable,
                str(_resolve_script(base, "check-field-consistency.py")),
                "--change",
                change_id,
                "--root",
                str(base),
            ],
            base,
        ).returncode
        if rc != 0:
            return rc

    # 8. Static analysis gates (when configured)
    if args.skip_static:
        print("WARNING: static analysis explicitly skipped")
    elif has_gates:
        static_evidence = (
            args.static_output
            or f"openspec/changes/{change_id}/design/evidence/static-analysis.json"
        )
        static_identity = args.static_identity or os.environ.get("STATIC_IDENTITY") or "AGENT"
        rc = _run(
            [
                sys.executable,
                str(_resolve_script(base, "run-quality-gates.py")),
                change_id,
                "--output",
                static_evidence,
                "--root",
                str(base),
                "--identity",
                static_identity,
            ],
            base,
        ).returncode
        if rc != 0:
            return rc
        rc = _run(
            [
                sys.executable,
                str(_resolve_script(base, "check-static-analysis.py")),
                "--change",
                change_id,
                "--root",
                str(base),
                "--strict",
                "--evidence",
                static_evidence,
            ],
            base,
        ).returncode
        if rc != 0:
            return rc

    print("Git status (inspect; this script never commits or archives):")
    _run([git_bin, "status", "--short"], base)
    skipped_parts: list[str] = []
    if args.skip_tests:
        skipped_parts.append("tests")
    if args.skip_smoke:
        skipped_parts.append("smoke checks")
    if args.skip_static:
        skipped_parts.append("static analysis")
    if args.skip_tests and not args.skip_smoke and not args.skip_static:
        print(
            "Partial verification completed; NOT a full completion gate because tests were skipped."
        )
    elif args.skip_static and not args.skip_tests and not args.skip_smoke:
        print(
            "Partial verification completed; NOT a full completion gate because static analysis was skipped."
        )
    elif skipped_parts:
        if len(skipped_parts) == 1:
            skipped_text = f"{skipped_parts[0]} were skipped"
        elif len(skipped_parts) == 2:
            skipped_text = f"{skipped_parts[0]} and {skipped_parts[1]} were skipped"
        else:
            skipped_text = f"{', '.join(skipped_parts[:-1])}, and {skipped_parts[-1]} were skipped"
        print(
            f"Partial verification completed; NOT a full completion gate because {skipped_text}."
        )
    else:
        print(
            "Configured verification commands completed. Human/code review and product acceptance still required."
        )
    return 0


def _load_gates_doc(base: Path) -> tuple[dict | None, int | None]:
    gates_path = base / "docs" / "architecture" / "quality-gates.json"
    if not gates_path.is_file():
        return None, None
    try:
        parsed = json.loads(gates_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: failed to read {gates_path}: {exc}", file=sys.stderr)
        return None, 2
    if not isinstance(parsed, dict):
        print(f"ERROR: {gates_path} must contain a JSON object", file=sys.stderr)
        return None, 2
    return parsed, None


def _select_explicit_stacks(
    gates_doc: dict, args: argparse.Namespace
) -> tuple[list[dict] | None, bool]:
    stacks = [
        stack for stack in (gates_doc.get("stacks") or []) if isinstance(stack, dict)
    ]
    all_stacks = bool(getattr(args, "all_stacks", False))
    requested = list(getattr(args, "stack", None) or [])
    if all_stacks and requested:
        print(
            "ERROR: --all-stacks cannot be combined with --stack",
            file=sys.stderr,
        )
        return None, False
    if all_stacks:
        if not stacks:
            print(
                "ERROR: --all-stacks requested, but docs/architecture/quality-gates.json defines no stacks",
                file=sys.stderr,
            )
            return None, False
        return stacks, True
    if not requested:
        return None, True
    by_id = {
        str(stack.get("id")): stack
        for stack in stacks
        if stack.get("id") is not None
    }
    selected: list[dict] = []
    for stack_id in requested:
        if stack_id not in by_id:
            available = ", ".join(sorted(by_id)) or "(none)"
            print(
                f"ERROR: unknown stack id {stack_id!r}; available stacks in "
                f"docs/architecture/quality-gates.json: {available}",
                file=sys.stderr,
            )
            return None, False
        if by_id[stack_id] not in selected:
            selected.append(by_id[stack_id])
    return selected, True


def _resolve_stacks_for_run(
    base: Path, change_id: str, gates_doc: dict, args: argparse.Namespace
) -> tuple[list[dict], int | None]:
    affected_stacks, uncovered_layout_roots, _changed_files = (
        gate_common.resolve_affected_stacks(base, change_id, gates_doc)
    )
    if uncovered_layout_roots:
        roots_str = ", ".join(uncovered_layout_roots)
        print(
            f"ERROR: changed files fall under code-layout.json root(s) not covered by "
            f"docs/architecture/quality-gates.json: {roots_str}",
            file=sys.stderr,
        )
        return [], 1
    explicit, ok = _select_explicit_stacks(gates_doc, args)
    if not ok:
        return [], 2
    if explicit is not None:
        return explicit, None
    if not affected_stacks:
        fallback = gate_common.resolve_slice_affected_stacks(base, change_id, gates_doc)
        if fallback:
            ids = ", ".join(
                str(stack.get("id") or stack.get("root") or "unknown")
                for stack in fallback
            )
            print(
                "INFO: no affected stacks detected from changed files; "
                f"resolved stacks from Implementation Slice paths: {ids}"
            )
            affected_stacks = fallback
    return affected_stacks, None


def _run_smoke_checks(
    base: Path,
    change_id: str,
    affected_stacks: list[dict],
    gates_doc: dict,
    require_smoke: bool,
) -> tuple[int, bool]:
    """Run configured smoke commands for affected stacks and write smoke-check.json.

    Returns ``(exit_code, smoke_ran)``.
    """
    smoke_stacks = [
        stack
        for stack in affected_stacks
        if isinstance(stack.get("smoke"), dict)
        and isinstance(stack["smoke"].get("command"), str)
        and stack["smoke"]["command"].strip()
    ]
    if smoke_stacks:
        evidence_dir = base / "openspec" / "changes" / change_id / "design" / "evidence"
        smoke_logs_dir = evidence_dir / "smoke-logs"
        smoke_logs_dir.mkdir(parents=True, exist_ok=True)
        smoke_results: list[dict] = []
        for stack in smoke_stacks:
            stack_id = str(stack.get("id") or "stack")
            stack_root_rel = str(stack.get("root") or ".").replace("\\", "/")
            stack_dir = (base / stack_root_rel).resolve()
            smoke_cfg = stack["smoke"]
            smoke_cmd = smoke_cfg["command"].strip()
            timeout = _positive_int(
                smoke_cfg.get("timeout_seconds"), DEFAULT_SMOKE_TIMEOUT_SECONDS
            )
            rc, out, timed_out = _run_shell_command(
                smoke_cmd, stack_dir, timeout=timeout, capture=True
            )
            log_path = smoke_logs_dir / f"{stack_id}.log"
            log_path.write_text(out, encoding="utf-8")
            entry: dict = {
                "stack_id": stack_id,
                "command": smoke_cmd,
                "cwd": stack_root_rel,
                "exit_code": rc,
                "log": _to_posix_rel(log_path, base),
            }
            if timed_out:
                entry["timed_out"] = True
            smoke_results.append(entry)

        smoke_verdict = "PASS" if all(r["exit_code"] == 0 for r in smoke_results) else "FAIL"
        smoke_payload = {
            "schema_version": "1.0",
            "change_id": change_id,
            "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
            "results": smoke_results,
            "verdict": smoke_verdict,
        }
        smoke_out = evidence_dir / "smoke-check.json"
        smoke_out.parent.mkdir(parents=True, exist_ok=True)
        smoke_out.write_text(
            json.dumps(smoke_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        if smoke_verdict != "PASS":
            print(
                f"ERROR: smoke check failed; see {_to_posix_rel(smoke_out, base)}",
                file=sys.stderr,
            )
            return 1, True
        return 0, True
    if _is_cross_stack_change(affected_stacks, _ui_is_declared(base, change_id)):
        policy = gates_doc.get("policy") if isinstance(gates_doc, dict) and isinstance(gates_doc.get("policy"), dict) else {}
        require_cross_smoke = bool(require_smoke or policy.get("require_cross_stack_smoke"))
        msg = (
            "cross-stack Change (backend + frontend) has no smoke.command configured in "
            "docs/architecture/quality-gates.json; real end-to-end auth/routing integration "
            "was NOT verified."
        )
        if require_cross_smoke:
            print(f"ERROR: {msg}", file=sys.stderr)
            return 1, False
        print(f"WARNING: {msg}")
    return 0, False


def run_smoke_only(args: argparse.Namespace) -> int:
    base = args.root.resolve() if args.root is not None else ROOT
    change_id = args.change_id
    if args.skip_smoke:
        print("ERROR: --smoke-only cannot be combined with --skip-smoke", file=sys.stderr)
        return 2
    gates_doc, gates_error = _load_gates_doc(base)
    if gates_error is not None:
        return gates_error
    if gates_doc is None:
        print(
            "ERROR: --smoke-only requires docs/architecture/quality-gates.json",
            file=sys.stderr,
        )
        return 2
    affected_stacks, stack_error = _resolve_stacks_for_run(
        base, change_id, gates_doc, args
    )
    if stack_error is not None:
        return stack_error
    if not affected_stacks:
        print(
            "ERROR: could not determine affected stacks from changed files or the Change "
            "Implementation Slice paths; select stacks with --stack <id> or --all-stacks.",
            file=sys.stderr,
        )
        return 2
    rc, ran = _run_smoke_checks(
        base,
        change_id,
        affected_stacks,
        gates_doc,
        bool(getattr(args, "require_smoke", False)),
    )
    if rc != 0:
        return rc
    if not ran:
        print(
            "ERROR: no smoke.command configured for the affected stack(s) in "
            "docs/architecture/quality-gates.json; smoke-check.json was not written.",
            file=sys.stderr,
        )
        return 1
    print(
        "Smoke checks regenerated openspec/changes/"
        f"{change_id}/design/evidence/smoke-check.json."
    )
    return 0


def _is_cross_stack_change(affected_stacks: list[dict], ui_declared: bool) -> bool:
    """Return True when the Change spans both a backend stack and a frontend/UI stack."""
    frontend_langs = {"typescript", "javascript"}
    has_backend = any(
        str(s.get("language") or "").strip().lower() not in frontend_langs
        and not isinstance(s.get("ui_wiring"), dict)
        for s in affected_stacks
    )
    has_frontend = ui_declared or any(
        isinstance(s.get("ui_wiring"), dict)
        or str(s.get("language") or "").strip().lower() in frontend_langs
        for s in affected_stacks
    )
    return has_backend and has_frontend


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify-before-completion.py",
        description="Run OpenSpec validation, git diff checks, affected-stack tests, smoke checks, UI wiring, and static analysis before completion.",
    )
    parser.add_argument("change_id", metavar="change-id")
    parser.add_argument("--openapi", default="", help="optional OpenAPI file to validate")
    parser.add_argument(
        "--test-dir",
        action="append",
        default=[],
        help="directory containing tests to execute (repeatable)",
    )
    parser.add_argument("--skip-tests", action="store_true", help="explicitly skip tests")
    parser.add_argument("--skip-smoke", action="store_true", help="explicitly skip smoke checks")
    parser.add_argument(
        "--smoke-only",
        action="store_true",
        help="run only configured smoke checks and regenerate design/evidence/smoke-check.json",
    )
    parser.add_argument(
        "--all-stacks",
        action="store_true",
        help="explicitly select every stack in docs/architecture/quality-gates.json for tests/smoke",
    )
    parser.add_argument(
        "--stack",
        action="append",
        default=[],
        metavar="STACK_ID",
        help="explicitly select a stack id from docs/architecture/quality-gates.json (repeatable)",
    )
    parser.add_argument(
        "--require-smoke",
        action="store_true",
        help="fail when a cross-stack (backend + frontend) Change has no smoke.command configured",
    )
    parser.add_argument("--skip-static", action="store_true", help="explicitly skip static analysis")
    parser.add_argument("--static-output", default="", help="custom static-analysis evidence output path")
    parser.add_argument("--static-identity", default="", help="recorded static-analysis identity (default: AGENT)")
    parser.add_argument("--root", type=Path, default=None, help="project root directory")
    args = parser.parse_args(argv)
    return verify(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
