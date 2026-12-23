"""Tests for Stage 03 cross-cutting guidance hints and advisory baseline checks."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "src" / "digoo_workflow" / "scripts"


def _run_script(name: str, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPTS / name), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _write_minimal_tech_decisions(root: Path) -> None:
    arch = root / "docs" / "architecture"
    arch.mkdir(parents=True, exist_ok=True)
    (arch / "technology-decisions.md").write_text(
        "# Technology Decisions\n\n"
        "## Existing System Secondary-Development Constraints\n\n"
        "N/A — greenfield project.\n\n"
        "## Third-Party Interface Dependency List\n\n"
        "NONE — no external services.\n",
        encoding="utf-8",
    )


def test_agent_context_stage03_core_and_conditional_hints(tmp_path: Path) -> None:
    prod = tmp_path / "docs" / "product"
    prod.mkdir(parents=True)
    (prod / "requirements.md").write_text(
        "# Requirements\n\nMulti-tenant SaaS supporting Excel export and offline PDA sync.\n",
        encoding="utf-8",
    )
    arch = tmp_path / "docs" / "architecture"
    arch.mkdir(parents=True)
    (arch / "baseline-manifest.json").write_text(
        json.dumps({"ui_mode": "design-first", "status": "DRAFT"}),
        encoding="utf-8",
    )

    proc = _run_script("agent-context.py", ["--stage", "03", "--root", str(tmp_path)])
    assert "Cross-cutting decision matrix" in proc.stdout
    assert "shared-contract/payload evolution" in proc.stdout
    assert "frontend skeleton" in proc.stdout
    assert "multi-tenant isolation" in proc.stdout
    assert "file authz" in proc.stdout
    assert "offline sync" in proc.stdout
    assert "realtime transport" not in proc.stdout


def test_agent_context_stage03_no_ui_omits_frontend_skeleton(tmp_path: Path) -> None:
    arch = tmp_path / "docs" / "architecture"
    arch.mkdir(parents=True)
    (arch / "baseline-manifest.json").write_text(
        json.dumps({"ui_mode": "no-ui", "status": "FROZEN"}),
        encoding="utf-8",
    )

    proc = _run_script("agent-context.py", ["--stage", "03", "--root", str(tmp_path)])
    assert "Cross-cutting decision matrix" in proc.stdout
    assert "frontend skeleton" not in proc.stdout
    assert "Stage 02 signals triggered" not in proc.stdout


def test_architecture_baseline_advisories_warn_without_blocking(tmp_path: Path) -> None:
    _write_minimal_tech_decisions(tmp_path)
    conventions = tmp_path / "docs" / "architecture" / "conventions.md"
    conventions.write_text("# Conventions\n\nMinimal doc.\n", encoding="utf-8")

    proc = _run_script(
        "check-architecture-baseline.py",
        ["--root", str(tmp_path), "--strict"],
    )
    assert proc.returncode == 0
    assert "WARN: cross-cutting anchor missing in conventions.md: auth/data-scope" in proc.stdout
    assert "WARN: cross-cutting anchor missing in conventions.md: shared-contract/payload-evolution" in proc.stdout
    assert "WARN: cross-cutting anchor missing in conventions.md: frontend-request/401" in proc.stdout
    assert "Architecture baseline passed:" in proc.stdout


def test_architecture_baseline_advisories_clean_for_complete_no_ui(tmp_path: Path) -> None:
    _write_minimal_tech_decisions(tmp_path)
    arch = tmp_path / "docs" / "architecture"
    (arch / "baseline-manifest.json").write_text(
        json.dumps({"ui_mode": "no-ui"}),
        encoding="utf-8",
    )
    (arch / "conventions.md").write_text(
        "# Conventions\n\n"
        "- Auth/RBAC token & data-scope.\n"
        "- Unified envelope & error model.\n"
        "- Pagination, BigInt ID precision, timezone, currency, enum/dict.\n"
        "- Runtime aspects: filter order, UserContext propagation, TraceId audit & masking.\n"
        "- Soft-delete, optimistic lock, idempotency, multi-tenant.\n"
        "- DB migration (Flyway) & idempotent seed.\n"
        "- Shared contract & payload evolution: discriminator/schemaVersion, Tolerant Reader vs Fail-Fast.\n"
        "- Security (CORS/XSS/CSRF) & secrets management.\n",
        encoding="utf-8",
    )

    proc = _run_script(
        "check-architecture-baseline.py",
        ["--root", str(tmp_path), "--strict"],
    )
    assert proc.returncode == 0
    assert "WARN:" not in proc.stdout
    assert "advisories=0." in proc.stdout
