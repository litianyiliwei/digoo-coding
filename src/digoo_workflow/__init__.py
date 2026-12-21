"""Digoo Workflow v3.0 pure-Python CLI and workflow governance package."""
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version as _pkg_version
from pathlib import Path

DEFAULT_INSTALL_SOURCE: str = "git+https://github.com/litianyiliwei/digoo-coding.git"


def _resolve_version() -> str:
    """Resolve package version from repo root VERSION file, metadata, or fallback."""
    version_file = Path(__file__).resolve().parents[2] / "VERSION"
    if version_file.is_file():
        text = version_file.read_text(encoding="utf-8").strip()
        if text:
            return text
    try:
        return _pkg_version("digoo-workflow")
    except PackageNotFoundError:
        return "3.0.0"


__version__: str = _resolve_version()

__all__ = ["__version__", "DEFAULT_INSTALL_SOURCE"]
