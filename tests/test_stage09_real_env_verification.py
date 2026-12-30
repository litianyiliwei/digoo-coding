"""Tests for Stage 09 no-stub real-environment verification enforcement."""
from __future__ import annotations

from pathlib import Path

from conftest import sample_baseline_manifest, sample_change_ir, write_json, write_text

from digoo.cli.init_cmd import init_project
from digoo.cli.main import main as cli_main
from digoo.domain import GateStatus, RunContext
from digoo.engine import context as ctx_engine
from digoo.engine import dag, handoff
from digoo.gates import run_single_gate
from digoo.gates.verify import receipt_path
from digoo.storage import ir_store


def _setup_iv_base(tmp_path: Path, cid: str, *, track: str = "standard", external_interfaces: list[dict] | None = None) -> None:
    init_project(tmp_path, project_name="RealEnvDemo", track=track)
    ir = sample_change_ir(cid, has_frontend_ui=False)
    if external_interfaces is not None:
        ir["external_interfaces"] = external_interfaces
        ir["external_interfaces_review"] = {
            "status": "CONFIRMED",
            "summary": "Confirmed external sandbox docs.",
            "materials": [{"name": "Sandbox Spec", "reference": "docs/ext-spec.md"}],
            "questions_asked": [{"question": "Is sandbox live?", "answer": "Yes.", "source": "user"}],
        }
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")


def test_stage09_requires_verification_env_on_full_and_standard_only(tmp_path: Path) -> None:
    cid = "env-req"
    # full track: missing verification_env -> FAIL
    full_root = tmp_path / "full"
    _setup_iv_base(full_root, cid, track="full")
    write_json(
        full_root / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "test_runs": [{"name": "pytest", "status": "PASS"}],
        },
    )
    r_full = run_single_gate(
        "independent-verification",
        RunContext(root=full_root, change_id=cid, stage_id="09-independent-verify", track="full"),
    )
    assert r_full.status == GateStatus.FAIL
    assert "IV_VERIFICATION_ENV_MISSING" in {d.code for d in r_full.diagnostics}

    # standard track: missing verification_env -> FAIL
    std_root = tmp_path / "std"
    _setup_iv_base(std_root, cid, track="standard")
    write_json(
        std_root / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "test_runs": [{"name": "pytest", "status": "PASS"}],
        },
    )
    r_std = run_single_gate(
        "independent-verification",
        RunContext(root=std_root, change_id=cid, stage_id="09-independent-verify", track="standard"),
    )
    assert r_std.status == GateStatus.FAIL
    assert "IV_VERIFICATION_ENV_MISSING" in {d.code for d in r_std.diagnostics}

    # micro track: omitted verification_env stays lightweight -> PASS
    micro_root = tmp_path / "micro"
    _setup_iv_base(micro_root, cid, track="micro")
    write_json(
        micro_root / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
        },
    )
    r_micro = run_single_gate(
        "independent-verification",
        RunContext(root=micro_root, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    assert r_micro.status == GateStatus.PASS


def test_stage09_blocks_stub_mock_fake_and_not_applicable_on_all_tracks(tmp_path: Path) -> None:
    cid = "no-stub"
    for bad_mode in ("stub", "mock", "fake", "in-memory", "simulated", "dry-run", "NOT_APPLICABLE", "n/a", "none"):
        root = tmp_path / f"mode-{bad_mode.lower().replace('/', '_')}"
        _setup_iv_base(root, cid, track="micro")
        write_json(
            root / f"changes/{cid}/evidence/independent-verification.json",
            {
                "builder_identity": "b1",
                "reviewer_identity": "r2",
                "verdict": "PASS",
                "verification_env": {
                    "mode": bad_mode,
                    "used_stubs": False,
                    "target": "http://localhost:8080",
                },
            },
        )
        res = run_single_gate(
            "independent-verification",
            RunContext(root=root, change_id=cid, stage_id="09-independent-verify", track="micro"),
        )
        assert res.status == GateStatus.FAIL, f"Expected FAIL for mode={bad_mode!r}"
        assert "IV_STUB_VERIFICATION_FORBIDDEN" in {d.code for d in res.diagnostics}

    # Stub flags in top-level, test_runs[], and verification_env.verified_services[]
    flag_root = tmp_path / "flags"
    _setup_iv_base(flag_root, cid, track="micro")
    write_json(
        flag_root / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "used_stubs": True,
            "test_runs": [
                {"name": "api-e2e", "status": "PASS", "mode": "stub"},
                {"name": "db-flow", "status": "PASS", "used_stubs": True},
            ],
            "verification_env": {
                "mode": "staging",
                "used_stubs": True,
                "target": "TODO",
                "verified_services": [{"name": "payments", "mode": "mock"}],
            },
        },
    )
    res_flags = run_single_gate(
        "independent-verification",
        RunContext(root=flag_root, change_id=cid, stage_id="09-independent-verify", track="micro"),
    )
    codes = {d.code for d in res_flags.diagnostics}
    assert "IV_STUB_VERIFICATION_FORBIDDEN" in codes
    assert "IV_VERIFICATION_ENV_TARGET_MISSING" in codes

    # Invalid mode & missing/non-bool used_stubs
    bad_schema = tmp_path / "bad-schema"
    _setup_iv_base(bad_schema, cid, track="standard")
    write_json(
        bad_schema / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "test_runs": [{"name": "e2e", "status": "PASS"}],
            "verification_env": {
                "mode": "unknown-env",
                "used_stubs": "false",
                "target": "",
            },
        },
    )
    res_schema = run_single_gate(
        "independent-verification",
        RunContext(root=bad_schema, change_id=cid, stage_id="09-independent-verify", track="standard"),
    )
    schema_codes = {d.code for d in res_schema.diagnostics}
    assert {
        "IV_VERIFICATION_ENV_MODE_INVALID",
        "IV_VERIFICATION_ENV_STUB_FLAG_INVALID",
        "IV_VERIFICATION_ENV_TARGET_MISSING",
    } <= schema_codes


