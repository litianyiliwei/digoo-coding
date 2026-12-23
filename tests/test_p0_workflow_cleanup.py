"""Regression tests for P0 workflow cleanup (Stage 09 finish-stage, CLI hints, dedup, zh overview)."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import digoo_workflow
from digoo_workflow import paths as digoo_paths

SCRIPTS = Path(digoo_workflow.__file__).resolve().parent / "scripts"


def _load_workflow_module(root: Path):
    spec = importlib.util.spec_from_file_location("digoo_wf_p0_test", SCRIPTS / "workflow.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.ROOT = root
    return mod


def test_stage09_has_passing_iv_check_accepts_check_stage_log_and_json() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        mod = _load_workflow_module(root)

        text_log = root / "workflow/evidence/demo/09-check-stage.log"
        text_log.parent.mkdir(parents=True, exist_ok=True)
        text_log.write_text(
            "STAGE_CHECK step=09-independent-verification\n"
            "  [PASS] independent-verification: ok\n"
            "STAGE_CHECK_PASSED (1 passed, 0 skipped)\n",
            encoding="utf-8",
        )
        assert mod._has_passing_iv_check(
            [
                {
                    "name": "09-check-stage",
                    "kind": "automated",
                    "status": "passed",
                    "command": "digoo check stage --step 09-independent-verification --change-id demo",
                    "exit_code": 0,
                    "log": "workflow/evidence/demo/09-check-stage.log",
                }
            ]
        )

        json_log = root / "workflow/evidence/demo/09-check-stage.json"
        json_log.write_text(
            json.dumps(
                {
                    "step": "09-independent-verification",
                    "checks": [{"id": "independent-verification", "status": "PASS"}],
                }
            ),
            encoding="utf-8",
        )
        assert mod._has_passing_iv_check(
            [
                {
                    "command": "digoo check stage --step 09 --change-id demo",
                    "exit_code": 0,
                    "log": "workflow/evidence/demo/09-check-stage.json",
                }
            ]
        )

        fail_log = root / "workflow/evidence/demo/09-fail.log"
        fail_log.write_text("  [FAIL] independent-verification (exit 1)\n", encoding="utf-8")
        assert not mod._has_passing_iv_check(
            [
                {
                    "status": "passed",
                    "command": "digoo check stage --step 09-independent-verification --change-id demo",
                    "exit_code": 0,
                    "log": "workflow/evidence/demo/09-fail.log",
                }
            ]
        )
        assert not mod._has_passing_iv_check(
            [
                {
                    "status": "passed",
                    "command": "digoo check stage --step 08-implementation-orchestrator --change-id demo",
                    "exit_code": 0,
                    "log": "workflow/evidence/demo/09-check-stage.log",
                }
            ]
        )
        assert mod._has_passing_iv_check(
            [
                {
                    "status": "passed",
                    "command": "digoo check independent-verification --report r.md --evidence e.json",
                    "exit_code": 0,
                }
            ]
        )


def test_independent_verification_accepts_digoo_check_commands() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        change = "demo-digoo"
        ev_dir = root / "openspec/changes" / change / "design/evidence"
        ev_dir.mkdir(parents=True, exist_ok=True)
        (root / "openspec/changes" / change / "design/ui-actions.csv").write_text(
            "page_id,element_id,element_type,action_type,route,operation_id,handler\n"
            "PAGE-001,E1,button,api,,listItems,load\n",
            encoding="utf-8",
        )
        (root / "openspec/changes" / change / "design/figma-audit.md").write_text(
            "# UI Audit\n- Design source status: APPROVED\n",
            encoding="utf-8",
        )
        (root / "docs/architecture").mkdir(parents=True, exist_ok=True)
        (root / "docs/architecture/baseline-manifest.json").write_text(
            json.dumps({"ui_mode": "requirements-direct", "governance_profile": "unified"}),
            encoding="utf-8",
        )
        log = root / "check.log"
        log.write_text("ok\n", encoding="utf-8")
        ui_ev = ev_dir / "independent-ui-wiring-check.json"
        ui_ev.write_text(
            json.dumps(
                {
                    "change_id": change,
                    "verdict": "PASS",
                    "independent": True,
                    "verifier_identity": "verifier",
                    "builder_identity": "builder",
                }
            ),
            encoding="utf-8",
        )
        fc_ev = ev_dir / "independent-field-consistency-check.json"
        fc_ev.write_text(
            json.dumps(
                {
                    "change_id": change,
                    "verdict": "PASS",
                    "independent": True,
                    "verifier_identity": "verifier",
                    "builder_identity": "builder",
                }
            ),
            encoding="utf-8",
        )
        report = ev_dir / "independent-verification-report.md"
        report.write_text(
            "判定：PASS\n## 1. 验证范围\n## 2. 验收标准\n## 3. 测试与检查\n## 7. 最终判定\n",
            encoding="utf-8",
        )
        evidence = ev_dir / "independent-verification.json"
        evidence.write_text(
            json.dumps(
                {
                    "change_id": change,
                    "verdict": "PASS",
                    "source_revision": "abc123",
                    "revision_stable": True,
                    "read_only": True,
                    "verifier_identity": "verifier",
                    "builder_identity": "builder",
                    "acceptance_checks": [
                        {"id": "AC-1", "result": "PASS", "evidence": "tests/test_a.py::test_ok"}
                    ],
                    "test_runs": [
                        {"command": "pytest -q", "exit_code": 0, "log": "check.log"},
                        {"command": f"digoo check ui-wiring --change {change} --independent", "exit_code": 0, "log": "check.log"},
                        {"command": f"digoo check field-consistency --change {change} --independent", "exit_code": 0, "log": "check.log"},
                    ],
                    "ui_wiring_check": {
                        "result": "PASS",
                        "evidence": f"openspec/changes/{change}/design/evidence/independent-ui-wiring-check.json",
                    },
                    "field_consistency_check": {
                        "result": "PASS",
                        "evidence": f"openspec/changes/{change}/design/evidence/independent-field-consistency-check.json",
                    },
                    "findings": [],
                }
            ),
            encoding="utf-8",
        )
        res = subprocess.run(
            [
                sys.executable,
                str(SCRIPTS / "check-independent-verification.py"),
                "--report",
                str(report),
                "--evidence",
                str(evidence),
                "--root",
                str(root),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert res.returncode == 0, res.stdout + res.stderr


def test_stage08_init_does_not_rerun_baseline_governance() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "scripts").mkdir(parents=True)
        (root / "docs/architecture").mkdir(parents=True)
        (root / "docs/architecture/baseline-manifest.json").write_text(
            json.dumps({"governance_profile": "unified"}), encoding="utf-8"
        )
        (root / "scripts/workflow.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
        (root / "scripts/baseline-governance.py").write_text(
            "import sys; sys.stderr.write('DUPLICATE_CALL'); sys.exit(99)\n", encoding="utf-8"
        )
        (root / "scripts/implementation-snapshot.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
        (root / "scripts/code-context.py").write_text("import sys; sys.exit(0)\n", encoding="utf-8")
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / "stage08-init.py"), "demo-s08", "--root", str(root)],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert res.returncode == 0, res.stdout + res.stderr
        assert "DUPLICATE_CALL" not in res.stderr


def test_stage_io_overview_zh_hash_matches_english() -> None:
    en_text = digoo_paths.toolkit_asset("process/STAGE-IO-OVERVIEW.md").read_text(encoding="utf-8")
    zh_text = digoo_paths.toolkit_asset("process/STAGE-IO-OVERVIEW-zh.md").read_text(encoding="utf-8")
    en_match = re.search(r"src-sha256:([0-9a-f]+)", en_text)
    zh_match = re.search(r"src-sha256:([0-9a-f]+)", zh_text)
    assert en_match and zh_match
    assert zh_match.group(1) == en_match.group(1)


def test_check_stage_marks_output_context_advisory_and_omits_unused_method_evidence() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "docs/architecture").mkdir(parents=True)
        (root / "docs/architecture/baseline-manifest.json").write_text(
            json.dumps({"governance_profile": "unified", "status": "DRAFT"}), encoding="utf-8"
        )
        res = subprocess.run(
            [sys.executable, str(SCRIPTS / "check-stage.py"), "--step", "02", "--root", str(root), "--dry-run", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        assert res.returncode == 0, res.stdout + res.stderr
        checks = {c["id"]: c for c in json.loads(res.stdout)["checks"]}
        assert "method-evidence" not in checks
        assert checks["output-context"]["advisory"] is True


def test_new_change_assets_omits_optional_ui_review_file() -> None:
    from digoo_workflow import cli

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        assert cli.main(["init", "--project", str(root), "--lang", "en"]) == 0
        assert cli.main(["new-change-assets", "demo-ui", "--ui-mode", "design-first", "--root", str(root)]) == 0
        design_dir = root / "openspec/changes/demo-ui/design"
        assert (design_dir / "figma-audit.md").is_file()
        assert (design_dir / "ui-actions.csv").is_file()
        assert not (design_dir / "evidence/ui-review.md").exists()
