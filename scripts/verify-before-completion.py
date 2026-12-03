#!/usr/bin/env python3
"""Cross-platform pre-completion verification gate (Windows / macOS / Linux).

Usage:
  python scripts/verify-before-completion.py <change-id>
    [--openapi <file>] [--test-dir <dir>]...
    [--skip-tests] [--skip-static]
    [--static-output <path>] [--static-identity <name>]
    [--root <path>]
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SCAN_SUFFIXES = {
    ".md", ".java", ".kt", ".ts", ".tsx", ".js", ".jsx",
    ".py", ".go", ".yaml", ".yml", ".json", ".sql", ".sh",
}
MARKER_RE = re.compile(r"TODO|FIXME|XXX")


def _find_tool(name: str) -> str | None:
    return shutil.which(name)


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

    # 5. Tests
    if not args.skip_tests:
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
        print(
            "WARNING: tests explicitly skipped by --skip-tests. Do not treat this run as full verification."
        )

    # 6. Static analysis gates (when configured)
    if args.skip_static:
        print("WARNING: static analysis explicitly skipped")
    elif (base / "docs" / "architecture" / "quality-gates.json").is_file():
        static_evidence = (
            args.static_output
            or f"openspec/changes/{change_id}/design/evidence/static-analysis.json"
        )
        static_identity = args.static_identity or os.environ.get("STATIC_IDENTITY") or "AGENT"
        rc = _run(
            [
                sys.executable,
                str(base / "scripts" / "run-quality-gates.py"),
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
                str(base / "scripts" / "check-static-analysis.py"),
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
    if args.skip_tests and args.skip_static:
        print(
            "Partial verification completed; NOT a full completion gate because tests and static analysis were skipped."
        )
    elif args.skip_tests:
        print(
            "Partial verification completed; NOT a full completion gate because tests were skipped."
        )
    elif args.skip_static:
        print(
            "Partial verification completed; NOT a full completion gate because static analysis was skipped."
        )
    else:
        print(
            "Configured verification commands completed. Human/code review and product acceptance still required."
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="verify-before-completion.py",
        description="Run OpenSpec validation, git diff checks, tests, and static analysis before completion.",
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
    parser.add_argument("--skip-static", action="store_true", help="explicitly skip static analysis")
    parser.add_argument("--static-output", default="", help="custom static-analysis evidence output path")
    parser.add_argument("--static-identity", default="", help="recorded static-analysis identity (default: AGENT)")
    parser.add_argument("--root", type=Path, default=None, help="project root directory")
    args = parser.parse_args(argv)
    return verify(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
