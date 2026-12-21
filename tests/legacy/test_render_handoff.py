#!/usr/bin/env python3
"""Regression tests for scripts/render-handoff.py."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import digoo_workflow
from digoo_workflow import paths as _digoo_paths

SCRIPTS = Path(digoo_workflow.__file__).resolve().parent / "scripts"
ROOT = SCRIPTS.parent
SCRIPT = SCRIPTS / "render-handoff.py"
CHANGE = "demo-handoff"


class RenderHandoffTests(unittest.TestCase):
    def _seed_common(self, base: Path) -> None:
        (base / "process").mkdir(parents=True, exist_ok=True)
        for fname in ("WORKFLOW-STAGES.json", "STEP-ARTIFACT-CONTRACTS.json"):
            (base / "process" / fname).write_text(
                _digoo_paths.toolkit_asset(f"process/{fname}").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
        (base / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
        (base / "docs" / "architecture" / "baseline-manifest.json").write_text(
            json.dumps({"schema_version": "1.0", "governance_profile": "lite", "status": "FROZEN", "version": "1.0.0"}),
            encoding="utf-8",
        )

    def test_renders_change_handoff_from_evidence_and_review_packet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._seed_common(base)
            ev_dir = base / "workflow" / "evidence" / CHANGE
            ev_dir.mkdir(parents=True, exist_ok=True)
            (ev_dir / "07-detailed-design.json").write_text(
                json.dumps({
                    "step_id": "07-detailed-design",
                    "change_id": CHANGE,
                    "outputs": [
                        {"path": f"openspec/changes/{CHANGE}/design.md", "status": "created"},
                        {"path": f"openspec/changes/{CHANGE}/traceability.csv", "status": "n/a", "waiver_reason": "optional in governance_profile=lite"},
                    ],
                    "checks": [
                        {"name": "design-sections", "status": "passed", "command": "python scripts/check-design-sections.py --change demo-handoff", "exit_code": 0, "log": f"workflow/evidence/{CHANGE}/sections.log"},
                    ],
                }),
                encoding="utf-8",
            )
            (ev_dir / "07-detailed-design-review.json").write_text(
                json.dumps({
                    "step_id": "07-detailed-design",
                    "change_id": CHANGE,
                    "summary": "Detailed design ready for review",
                    "warnings": ["[design-sections] advisory note"],
                    "targets": [{"path": f"openspec/changes/{CHANGE}/design.md", "sha256": "abc123", "size_bytes": 1200}],
                    "checks": [{"name": "design-sections", "status": "passed", "exit_code": 0, "command": "python scripts/check-design-sections.py --change demo-handoff", "log": f"workflow/evidence/{CHANGE}/sections.log"}],
                }),
                encoding="utf-8",
            )
            ddir = base / "openspec" / "changes" / CHANGE / "design"
            ddir.mkdir(parents=True, exist_ok=True)
            (ddir / "baseline-impact.md").write_text(
                "# Impact\n- This Change baseline classification: CHANGE_ONLY\n- Overall conclusion: COMPATIBLE\n",
                encoding="utf-8",
            )

            r = subprocess.run(
                [sys.executable, str(SCRIPT), "--step", "07-detailed-design", "--change-id", CHANGE, "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            out = r.stdout
            self.assertIn("# Stage Handoff Report: 07-detailed-design", out)
            self.assertIn(f"openspec/changes/{CHANGE}/design.md", out)
            self.assertIn("design-sections", out)
            self.assertIn("[design-sections] advisory note", out)
            self.assertIn("CHANGE_ONLY", out)
            self.assertIn("08-implementation-orchestrator", out)
            self.assertIn("## Reviewer Focus (AI-authored summary)", out)

    def test_fails_when_evidence_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._seed_common(base)
            r = subprocess.run(
                [sys.executable, str(SCRIPT), "--step", "02-requirements-analysis", "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