def test_stage09_external_interface_real_env_checks_and_pass(tmp_path: Path) -> None:
    cid = "ext-live"
    ext = [
        {"id": "EXT-PAY", "provider": "Stripe", "sandbox": "yes", "test_double": "MockStripe"},
        {"id": "EXT-SMS", "provider": "AliSMS", "sandbox": "yes", "test_double": "StubSms"},
    ]
    _setup_iv_base(tmp_path, cid, track="full", external_interfaces=ext)

    # Missing external_interface_checks -> FAIL
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "test_runs": [{"name": "e2e", "status": "PASS"}],
            "verification_env": {
                "mode": "staging",
                "used_stubs": False,
                "target": "https://staging.example.com",
            },
        },
    )
    ctx09 = RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="full")
    r_miss = run_single_gate("independent-verification", ctx09)
    assert "IV_EXT_IFACE_CHECK_MISSING" in {d.code for d in r_miss.diagnostics}

    # Stubbed EXT-PAY, failed/missing EXT-SMS -> FAIL
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "test_runs": [{"name": "e2e", "status": "PASS"}],
            "verification_env": {
                "mode": "staging",
                "used_stubs": False,
                "target": "https://staging.example.com",
                "external_interface_checks": [
                    {
                        "id": "EXT-PAY",
                        "mode": "mock",
                        "target": "http://mock-stripe.local",
                        "used_stubs": True,
                        "verdict": "FAIL",
                    }
                ],
            },
        },
    )
    bad_codes = {d.code for d in run_single_gate("independent-verification", ctx09).diagnostics}
    assert {
        "IV_STUB_VERIFICATION_FORBIDDEN",
        "IV_EXT_IFACE_CHECK_FAILED",
        "IV_EXT_IFACE_CHECK_MISSING",
    } <= bad_codes

    # Context preflight_warning fires while invalid and reminds to request missing external config from user
    bundle_warn = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    warn_text = bundle_warn.get("preflight_warning", "")
    assert "real-environment verification" in warn_text
    assert "EXT-PAY (Stripe)" in warn_text and "EXT-SMS (AliSMS)" in warn_text
    assert "ask the user to provide" in warn_text
    assert "test_data_status" in warn_text

    # Explicit external_config_status=PENDING_USER and test_data_status=WAITING_USER block Stage 09 fail-closed
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "test_runs": [{"name": "e2e", "status": "PASS"}],
            "verification_env": {
                "mode": "sandbox",
                "used_stubs": False,
                "target": "https://staging.example.com",
                "external_config_status": "PENDING_USER",
                "test_data_status": "WAITING_USER",
                "test_data_sources": [{"name": "mock-orders", "mode": "mock"}, "TODO"],
            },
        },
    )
    pending_codes = {d.code for d in run_single_gate("independent-verification", ctx09).diagnostics}
    assert {
        "IV_EXTERNAL_CONFIG_PENDING",
        "IV_TEST_DATA_PENDING",
        "IV_STUB_VERIFICATION_FORBIDDEN",
        "IV_VERIFICATION_ENV_INVALID",
    } <= pending_codes

    # Valid complete real-env verification passes cleanly & clears preflight_warning & renders handoff
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "test_runs": [{"name": "e2e", "status": "PASS", "mode": "staging", "used_stubs": False}],
            "verification_env": {
                "mode": "staging",
                "used_stubs": False,
                "target": "https://staging.example.com",
                "verified_services": ["orders-api", "postgres-staging"],
                "test_data_status": "USER_PROVIDED",
                "test_data_sources": ["fixtures/desensitized-orders.json"],
                "external_interface_checks": [
                    {
                        "id": "EXT-PAY",
                        "mode": "sandbox",
                        "target": "https://api.stripe.com/v1",
                        "used_stubs": False,
                        "verdict": "PASS",
                    },
                    {
                        "id": "EXT-SMS",
                        "mode": "sandbox",
                        "target": "https://dysmsapi.aliyuncs.com",
                        "used_stubs": False,
                        "verdict": "PASS",
                    },
                ],
            },
        },
    )
    assert run_single_gate("independent-verification", ctx09).status == GateStatus.PASS
    bundle_ok = ctx_engine.build_stage_context(tmp_path, "09", change_id=cid)
    assert "preflight_warning" not in bundle_ok

    md_path = handoff.render_handoff_markdown(tmp_path, "09-independent-verify", "ok", [], [], change_id=cid)
    md_text = md_path.read_text(encoding="utf-8")
    assert "## Real-Environment Verification" in md_text
    assert "https://staging.example.com" in md_text
    assert "USER_PROVIDED" in md_text and "fixtures/desensitized-orders.json" in md_text
    assert "EXT-PAY" in md_text and "EXT-SMS" in md_text


