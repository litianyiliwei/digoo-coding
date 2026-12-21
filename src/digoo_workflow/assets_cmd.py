"""Subcommands for listing and reading bundled workflow templates and process docs."""
from __future__ import annotations

import sys
from pathlib import Path, PurePosixPath, PureWindowsPath

from . import paths

_TEMPLATE_USAGE = "Usage: digoo template <list|show> [relpath]"
_DOC_USAGE = "Usage: digoo doc <list|show> [name]"


def _err(message: str) -> int:
    print(f"ERROR: {message}", file=sys.stderr)
    return 1


def _is_unsafe_relpath(relpath: str) -> bool:
    if not relpath or not relpath.strip() or "\x00" in relpath:
        return True
    if relpath.startswith(("/", "\\")):
        return True
    posix_p = PurePosixPath(relpath)
    win_p = PureWindowsPath(relpath)
    if posix_p.is_absolute() or win_p.is_absolute() or bool(win_p.drive):
        return True
    return any(part == ".." for part in relpath.replace("\\", "/").split("/"))


def _print_file_utf8(path: Path) -> int:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return _err(f"Unable to read {path.name}: {exc}")
    if text and not text.endswith("\n"):
        text += "\n"
    sys.stdout.write(text)
    return 0


def run_template(argv: list[str]) -> int:
    """Handle `digoo template <list|show> [relpath]`."""
    if not argv:
        print(_TEMPLATE_USAGE, file=sys.stderr)
        return 2

    subcmd = argv[0]
    if subcmd in ("-h", "--help"):
        print(_TEMPLATE_USAGE)
        return 0

    if subcmd == "list":
        if len(argv) > 1:
            print(_TEMPLATE_USAGE, file=sys.stderr)
            return 2
        try:
            tmpl_root = paths.toolkit_asset("templates")
        except (ValueError, FileNotFoundError) as exc:
            return _err(str(exc))
        if not tmpl_root.is_dir():
            return _err("Bundled templates directory is missing.")
        rel_files = sorted(
            p.relative_to(tmpl_root).as_posix()
            for p in tmpl_root.rglob("*")
            if p.is_file()
        )
        for rel in rel_files:
            print(rel)
        return 0

    if subcmd == "show":
        if len(argv) != 2:
            print(_TEMPLATE_USAGE, file=sys.stderr)
            return 2
        relpath = argv[1]
        if _is_unsafe_relpath(relpath):
            return _err(f"Invalid template path: {relpath!r}")
        normalized = relpath.replace("\\", "/")
        try:
            target = paths.toolkit_asset(f"templates/{normalized}")
        except (ValueError, FileNotFoundError) as exc:
            return _err(str(exc))
        if not target.is_file():
            return _err(f"Template path is not a file: {relpath!r}")
        return _print_file_utf8(target)

    print(f"ERROR: Unknown template subcommand: {subcmd!r}\n{_TEMPLATE_USAGE}", file=sys.stderr)
    return 2


def _resolve_doc_filename(proc_dir: Path, name: str) -> str | None:
    entries = sorted((p for p in proc_dir.iterdir() if p.is_file()), key=lambda p: p.name)
    by_name = {p.name: p.name for p in entries}
    if name in by_name:
        return by_name[name]
    if f"{name}.md" in by_name:
        return by_name[f"{name}.md"]

    lowered = name.lower()
    for p in entries:
        if p.name.lower() == lowered:
            return p.name
    for p in entries:
        if p.name.lower() == f"{lowered}.md":
            return p.name
    for p in entries:
        if p.stem.lower() == lowered:
            return p.name
    return None


def run_doc(argv: list[str]) -> int:
    """Handle `digoo doc <list|show> [name]`."""
    if not argv:
        print(_DOC_USAGE, file=sys.stderr)
        return 2

    subcmd = argv[0]
    if subcmd in ("-h", "--help"):
        print(_DOC_USAGE)
        return 0

    if subcmd == "list":
        if len(argv) > 1:
            print(_DOC_USAGE, file=sys.stderr)
            return 2
        try:
            proc_dir = paths.toolkit_asset("process")
        except (ValueError, FileNotFoundError) as exc:
            return _err(str(exc))
        if not proc_dir.is_dir():
            return _err("Bundled process docs directory is missing.")
        entries = sorted((p for p in proc_dir.iterdir() if p.is_file()), key=lambda p: p.name)
        for entry in entries:
            print(f"{entry.stem} ({entry.name})")
        return 0

    if subcmd == "show":
        if len(argv) != 2:
            print(_DOC_USAGE, file=sys.stderr)
            return 2
        name = argv[1]
        if (
            not name
            or not name.strip()
            or "\x00" in name
            or "/" in name
            or "\\" in name
            or ".." in name
            or name in (".", "..")
        ):
            return _err(f"Invalid document name: {name!r}")
        try:
            proc_dir = paths.toolkit_asset("process")
        except (ValueError, FileNotFoundError) as exc:
            return _err(str(exc))
        if not proc_dir.is_dir():
            return _err("Bundled process docs directory is missing.")
        filename = _resolve_doc_filename(proc_dir, name)
        if filename is None:
            return _err(f"Process document not found: {name!r}")
        try:
            target = paths.toolkit_asset(f"process/{filename}")
        except (ValueError, FileNotFoundError) as exc:
            return _err(str(exc))
        if not target.is_file():
            return _err(f"Process document is not a file: {filename!r}")
        return _print_file_utf8(target)

    print(f"ERROR: Unknown doc subcommand: {subcmd!r}\n{_DOC_USAGE}", file=sys.stderr)
    return 2
