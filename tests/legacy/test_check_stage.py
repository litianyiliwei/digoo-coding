#!/usr/bin/env python3
"""Regression tests for scripts/check-stage.py unified stage gate runner."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import digoo_workflow

SCRIPT = Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-stage.py"


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def write_manifest(root: Path, profile: str) -> None:
    arch = root / "docs" / "architecture"
    arch.mkdir(parents=True, exist_ok=True)
    (arch / "baseline-manifest.json").write_text(
        json.dumps({"governance_profile": profile, "status": "DRAFT"}),
        encoding="utf-8",
    )


def write_layout(root: Path, strategy: str) -> None:
    arch = root / "docs" / "architecture"
    arch.mkdir(parents=True, exist_ok=True)
    (arch / "code-layout.json").write_text(
        json.dumps({"version": 1, "strategy": strategy}),
        encoding="utf-8",
    )


class CheckStageTests(unittest.TestCase):
    def test_requires_change_id_for_change_scoped_stage(self) -> None:
        res = run_cli("--step", "06", "--dry-run")
        self.assertEqual(res.returncode, 2)
        self.assertIn("requires --change-id", res.stderr)

    def test_rejects_unknown_stage(self) -> None:
        res = run_cli("--step", "99", "--dry-run")
        self.assertEqual(res.returncode, 2)
        self.assertIn("Unknown stage", res.stderr)

    def test_dry_run_lite_footprint_skips_ceremony_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_manifest(root, "lite")
            write_layout(root, "footprint")
            cdir = root / "openspec" / "changes" / "demo"
            (cdir / "api").mkdir(parents=True, exist_ok=True)
            (cdir / "design").mkdir(parents=True, exist_ok=True)
            (cdir / "api" / "openapi.yaml").write_text("openapi: 3.1.0\npaths: {}\n", encoding="utf-8")
            (cdir / "design" / "user-stories.md").write_text("- Target platforms: web\n", encoding="utf-8")

            # Stage 02 skips absent opt-in reference-research and method-evidence
            r02 = run_cli("--step", "02", "--root", str(root), "--dry-run", "--json")
            self.assertEqual(r02.returncode, 0, r02.stderr)
            d02 = json.loads(r02.stdout)
            self.assertEqual(d02["profile"], "unified")
            statuses02 = {c["id"]: c["status"] for c in d02["checks"]}
            self.assertEqual(statuses02["requirements"], "PLANNED")
            self.assertEqual(statuses02["reference-research"], "SKIP")
            self.assertEqual(statuses02["method-evidence"], "SKIP")

            # Stage 04 skips capabilities & modules under footprint
            r04 = run_cli("--step", "04", "--root", str(root), "--dry-run", "--json")
            self.assertEqual(r04.returncode, 0, r04.stderr)
            d04 = json.loads(r04.stdout)
            statuses04 = {c["id"]: c["status"] for c in d04["checks"]}
            self.assertEqual(statuses04["roadmap"], "PLANNED")
            self.assertEqual(statuses04["capabilities"], "SKIP")
            self.assertEqual(statuses04["modules"], "SKIP")

            # Stage 07 skips absent opt-in traceability & api-io-mapping, keeps openapi-schema & ui-actions
            r07 = run_cli("--step", "07-detailed-design", "--change-id", "demo", "--root", str(root), "--dry-run", "--json")
            self.assertEqual(r07.returncode, 0, r07.stderr)
            d07 = json.loads(r07.stdout)
            statuses07 = {c["id"]: c["status"] for c in d07["checks"]}
            self.assertEqual(statuses07["design-sections"], "PLANNED")
            self.assertEqual(statuses07["test-cases"], "PLANNED")
            self.assertEqual(statuses07["ui-actions"], "PLANNED")
            self.assertEqual(statuses07["openapi-schema"], "PLANNED")
            self.assertEqual(statuses07["field-consistency-design"], "PLANNED")
            self.assertEqual(statuses07["traceability"], "SKIP")
            self.assertEqual(statuses07["api-io-mapping"], "SKIP")
            self.assertEqual(statuses07["method-evidence"], "SKIP")

    def test_dry_run_standard_module_packages_enables_full_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_manifest(root, "standard")
            write_layout(root, "module-packages")
            cdir = root / "openspec" / "changes" / "demo"
            (cdir / "api").mkdir(parents=True, exist_ok=True)
            (cdir / "design").mkdir(parents=True, exist_ok=True)
            (cdir / "api" / "openapi.yaml").write_text("openapi: 3.1.0\npaths: {}\n", encoding="utf-8")

            r04 = run_cli("--step", "04", "--root", str(root), "--dry-run", "--json")
            self.assertEqual(r04.returncode, 0, r04.stderr)
            statuses04 = {c["id"]: c["status"] for c in json.loads(r04.stdout)["checks"]}
            self.assertEqual(statuses04["capabilities"], "PLANNED")
            self.assertEqual(statuses04["modules"], "PLANNED")

            # Opt-in audit CSVs are skipped when absent and planned once created
            r07_absent = run_cli("--step", "07", "--change-id", "demo", "--root", str(root), "--dry-run", "--json")
            self.assertEqual(r07_absent.returncode, 0, r07_absent.stderr)
            s_absent = {c["id"]: c["status"] for c in json.loads(r07_absent.stdout)["checks"]}
            self.assertEqual(s_absent["traceability"], "SKIP")
            self.assertEqual(s_absent["api-io-mapping"], "SKIP")

            (cdir / "traceability.csv").write_text("source_id,target_id\n", encoding="utf-8")
            (cdir / "design" / "api-io-mapping.csv").write_text("operation_id,io_ids\n", encoding="utf-8")
            (cdir / "design" / "io-catalog.csv").write_text("io_id\n", encoding="utf-8")
            r07 = run_cli("--step", "07", "--change-id", "demo", "--root", str(root), "--dry-run", "--json")
            self.assertEqual(r07.returncode, 0, r07.stderr)
            statuses07 = {c["id"]: c["status"] for c in json.loads(r07.stdout)["checks"]}
            self.assertEqual(statuses07["traceability"], "PLANNED")
            self.assertEqual(statuses07["api-traceability"], "PLANNED")
            self.assertEqual(statuses07["api-io-mapping"], "PLANNED")

    def test_all_ten_stages_resolve_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_manifest(root, "lite")
            write_layout(root, "footprint")
            for num in range(1, 11):
                step = f"{num:02d}"
                args = ["--step", step, "--root", str(root), "--dry-run"]
                if num >= 5:
                    args.extend(["--change-id", "demo"])
                res = run_cli(*args)
                self.assertEqual(res.returncode, 0, f"stage {step} failed dry-run: {res.stdout}{res.stderr}")
                self.assertIn("STAGE_CHECK_DRY_RUN", res.stdout)

    def test_real_execution_stage06_pass_and_fail_remediation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_manifest(root, "lite")
            design = root / "openspec" / "changes" / "demo" / "design"
            design.mkdir(parents=True, exist_ok=True)
            # Valid no-UI audit -> PASS
            (design / "figma-audit.md").write_text(
                "# UI Design Contract\n\n## Design Source and Selection\n\n"
                "- Design source status: N/A\n- Reason for no UI: CLI-only backend batch job\n",
                encoding="utf-8",
            )
            ok = run_cli("--step", "06", "--change-id", "demo", "--root", str(root))
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            self.assertIn("STAGE_CHECK_PASSED", ok.stdout)

            # Invalid audit missing reason -> FAIL with actionable HINT
            (design / "figma-audit.md").write_text(
                "# UI Design Contract\n\n## Design Source and Selection\n\n"
                "- Design source status: N/A\n",
                encoding="utf-8",
            )
            bad = run_cli("--step", "06", "--change-id", "demo", "--root", str(root))
            self.assertEqual(bad.returncode, 1, bad.stdout + bad.stderr)
            self.assertIn("STAGE_CHECK_FAILED", bad.stdout)
            self.assertIn("HINT:", bad.stdout)


if __name__ == "__main__":
    unittest.main()