def test_stage09_smoke_receipt_crosscheck_and_ci_check(tmp_path: Path, capsys) -> None:
    cid = "smoke-s09"
    init_project(tmp_path, project_name="SmokeS09", track="standard")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nClean.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {
            "smoke_mode": "journey",
            "stacks": [{"id": "api", "kind": "backend", "path": ".", "test_cmd": "echo ok", "smoke_cmd": "echo ok"}],
        },
    )
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    dag.finish_stage(tmp_path, "03", summary="ok")
    dag.approve(tmp_path, "03", approver="alice", transition=True)
    dag.start_change(tmp_path, cid)
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid, has_frontend_ui=False))
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "05", change_id=cid, summary="ok")
    dag.approve(tmp_path, "05", change_id=cid, approver="alice", transition=True)
    ir_store.render_markdown_views(tmp_path, change_id=cid)
    dag.finish_stage(tmp_path, "07", change_id=cid, summary="ok")
    dag.approve(tmp_path, "07", change_id=cid, approver="alice", transition=True)
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {"builder_identity": "b1", "verdict": "PASS", "smoke_status": "PASS"},
    )
    write_json(
        receipt_path(tmp_path, cid, "08-implementation"),
        {
            "overall_status": "PASS",
            "smoke_status": "PASS",
            "diff_sha256": "",
            "layer_counts": {"unit": 1, "smoke": 1},
        },
    )
    dag.finish_stage(tmp_path, "08", change_id=cid, summary="ok")
    dag.approve(tmp_path, "08", change_id=cid, approver="alice", transition=True)

    # Mismatched smoke_status between Stage 09 receipt and independent-verification.json -> FAIL
    write_json(
        receipt_path(tmp_path, cid, "09-independent-verify"),
        {
            "overall_status": "PASS",
            "smoke_status": "FAIL",
            "diff_sha256": "",
            "layer_counts": {"unit": 1, "smoke": 0},
        },
    )
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "smoke_status": "PASS",
            "test_runs": [{"name": "smoke", "status": "PASS"}],
            "verification_env": {
                "mode": "local-live",
                "used_stubs": False,
                "target": "http://127.0.0.1:8000",
            },
        },
    )
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    r_te = run_single_gate(
        "test-evidence-integrity",
        RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="standard"),
    )
    assert "VERIFICATION_RECEIPT_MISMATCH" in {d.code for d in r_te.diagnostics}

    # Restore valid Stage 09 receipt, finish & approve Stage 09, then verify ci-check catches missing verification_env
    write_json(
        receipt_path(tmp_path, cid, "09-independent-verify"),
        {
            "overall_status": "PASS",
            "smoke_status": "PASS",
            "diff_sha256": "",
            "layer_counts": {"unit": 1, "smoke": 1},
        },
    )
    dag.finish_stage(tmp_path, "09", change_id=cid, summary="ok")
    dag.approve(tmp_path, "09", change_id=cid, approver="alice", transition=True)
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {"builder_identity": "b1", "reviewer_identity": "r2", "verdict": "PASS"},
    )
    rc = cli_main(["ci-check", "--root", str(tmp_path), "--change-id", cid])
    assert rc == 1
    assert "verification_env" in capsys.readouterr().out
