"""Digoo v4 — Clean-slate AI R&D workflow governance engine."""
from __future__ import annotations

from importlib.metadata import PackageNotFoundError, version as _pkg_version
from pathlib import Path

DEFAULT_INSTALL_SOURCE: str = "git+https://github.com/litianyiliwei/digoo-coding.git"


def _resolve_version() -> str:
    """Resolve version from single source of truth: repo VERSION -> package metadata."""
    version_file = Path(__file__).resolve().parents[2] / "VERSION"
    if version_file.is_file():
        text = version_file.read_text(encoding="utf-8").strip()
        if text:
            return text
    try:
        return _pkg_version("digoo-workflow-v4")
    except PackageNotFoundError:
        return "4.1.0"


__version__: str = _resolve_version()

__all__ = ["__version__", "DEFAULT_INSTALL_SOURCE"]
