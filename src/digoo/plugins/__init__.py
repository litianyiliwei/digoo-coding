"""On-demand 7-Agent thin plugin generator and installer."""
from .builder import TARGETS, build_target, install_plugins, status_plugins, uninstall_plugins

__all__ = ["TARGETS", "build_target", "install_plugins", "status_plugins", "uninstall_plugins"]
