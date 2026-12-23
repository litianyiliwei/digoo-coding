"""Unified `digoo` CLI entry point."""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

from . import __version__, assets_cmd, guard, init_cmd, migrate, paths, plugin_builder, shell_cmds, worktree_cmd

_SCRIPTS_DIR = Path(__file__).resolve().parent / "scripts"

_DIRECT_SCRIPT_MAP: dict[str, tuple[str, bool]] = {
    "next-step": ("next-step.py", True),
    "workflow": ("workflow.py", True),
    "agent-context": ("agent-context.py", True),
    "baseline": ("baseline-governance.py", True),
    "code-context": ("code-context.py", True),
    "stage08-init": ("stage08-init.py", True),
    "update-capabilities": ("update-capabilities.py", True),
    "run-quality-gates": ("run-quality-gates.py", True),
    "stage-io-report": ("stage-io-report.py", False),
}

_CHECK_SHELL_MAP = {
    "required-files": shell_cmds.run_check_required_files,
    "change": shell_cmds.run_check_change,
    "design-assets": shell_cmds.run_check_design_assets,
    "openapi": shell_cmds.run_validate_openapi,
}

_GEN_SCRIPT_MAP: dict[str, tuple[str, bool]] = {
    "baseline-index": ("gen-baseline-index.py", True),
    "stage-evidence": ("gen-stage-evidence.py", True),
    "traceability": ("gen-traceability.py", True),
    "verification-bundle": ("gen-verification-bundle.py", True),
    "acceptance": ("gen-acceptance.py", True),
    "handoff": ("render-handoff.py", True),
    "snapshot": ("implementation-snapshot.py", True),
}

_NO_VERSION_CHECK_CHECKERS: frozenset[str] = frozenset(
    {
        "package",
        "layout",
        "step-contracts",
        "output-template-matrix",
        "output-consumption",
    }
)

_USAGE = """Usage: digoo <command> [args]

Commands:
  version                              Show digoo-workflow version and bundled assets path
  template <list|show> [relpath]       List or inspect bundled workflow templates
  doc <list|show> [name]               List or inspect bundled process documents
  init [--project <dir>] [--lang en|zh]
                                       Initialize a clean v3 project workspace
  guard [--adapter <claude-code|antigravity|cursor>] [--root <dir>]
                                       Run stage-boundary write guard on hook JSON stdin
                                       (live PreToolUse enforcement: claude-code; others no-op)
  plugin <build|install|status|uninstall> [args]
                                       Build or manage user-scope 7-agent plugins
  migrate-from-vendor [--dry-run] [--force-drop-forks] [--root <dir>]
                                       Migrate a legacy v2.x vendored repo to v3
  next-step [--verbose]                Show the next workflow stage from the DAG
  workflow <subcmd> [args]             Run workflow state machine and guards
  agent-context --stage <NN> [args]    Print minimal stage context bundle
  baseline <subcmd> [args]             Run baseline governance checks/actions
  code-context [args]                  Extract bounded code context for a Change
  stage08-init <change-id> [args]      Initialize Stage 08 implementation work card
  update-capabilities [args]           Update project capabilities registry
  run-quality-gates [args]             Run configured static/quality gates
  verify-before-completion [args]      Run pre-completion verification suite
  ci-check [--root <dir>] [--change-id <id>] [--strict-overlap]
                                       Run repository-level and optional Change PR CI checks
  worktree <add|list|remove> [args]    Manage isolated git worktrees for parallel Changes
  new-change-assets <change-id> [args] Scaffold supplemental Change design assets
  stage-io-report [--check|--out ...]  Generate or verify stage I/O overview
  gen <target> [args]                  Run generators (baseline-index, stage-evidence,
                                       traceability, verification-bundle, acceptance,
                                       handoff, snapshot)
  check <checker> [args]               Run workflow/package checkers (stage, requirements,
                                       required-files, change, design-assets, openapi,
                                       package, layout, ...)
"""


def _extract_explicit_root(argv: list[str]) -> str | None:
    """Extract explicit --root / --project-root value from argv if provided."""
    for idx, token in enumerate(argv):
        if token in ("--root", "--project-root") and idx + 1 < len(argv):
            return argv[idx + 1]
        if token.startswith("--root="):
            return token.split("=", 1)[1]
        if token.startswith("--project-root="):
            return token.split("=", 1)[1]
    return None


def _available_checkers() -> dict[str, str]:
    """Return mapping of checker short name -> check-<name>.py filename."""
    result: dict[str, str] = {}
    if not _SCRIPTS_DIR.is_dir():
        return result
    for path in sorted(_SCRIPTS_DIR.glob("check-*.py")):
        short = path.name[len("check-") : -len(".py")]
        result[short] = path.name
    return result


