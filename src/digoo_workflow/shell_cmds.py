"""Pure-Python replacements for the 7 legacy runtime `.sh` scripts.

Zero `bash` subprocesses are used anywhere in this module; all commands run
natively on Windows (PowerShell 5.1 / CMD), macOS, and Linux using the Python
standard library.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterator

from . import paths

_CHANGE_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_SKIP_SPECS_RE = re.compile(r"^skip_specs:\s*true\s*$", re.MULTILINE)
_CHECKBOX_RE = re.compile(r"^[-*]\s+\[[ xX]\]\s+", re.MULTILINE)
_API_SCOPE_NONE_RE = re.compile(r"x-api-scope:\s*none")
_PLACEHOLDER_RE = re.compile(r"TODO|TBD|PENDING|待确认|待补充")

_UI_MODES = ("design-first", "requirements-direct", "mixed", "no-ui")

_DESIGN_REQUIRED_SECTIONS: tuple[tuple[str, str], ...] = (
    (r"^## 设计决策$", r"^## Design Decisions$"),
    (r"^## 接口设计$", r"^## Interface Design$"),
    (r"^## 前端详细设计$", r"^## Frontend Detailed Design$"),
    (r"^## 后端详细设计$", r"^## Backend Detailed Design$"),
    (r"^## 测试设计$", r"^## Test Design$"),
)

_SCRIPTS_DIR = Path(__file__).resolve().parent / "scripts"


@contextlib.contextmanager
def _project_root_env(proj_root: Path) -> Iterator[None]:
    """Temporarily pin DIGOO_PROJECT_ROOT so nested script modules share proj_root."""
    prev = os.environ.get("DIGOO_PROJECT_ROOT")
    os.environ["DIGOO_PROJECT_ROOT"] = str(proj_root)
    try:
        yield
    finally:
        if prev is None:
            os.environ.pop("DIGOO_PROJECT_ROOT", None)
        else:
            os.environ["DIGOO_PROJECT_ROOT"] = prev


def _run_script(script_filename: str, argv: list[str], *, check_version: bool = False) -> int:
    from . import cli

    return cli.run_script_module(script_filename, argv, check_version=check_version)


def _check_version_or_error(proj_root: Path) -> int:
    try:
        paths.check_toolkit_version(proj_root)
    except paths.VersionMismatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


def _is_toolkit_repo(root: Path) -> bool:
    if (root / "workflow-state.json").is_file() or (
        root / "workflow" / "state" / "project.json"
    ).is_file():
        return False
    if (root / "src" / "digoo_workflow").is_dir():
        return True
    pyproject = root / "pyproject.toml"
    if pyproject.is_file():
        try:
            return "digoo-workflow" in pyproject.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
    return False


def _rel_posix(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def _resolve_ui_mode(proj_root: Path, change_id: str) -> str:
    scripts_str = str(_SCRIPTS_DIR)
    if scripts_str not in sys.path:
        sys.path.insert(0, scripts_str)
    import gate_common as gm  # type: ignore[import-not-found]

    ctx = gm.resolve_ui_context(proj_root, change_id)
    return str(ctx.get("effective_ui_mode") or "design-first")


def _ci_check_change_pr(
    proj_root: Path,
    change_id: str,
    *,
    strict_overlap: bool = False,
) -> int:
    """Validate Change-lane readiness, approvals, dependencies, and slice overlaps for PR CI."""
    from . import state_store

    try:
        state = state_store.load_state(proj_root)
    except Exception as exc:
        print(f"CI_CHANGE_FAILED ({change_id}): cannot load workflow state: {exc}", file=sys.stderr)
        return 1

    changes = state.get("changes")
    if not isinstance(changes, dict) or change_id not in changes:
        print(
            f"CI_CHANGE_FAILED ({change_id}): Change lane not found in workflow state",
            file=sys.stderr,
        )
        return 1

    lane = changes[change_id]
    status = str(lane.get("status") or "").upper()
    if status == "ABANDONED":
        print(
            f"CI_CHANGE_FAILED ({change_id}): Change lane is ABANDONED",
            file=sys.stderr,
        )
        return 1

    errors: list[str] = []

    # 1. Roadmap dependency check against the aggregated state on this branch.
    scripts_str = str(_SCRIPTS_DIR)
    if scripts_str not in sys.path:
        sys.path.insert(0, scripts_str)
    roadmap_path = proj_root / "docs" / "product" / "proposal-roadmap.md"
    if roadmap_path.is_file():
        import roadmap_deps  # type: ignore[import-not-found]

        try:
            parsed_roadmap = roadmap_deps.parse(proj_root)
            dep_info = lane.get("dependencies") or {}
            waived = {
                w.get("dependency")
                for w in (dep_info.get("waivers") or [])
                if isinstance(w, dict) and w.get("dependency")
            }
            for dep_item in roadmap_deps.dependency_states(parsed_roadmap, state, change_id):
                dep_id = dep_item.get("id")
                dep_status = str(dep_item.get("status") or "").upper()
                if dep_status == "ACCEPTED":
                    continue
                if dep_status in ("ACTIVE", "NOT_STARTED", "ABANDONED") and dep_id in waived:
                    continue
                errors.append(f"unmet roadmap dependency {dep_id}: {dep_status}")
        except Exception as exc:
            errors.append(f"roadmap dependency check failed: {exc}")

    completed = set(lane.get("completed_steps") or [])
    current_step = str(lane.get("current_step") or "")

    # 2. Stage 09 independent verification PASS check when Stage 09 is completed or Change ACCEPTED.
    if "09-independent-verification" in completed or status == "ACCEPTED" or current_step == "10-acceptance-audit":
        iv_path = (
            proj_root
            / "openspec"
            / "changes"
            / change_id
            / "design"
            / "evidence"
            / "independent-verification.json"
        )
        if not iv_path.is_file():
            errors.append(
                f"missing Stage 09 evidence: {iv_path.relative_to(proj_root).as_posix()}"
            )
        else:
            try:
                iv_doc = json.loads(iv_path.read_text(encoding="utf-8"))
                verdict = str((iv_doc or {}).get("verdict") or "").strip().upper()
                if verdict != "PASS":
                    errors.append(f"Stage 09 verdict is {verdict!r}, expected 'PASS'")
            except Exception as exc:
                errors.append(f"invalid independent-verification.json: {exc}")

    # 3. Stage 10 approval record check when Stage 10 is completed or Change ACCEPTED.
    if "10-acceptance-audit" in completed or status == "ACCEPTED":
        has_approval = any(
            isinstance(rec, dict)
            and rec.get("step_id") == "10-acceptance-audit"
            and rec.get("change_id") == change_id
            and not rec.get("superseded")
            and str(rec.get("approver") or "").strip()
            and str(rec.get("approved_at") or "").strip()
            for rec in (state.get("approvals_history") or [])
        )
        if not has_approval:
            errors.append(
                "missing recorded Stage 10 (10-acceptance-audit) user approval in approvals_history"
            )

    if errors:
        print(f"CI_CHANGE_FAILED ({change_id}):", file=sys.stderr)
        for err in errors:
            print(f" - {err}", file=sys.stderr)
        return 1

    # 4. Cross-Change slice overlap check (advisory by default, fail-closed with --strict-overlap).
    overlap_args = ["--root", str(proj_root), "--change-id", change_id]
    if strict_overlap:
        overlap_args.append("--strict")
    rc = _run_script("check-slice-overlap.py", overlap_args, check_version=False)
    if rc != 0:
        return rc

    print(f"CI_CHANGE_PASSED={change_id}")
    return 0


def run_ci_check(argv: list[str]) -> int:
    """Pure-Python replacement for `scripts/ci-check.sh`."""
    parser = argparse.ArgumentParser(
        prog="digoo ci-check",
        description="Repository-level CI entry point (pure Python, fail-closed).",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Repository root directory (default: detected project root).",
    )
    parser.add_argument(
        "--change-id",
        default=None,
        help="Validate a specific Change lane (dependencies, Stage 09 PASS, Stage 10 approval, slice overlap).",
    )
    parser.add_argument(
        "--check-slice-overlap",
        action="store_true",
        help="Run cross-Change Implementation Slice overlap check across all active Changes.",
    )
    parser.add_argument(
        "--strict-overlap",
        action="store_true",
        help="Fail CI when any active Implementation Slice overlap is detected.",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    proj_root = paths.project_root(explicit=args.root)
    rc = _check_version_or_error(proj_root)
    if rc != 0:
        return rc

    with _project_root_env(proj_root):
        if _is_toolkit_repo(proj_root):
            rc = _run_script("check-package.py", [], check_version=False)
            if rc != 0:
                return rc
            rc = _run_script(
                "check-layout.py",
                ["--mode", "toolkit", "--root", str(proj_root)],
                check_version=False,
            )
            if rc != 0:
                return rc
            print("CI_CHECKS_PASSED")
            return 0

        rc = _run_script(
            "check-layout.py",
            ["--mode", "project", "--root", str(proj_root)],
            check_version=False,
        )
        if rc != 0:
            return rc

        manifest = proj_root / "docs" / "architecture" / "baseline-manifest.json"
        if manifest.is_file():
            for fn_or_script, cmd_args in (
                (run_check_required_files, ["--strict", "--root", str(proj_root)]),
                ("baseline-governance.py", ["audit", "--require-frozen"]),
                ("check-requirements.py", ["--strict"]),
                ("check-reference-research.py", ["--strict"]),
                ("check-architecture-baseline.py", ["--strict"]),
            ):
                if callable(fn_or_script):
                    rc = fn_or_script(cmd_args)
                else:
                    rc = _run_script(fn_or_script, cmd_args, check_version=False)
                if rc != 0:
                    return rc
        else:
            print("SKIP_PROJECT_BASELINE_CHECKS=not-initialized")

        quality_gates = proj_root / "docs" / "architecture" / "quality-gates.json"
        if quality_gates.is_file():
            rc = _run_script(
                "check-quality-gates.py",
                ["--root", str(proj_root), "--strict", "--require-materialized"],
                check_version=False,
            )
            if rc != 0:
                return rc
        else:
            print("SKIP_STATIC_GATES=not-adopted")

        if args.change_id:
            rc = _ci_check_change_pr(
                proj_root,
                args.change_id,
                strict_overlap=args.strict_overlap,
            )
            if rc != 0:
                return rc
        elif args.check_slice_overlap or args.strict_overlap:
            overlap_args = ["--root", str(proj_root)]
            if args.strict_overlap:
                overlap_args.append("--strict")
            rc = _run_script("check-slice-overlap.py", overlap_args, check_version=False)
            if rc != 0:
                return rc

    print("CI_CHECKS_PASSED")
    return 0


def run_new_change_assets(argv: list[str]) -> int:
    """Pure-Python replacement for `scripts/new-change-assets.sh`."""
    parser = argparse.ArgumentParser(
        prog="digoo new-change-assets",
        description="Scaffold supplemental Change design/evidence assets from bundled templates.",
    )
    parser.add_argument("change_id", help="Change ID in lowercase kebab-case.")
    parser.add_argument(
        "--ui-mode",
        dest="ui_mode",
        default="",
        help="Override effective UI mode (design-first|requirements-direct|mixed|no-ui).",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Project root directory (default: detected project root).",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    change_id: str = args.change_id
    if not _CHANGE_ID_RE.match(change_id):
        print("Invalid change-id: use lowercase kebab-case.", file=sys.stderr)
        return 2

    proj_root = paths.project_root(explicit=args.root)
    rc = _check_version_or_error(proj_root)
    if rc != 0:
        return rc

    change_dir = proj_root / "openspec" / "changes" / change_id
    ui_mode = args.ui_mode.strip()
    if not ui_mode:
        ui_mode = _resolve_ui_mode(proj_root, change_id)
    if ui_mode not in _UI_MODES:
        print(
            f"Invalid --ui-mode: {ui_mode} (expected {'|'.join(_UI_MODES)})",
            file=sys.stderr,
        )
        return 2

    (change_dir / "api").mkdir(parents=True, exist_ok=True)
    (change_dir / "design" / "evidence").mkdir(parents=True, exist_ok=True)

    assets: list[tuple[str, str]] = [
        ("design/baseline-impact.md", "design/baseline-impact.md"),
        ("design/user-stories.md", "design/user-stories.md"),
        ("api/openapi.yaml", "api/openapi.yaml"),
        ("design/test-cases.csv", "design/test-cases.csv"),
        ("evidence/code-review.md", "design/evidence/code-review.md"),
        (
            "design/independent-verification-report.md",
            "design/evidence/independent-verification-report.md",
        ),
        (
            "design/independent-verification.schema.json",
            "design/evidence/independent-verification.schema.json",
        ),
        ("evidence/acceptance.md", "design/evidence/acceptance.md"),
    ]
    if ui_mode in ("design-first", "mixed"):
        assets.extend(
            [
                ("design/figma-audit-lite.md", "design/figma-audit.md"),
                ("evidence/ui-review.md", "design/evidence/ui-review.md"),
                ("design/ui-actions.csv", "design/ui-actions.csv"),
            ]
        )
    elif ui_mode == "requirements-direct":
        assets.append(("design/ui-actions.csv", "design/ui-actions.csv"))

    created = 0
    skipped = 0
    for src_rel, dst_rel in assets:
        try:
            src_path = paths.toolkit_asset(f"templates/change-assets/{src_rel}")
        except (ValueError, FileNotFoundError):
            print(f"SKIP missing template: {src_rel}")
            continue
        if not src_path.is_file():
            print(f"SKIP missing template: {src_rel}")
            continue
        dst_path = change_dir / dst_rel
        if dst_path.exists():
            print(f"SKIP existing: {dst_path}")
            skipped += 1
        else:
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src_path, dst_path)
            print(f"CREATED: {dst_path}")
            created += 1

    figma_audit = change_dir / "design" / "figma-audit.md"
    if ui_mode == "requirements-direct" and not figma_audit.exists():
        figma_audit.write_text(
            f"# UI Design Audit\n\n"
            f"- Change ID: {change_id}\n"
            f"- Status: DIRECT_FROM_REQUIREMENTS\n\n"
            f"## Design Source and Selection\n\n"
            f"- Design source status: DIRECT_FROM_REQUIREMENTS\n"
            f"- Reason for skipping UI design: UI built directly from requirements without Stage 06 visual design.\n",
            encoding="utf-8",
        )
        print(f"CREATED: {figma_audit}")
        created += 1
    elif ui_mode == "no-ui" and not figma_audit.exists():
        figma_audit.write_text(
            f"# UI Design Audit\n\n"
            f"- Change ID: {change_id}\n"
            f"- Status: N/A\n\n"
            f"## Design Source and Selection\n\n"
            f"- Design source status: N/A\n"
            f"- Reason for no UI: Approved Change scope contains no user-facing UI.\n",
            encoding="utf-8",
        )
        print(f"CREATED: {figma_audit}")
        created += 1

    print(f"Created {created} asset(s) (ui_mode={ui_mode}); preserved {skipped} existing asset(s).")

    baseline_impact = change_dir / "design" / "baseline-impact.md"
    if not baseline_impact.is_file():
        print("ERROR: mandatory design/baseline-impact.md template was not created.", file=sys.stderr)
        return 1
    print(f"Mandatory baseline impact record: {baseline_impact}")

    binding_file = change_dir / "design" / "baseline-binding.json"
    manifest_file = proj_root / "docs" / "architecture" / "baseline-manifest.json"
    if binding_file.is_file():
        print(f"PRESERVED existing baseline binding: {binding_file}")
    elif manifest_file.is_file():
        with _project_root_env(proj_root):
            rc = _run_script(
                "baseline-governance.py",
                ["init-binding", "--change-id", change_id],
                check_version=False,
            )
        if rc != 0:
            return rc
    else:
        print("SKIP baseline binding: docs/architecture/baseline-manifest.json not initialized")

    print(
        "This helper creates supplemental files only; it does not generate "
        "OpenSpec proposal/spec/design/tasks artifacts."
    )
    return 0


def run_verify_before_completion(argv: list[str]) -> int:
    """Pure-Python replacement for `scripts/verify-before-completion.sh`."""
    return _run_script("verify-before-completion.py", argv, check_version=True)


def run_check_required_files(argv: list[str]) -> int:
    """Pure-Python replacement for `scripts/check-required-files.sh`."""
    return _run_script("check-required-files.py", argv, check_version=True)


def run_check_change(argv: list[str]) -> int:
    """Pure-Python replacement for `scripts/check-change.sh`."""
    parser = argparse.ArgumentParser(
        prog="digoo check change",
        description="Validate Change directory structure and optional OpenSpec semantics.",
    )
    parser.add_argument("target", help="<change-id> or openspec/changes/<change-id>")
    parser.add_argument(
        "--no-openspec",
        action="store_true",
        help="Skip OpenSpec CLI semantic validation (structural-only check).",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Project root directory (default: detected project root).",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    proj_root = paths.project_root(explicit=args.root)
    rc = _check_version_or_error(proj_root)
    if rc != 0:
        return rc

    normalized = args.target.replace("\\", "/").rstrip("/")
    if normalized.startswith("openspec/changes/"):
        change_dir = proj_root / normalized
        change_id = normalized.rsplit("/", 1)[-1]
    else:
        change_id = normalized
        change_dir = proj_root / "openspec" / "changes" / change_id

    if not _CHANGE_ID_RE.match(change_id):
        print(f"Invalid change-id: {change_id} (use lowercase kebab-case).", file=sys.stderr)
        return 2
    if not change_dir.is_dir():
        print(f"Change directory not found: {change_dir}", file=sys.stderr)
        return 1

    missing = False
    for filename in ("proposal.md", "tasks.md"):
        fpath = change_dir / filename
        if not fpath.is_file() or fpath.stat().st_size == 0:
            print(f"ERROR MISSING: {fpath}")
            missing = True

    meta_path = change_dir / ".openspec.yaml"
    skip_specs = False
    if meta_path.is_file():
        if _SKIP_SPECS_RE.search(meta_path.read_text(encoding="utf-8", errors="replace")):
            skip_specs = True
    if not skip_specs:
        specs_dir = change_dir / "specs"
        has_spec = specs_dir.is_dir() and any(specs_dir.rglob("spec.md"))
        if not has_spec:
            print(
                "ERROR MISSING: specs/<capability>/spec.md "
                "(unless .openspec.yaml sets skip_specs: true)"
            )
            missing = True

    tasks_path = change_dir / "tasks.md"
    if tasks_path.is_file() and tasks_path.stat().st_size > 0:
        tasks_text = tasks_path.read_text(encoding="utf-8", errors="replace")
        if not _CHECKBOX_RE.search(tasks_text):
            print(
                "ERROR: tasks.md has no Markdown checkbox tasks (- [ ] / - [x]); "
                "OpenSpec won't track progress correctly."
            )
            missing = True

    if missing:
        print("Change structure check failed.", file=sys.stderr)
        return 1

    if not args.no_openspec:
        openspec_bin = shutil.which("openspec")
        if not openspec_bin:
            print(
                "OpenSpec CLI not found. Install/configure it or explicitly pass "
                "--no-openspec for structural-only validation.",
                file=sys.stderr,
            )
            return 2
        proc = subprocess.run(
            [openspec_bin, "validate", change_id, "--strict"],
            cwd=str(proj_root),
            check=False,
        )
        if proc.returncode != 0:
            return proc.returncode
    else:
        print("WARNING: OpenSpec semantic validation explicitly skipped (--no-openspec).")

    print(f"Change structural checks passed: {change_id}")
    return 0


def run_check_design_assets(argv: list[str]) -> int:
    """Pure-Python replacement for `scripts/check-design-assets.sh`."""
    parser = argparse.ArgumentParser(
        prog="digoo check design-assets",
        description="Validate unified Change design assets, sections, OpenAPI, and UI contracts.",
    )
    parser.add_argument("change_id", help="Change ID in lowercase kebab-case.")
    parser.add_argument("--strict", action="store_true", help="Fail on placeholders and warnings.")
    parser.add_argument(
        "--lint-api",
        action="store_true",
        help="Also run external OpenAPI linter via `digoo check openapi`.",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Project root directory (default: detected project root).",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    change_id: str = args.change_id
    if not _CHANGE_ID_RE.match(change_id):
        print("Invalid change-id.", file=sys.stderr)
        return 2

    proj_root = paths.project_root(explicit=args.root)
    rc = _check_version_or_error(proj_root)
    if rc != 0:
        return rc

    change_dir = proj_root / "openspec" / "changes" / change_id
    if not change_dir.is_dir():
        print(f"Change not found: {change_dir}", file=sys.stderr)
        return 1

    design_md = change_dir / "design.md"
    trace_csv = change_dir / "traceability.csv"
    test_cases = change_dir / "design" / "test-cases.csv"
    openapi = change_dir / "api" / "openapi.yaml"
    api_map = change_dir / "design" / "api-io-mapping.csv"
    io_catalog = change_dir / "design" / "io-catalog.csv"
    interface_catalog = change_dir / "design" / "interface-catalog.csv"
    figma_audit = change_dir / "design" / "figma-audit.md"

    missing = False
    for req_file in (design_md, test_cases):
        if not req_file.is_file() or req_file.stat().st_size == 0:
            print(f"ERROR MISSING: {_rel_posix(req_file, proj_root)}")
            missing = True
    if missing:
        print("Core design assets missing.", file=sys.stderr)
        return 1

    design_text = design_md.read_text(encoding="utf-8", errors="replace")
    for zh_pat, en_pat in _DESIGN_REQUIRED_SECTIONS:
        if not re.search(f"{zh_pat}|{en_pat}", design_text, re.MULTILINE):
            print(f"ERROR MISSING SECTION: design.md -> {zh_pat} / {en_pat}")
            missing = True
    if missing:
        print("design.md is missing unified design sections.", file=sys.stderr)
        return 1

    api_scope_none = False
    if openapi.is_file():
        openapi_text = openapi.read_text(encoding="utf-8", errors="replace")
        if _API_SCOPE_NONE_RE.search(openapi_text):
            api_scope_none = True
    if not openapi.is_file() or not api_scope_none:
        if not openapi.is_file() or openapi.stat().st_size == 0:
            print(f"ERROR MISSING: {_rel_posix(openapi, proj_root)}")
            missing = True
    if missing:
        print("API design assets missing (or use x-api-scope: none).", file=sys.stderr)
        return 1

    placeholders = False
    for candidate in (design_md, trace_csv, test_cases, api_map, io_catalog):
        if not candidate.is_file():
            continue
        text = candidate.read_text(encoding="utf-8", errors="replace")
        if _PLACEHOLDER_RE.search(text):
            print(f"WARN PLACEHOLDER: {_rel_posix(candidate, proj_root)}")
            placeholders = True
    if args.strict and placeholders:
        print("Strict mode failed: design placeholders remain.", file=sys.stderr)
        return 1

    strict_flag = ["--strict"] if args.strict else []
    with _project_root_env(proj_root):
        if trace_csv.is_file():
            rc = _run_script(
                "check-traceability.py",
                ["--file", str(trace_csv), *strict_flag],
                check_version=False,
            )
            if rc != 0:
                return rc

        for script_name in ("check-test-cases.py", "check-design-sections.py"):
            rc = _run_script(script_name, ["--change", change_id, *strict_flag], check_version=False)
            if rc != 0:
                return rc

        if interface_catalog.is_file():
            rc = _run_script(
                "check-interface-catalog.py",
                ["--change", change_id, *strict_flag],
                check_version=False,
            )
            if rc != 0:
                return rc
        elif "interface-catalog.csv" in design_text:
            print(
                f"ERROR MISSING: {_rel_posix(interface_catalog, proj_root)} "
                "(design.md references it)",
                file=sys.stderr,
            )
            return 1

        if trace_csv.is_file():
            rc = _run_script(
                "check-api-traceability.py",
                ["--change", change_id, *strict_flag],
                check_version=False,
            )
            if rc != 0:
                return rc

        if figma_audit.is_file():
            figma_args = ["--change", change_id]
            if args.strict:
                figma_args.extend(["--strict", "--require-framework"])
            rc = _run_script("check-figma-audit.py", figma_args, check_version=False)
            if rc != 0:
                return rc
        else:
            print(
                "UI design contract: design/figma-audit.md absent; "
                "stage 06 was skipped (no-ui or requirements-direct)."
            )

        rc = _run_script(
            "check-ui-actions.py",
            ["--change", change_id, *strict_flag],
            check_version=False,
        )
        if rc != 0:
            return rc

        if openapi.is_file() and not api_scope_none:
            rc = _run_script("check-openapi-schema.py", [str(openapi)], check_version=False)
            if rc != 0:
                return rc
            rc = _run_script(
                "check-field-consistency.py",
                ["--change", change_id, "--root", str(proj_root), "--design-only"],
                check_version=False,
            )
            if rc != 0:
                return rc
            if api_map.is_file() and io_catalog.is_file():
                rc = _run_script(
                    "check-api-io-mapping.py",
                    [str(openapi), str(api_map), str(io_catalog), *strict_flag],
                    check_version=False,
                )
                if rc != 0:
                    return rc
            if args.lint_api:
                rc = run_validate_openapi([str(openapi), "--root", str(proj_root)])
                if rc != 0:
                    return rc
        else:
            print("API scope: none (x-api-scope: none); API→IO checks skipped.")

    print(
        "Unified design (design.md sections), test-case matrix, traceability, "
        "interface catalog, API→IO mapping and UI action mapping passed."
    )
    return 0


def run_validate_openapi(argv: list[str]) -> int:
    """Pure-Python replacement for `scripts/validate-openapi.sh`."""
    parser = argparse.ArgumentParser(
        prog="digoo check openapi",
        description="Validate an OpenAPI specification via built-in schema check and Redocly.",
    )
    parser.add_argument("spec", help="Path to openapi.yaml, openapi.yml, or openapi.json.")
    parser.add_argument(
        "--root",
        default=None,
        help="Project root directory (default: detected project root).",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    proj_root = paths.project_root(explicit=args.root)
    rc = _check_version_or_error(proj_root)
    if rc != 0:
        return rc

    spec_input = Path(args.spec)
    if spec_input.is_absolute():
        spec = spec_input
    elif (Path.cwd() / spec_input).is_file():
        spec = (Path.cwd() / spec_input).resolve()
    else:
        spec = (proj_root / spec_input).resolve()

    if not spec.is_file() or spec.stat().st_size == 0:
        print(f"OpenAPI file not found or empty: {args.spec}", file=sys.stderr)
        return 1

    with _project_root_env(proj_root):
        rc = _run_script("check-openapi-schema.py", [str(spec)], check_version=False)
    if rc != 0:
        return rc

    redocly = shutil.which("redocly")
    if redocly:
        return subprocess.run([redocly, "lint", str(spec)], check=False).returncode

    npx = shutil.which("npx")
    if npx:
        print(
            "Using npx to resolve @redocly/cli (may require network access); "
            "pin a version in CI for reproducibility.",
            file=sys.stderr,
        )
        return subprocess.run([npx, "--yes", "@redocly/cli", "lint", str(spec)], check=False).returncode

    docker = shutil.which("docker")
    if docker:
        return subprocess.run(
            [
                docker,
                "run",
                "--rm",
                "-v",
                f"{spec.parent}:/work:ro",
                "-w",
                "/work",
                "redocly/cli",
                "lint",
                spec.name,
            ],
            check=False,
        ).returncode

    print("No Redocly CLI, npx, or Docker available; validation was NOT run.", file=sys.stderr)
    return 2
