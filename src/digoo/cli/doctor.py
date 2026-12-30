"""One-command environment, project state, IR, plugin parity, and toolchain doctor."""
from __future__ import annotations

import shutil
import sys
from pathlib import Path
from typing import Any

from digoo import __version__
from digoo.analyzers.ast_backend import ast_capabilities
from digoo.domain import Severity
from digoo.plugins import status_plugins
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, paths, state_store


def run_doctor(root: Path, *, home_dir: Path | None = None) -> dict[str, Any]:
    """Inspect CLI health, project state compatibility, IR health, and installed plugin versions."""
    base = Path(root).resolve()
    checks: list[dict[str, Any]] = []

    # 1. Runtime & AST backend
    ast_caps = ast_capabilities()
    grammars = ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in ast_caps["grammars"].items())
    detail_ast = f"analyzer_backend={ast_caps['active_backend']} ({grammars})"
    if ast_caps["install_hint"]:
        detail_ast += f"; {ast_caps['install_hint']}"
    checks.append(
        {
            "id": "runtime",
            "status": "OK",
            "detail": f"digoo {__version__}, Python {sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}, {detail_ast}",
        }
    )

    # 2. Bundled SSOT spec integrity
    spec = load_workflow_spec()
    checks.append(
        {
            "id": "spec",
            "status": "OK",
            "detail": f"workflow.spec.json v{spec.spec_version} ({len(spec.stages)} stages, {len(spec.tracks)} tracks, sha256:{spec.raw_sha256[:12]})",
        }
    )

    # 3. Project state & version compatibility
    if state_store.has_state(base):
        try:
            paths.check_toolkit_version(base)
            proj = state_store.load_project_state(base)
            changes = state_store.load_all_changes(base)
            checks.append(
                {
                    "id": "project-state",
                    "status": "OK",
                    "detail": (
                        f"track={proj.get('track')} "
                        f"baseline={(proj.get('baseline') or {}).get('status')} "
                        f"changes={len(changes)}"
                    ),
                }
            )
        except Exception as exc:
            checks.append({"id": "project-state", "status": "FAIL", "detail": str(exc)})
    else:
        checks.append({"id": "project-state", "status": "INFO", "detail": f"Not initialized at {base}"})

    # 4. Legacy v2/v3 conflict check
    if (base / "workflow-state.json").is_file():
        checks.append(
            {
                "id": "legacy-conflict",
                "status": "WARN",
                "detail": "Legacy workflow-state.json detected; v4 uses .digoo/state/project.json.",
            }
        )

    # 5. IR health (if present)
    if ir_store.domain_ir_path(base).is_file():
        diags = ir_store.validate_domain_ir(base)
        has_err = any(d.severity == Severity.ERROR for d in diags)
        checks.append(
            {
                "id": "ir-domain",
                "status": "FAIL" if has_err else ("WARN" if diags else "OK"),
                "detail": "valid" if not diags else f"{len(diags)} issue(s): {diags[0].message}",
            }
        )

    # 6. Installed plugins parity
    pstatus = status_plugins(home_dir=home_dir)
    installed = {k: v for k, v in pstatus.items() if v.get("installed")}
    drifted = [k for k, v in installed.items() if v.get("version") != __version__]
    if not installed:
        checks.append(
            {
                "id": "plugins",
                "status": "INFO",
                "detail": "No user-scope agent plugins installed (run `digoo plugin install --all`).",
            }
        )
    elif drifted:
        checks.append(
            {
                "id": "plugins",
                "status": "WARN",
                "detail": f"Version drift on {', '.join(drifted)} (expected {__version__}); re-run `digoo plugin install --all`.",
            }
        )
    else:
        checks.append(
            {
                "id": "plugins",
                "status": "OK",
                "detail": f"{len(installed)}/7 agent plugin(s) synced at v{__version__}",
            }
        )

    # 7. External tools snapshot
    tools = {name: bool(shutil.which(name)) for name in ("git", "uv", "node", "npm", "mvn", "go")}
    checks.append(
        {
            "id": "toolchain",
            "status": "OK",
            "detail": ", ".join(f"{k}={'yes' if v else 'no'}" for k, v in tools.items()),
        }
    )

    overall = "FAIL" if any(c["status"] == "FAIL" for c in checks) else "OK"
    return {"status": overall, "root": str(base), "checks": checks}