def run_script_module(
    script_filename: str,
    argv: list[str],
    *,
    check_version: bool = True,
) -> int:
    """Execute a bundled runtime script under `digoo_workflow/scripts/`."""
    is_help = any(tok in ("-h", "--help") for tok in argv)
    if check_version and not is_help:
        proj_root = paths.project_root(explicit=_extract_explicit_root(argv))
        try:
            paths.check_toolkit_version(proj_root)
        except paths.VersionMismatchError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1

    script_path = _SCRIPTS_DIR / script_filename
    if not script_path.is_file():
        print(f"ERROR: Bundled script not found: {script_filename}", file=sys.stderr)
        return 2

    scripts_str = str(_SCRIPTS_DIR)
    if scripts_str not in sys.path:
        sys.path.insert(0, scripts_str)

    old_argv = sys.argv
    sys.argv = [str(script_path), *argv]
    try:
        runpy.run_path(str(script_path), run_name="__main__")
        return 0
    except SystemExit as exc:
        if exc.code is None:
            return 0
        if isinstance(exc.code, int):
            return exc.code
        print(str(exc.code), file=sys.stderr)
        return 1
    finally:
        sys.argv = old_argv


def _run_version(argv: list[str]) -> int:
    if argv:
        if argv[0] in ("-h", "--help"):
            print("Usage: digoo version")
            return 0
        print(f"ERROR: Unexpected arguments for version: {' '.join(argv)}", file=sys.stderr)
        return 2
    print(f"digoo-workflow {__version__}")
    print(f"assets: {paths.toolkit_root()}")
    return 0


def _run_gen(argv: list[str]) -> int:
    targets = ", ".join(sorted(_GEN_SCRIPT_MAP))
    if not argv or argv[0] in ("-h", "--help"):
        print(f"Usage: digoo gen <target> [args]\nTargets: {targets}")
        return 0 if argv else 2
    target, rest = argv[0], argv[1:]
    entry = _GEN_SCRIPT_MAP.get(target)
    if entry is None:
        print(f"ERROR: Unknown gen target: {target!r}\nAvailable: {targets}", file=sys.stderr)
        return 2
    script_name, check_ver = entry
    return run_script_module(script_name, rest, check_version=check_ver)


def _run_check(argv: list[str]) -> int:
    checkers = _available_checkers()
    all_names = sorted(set(checkers) | set(_CHECK_SHELL_MAP))
    names = ", ".join(all_names)
    if not argv or argv[0] in ("-h", "--help"):
        print(f"Usage: digoo check <checker> [args]\nCheckers: {names}")
        return 0 if argv else 2
    checker, rest = argv[0], argv[1:]
    shell_fn = _CHECK_SHELL_MAP.get(checker)
    if shell_fn is not None:
        return shell_fn(rest)
    script_name = checkers.get(checker)
    if script_name is None:
        print(f"ERROR: Unknown checker: {checker!r}\nAvailable: {names}", file=sys.stderr)
        return 2
    check_ver = checker not in _NO_VERSION_CHECK_CHECKERS
    return run_script_module(script_name, rest, check_version=check_ver)


def main(argv: list[str] | None = None) -> int:
    """Dispatch unified `digoo` CLI subcommands."""
    args = sys.argv[1:] if argv is None else list(argv)
    if not args or args[0] in ("-h", "--help", "help"):
        print(_USAGE.rstrip())
        return 0

    cmd, rest = args[0], args[1:]
    if cmd in ("version", "--version", "-V"):
        return _run_version(rest)
    if cmd == "template":
        return assets_cmd.run_template(rest)
    if cmd == "doc":
        return assets_cmd.run_doc(rest)
    if cmd == "init":
        return init_cmd.run_init(rest)
    if cmd == "guard":
        return guard.run_guard(rest)
    if cmd == "plugin":
        return plugin_builder.run_plugin(rest)
    if cmd == "migrate-from-vendor":
        return migrate.run_migrate(rest)
    if cmd == "ci-check":
        return shell_cmds.run_ci_check(rest)
    if cmd == "worktree":
        return worktree_cmd.run_worktree(rest)
    if cmd == "new-change-assets":
        return shell_cmds.run_new_change_assets(rest)
    if cmd == "verify-before-completion":
        return shell_cmds.run_verify_before_completion(rest)
    if cmd == "gen":
        return _run_gen(rest)
    if cmd == "check":
        return _run_check(rest)
    if cmd in _DIRECT_SCRIPT_MAP:
        script_name, check_ver = _DIRECT_SCRIPT_MAP[cmd]
        return run_script_module(script_name, rest, check_version=check_ver)

    print(f"ERROR: Unknown command: {cmd!r}\n\n{_USAGE.rstrip()}", file=sys.stderr)
    return 2
