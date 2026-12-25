"""Tests for journey reachability, orchestration chains, unreachable-after-nav detection,
layered test execution receipts, anti-substitution gates, UX deviation governance, and handoff transparency.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from conftest import sample_change_ir, sample_domain_ir, write_json, write_text
from digoo.analyzers.footprint import check_change_footprint, compute_diff_snapshot
from digoo.analyzers.wiring import UIWiringAnalyzer
from digoo.domain import GateStatus, RunContext
from digoo.engine import handoff
from digoo.gates import run_single_gate
from digoo.gates.verify import receipt_path, run_quality_gates_config, validate_quality_gates_file
from digoo.storage import ir_store


def _make_orchestrated_batch_ir(change_id: str = "batch-recog") -> dict:
    return {
        "change_id": change_id,
        "title": "Confirm order and start recognition",
        "track": "full",
        "has_frontend_ui": True,
        "has_api": False,
        "target_platforms": ["web", "backend"],
        "baseline_impact": {"classification": "NO_IMPACT", "notes": ""},
        "acceptance_criteria": [
            {"id": "AC-001", "description": "Clicking confirm order and start recognition moves batch to DRAFT_READY."}
        ],
        "pages": [
            {
                "id": "PAGE-001",
                "route": "/upload",
                "component_path": "web/src/views/BatchUpload.vue",
                "states": ["ORDER_EDITING", "ORDER_CONFIRMED", "RECOGNITION_RUNNING"],
            },
            {
                "id": "PAGE-002",
                "route": "/batches/detail",
                "component_path": "web/src/views/BatchDetail.vue",
                "states": ["DRAFT_READY"],
            },
        ],
        "ui_actions": [
            {
                "id": "UA-001",
                "page_id": "PAGE-001",
                "element_id": "init",
                "element_type": "lifecycle",
                "action_type": "init",
                "handler": "loadDraftImages",
                "post_state": "ORDER_EDITING",
            },
            {
                "id": "UA-021",
                "page_id": "PAGE-001",
                "element_id": "btn-confirm-and-start",
                "label": "确认顺序并开始识别",
                "element_type": "button",
                "action_type": "submit",
                "handler": "confirmOrderAndStartRecognition",
                "operation_sequence": ["confirmImageOrder", "startImageRecognition"],
                "pre_state": "ORDER_EDITING",
                "post_state": "RECOGNITION_RUNNING",
                "navigates_to": "PAGE-002",
                "ac_ids": ["AC-001"],
            },
            {
                "id": "UA-099",
                "page_id": "PAGE-002",
                "element_id": "init-detail",
                "element_type": "lifecycle",
                "action_type": "init",
                "handler": "loadBatchDetail",
                "post_state": "DRAFT_READY",
            },
        ],
        "user_journeys": [
            {
                "id": "JRN-001",
                "title": "Confirm order and start recognition -> DRAFT_READY",
                "ac_ids": ["AC-001"],
                "critical": True,
                "entry_page": "PAGE-001",
                "max_user_clicks": 1,
                "steps": [
                    {
                        "step": 1,
                        "page_id": "PAGE-001",
                        "trigger_action_id": "UA-021",
                        "expected_api_calls": ["confirmImageOrder", "startImageRecognition"],
                        "next_page": "PAGE-002",
                    }
                ],
                "expected_terminal_state": "DRAFT_READY",
                "verified_by_tc_ids": ["TC-046"],
            }
        ],
        "ux_deviations": [],
        "field_mappings": [],
        "slice": {"owned": ["web/src/**"], "integration": []},
        "test_cases": [
            {
                "id": "TC-010",
                "ac_ids": ["AC-001"],
                "level": "integration",
                "polarity": "negative",
                "summary": "Unconfirmed order returns 409",
            },
            {
                "id": "TC-046",
                "ac_ids": ["AC-001"],
                "level": "component",
                "polarity": "positive",
                "summary": "Click confirm & start calls confirmImageOrder then startImageRecognition and reaches DRAFT_READY",
            },
        ],
    }


def test_unreachable_after_nav_and_orchestration_and_template_binding(tmp_path: Path) -> None:
    cid = "batch-recog"
    ir = _make_orchestrated_batch_ir(cid)
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)

    # Reproduce the EXACT real-world bug:
    # 1. Button guarded by v-if="batch", only truthy assignment immediately calls router.push(...)
    # 2. confirmOrderAndStartRecognition omits startImageRecognition
    # 3. Template does not bind confirmOrderAndStartRecognition directly
    write_text(
        tmp_path / "web/src/views/BatchUpload.vue",
        "<template>\n"
        "  <button @click='wrongFn'>确认顺序并开始识别</button>\n"
        "  <button v-if='batch' @click='startRecognitionSubmit'>开始识别</button>\n"
        "</template>\n"
        "<script setup>\n"
        "const batch = ref(null);\n"
        "const loadDraftImages = () => {};\n"
        "async function confirmOrderAndStartRecognition() {\n"
        "  const res = await confirmImageOrder();\n"
        "  batch.value = res;\n"
        "  router.push('/batches/detail');\n"
        "}\n"
        "async function startRecognitionSubmit() {\n"
        "  await startImageRecognition(batch.value.id);\n"
        "}\n"
        "</script>\n",
    )
    write_text(
        tmp_path / "web/src/views/BatchDetail.vue",
        "<template><div>Detail</div></template>\n<script setup>const loadBatchDetail = () => {};</script>\n",
    )

    codes = {d.code for d in UIWiringAnalyzer().analyze(RunContext(root=tmp_path, change_id=cid))}
    assert "UI_UNREACHABLE_AFTER_NAV" in codes
    assert "UI_HANDLER_UNBOUND_IN_TEMPLATE" in codes
    assert "UI_ORCHESTRATION_STEP_MISSING" in codes

    # Wrong call order triggers UI_ORCHESTRATION_ORDER_MISMATCH
    write_text(
        tmp_path / "web/src/views/BatchUpload.vue",
        "<template><button @click='confirmOrderAndStartRecognition'>确认顺序并开始识别</button></template>\n"
        "<script setup>\n"
        "const loadDraftImages = () => {};\n"
        "async function confirmOrderAndStartRecognition() {\n"
        "  await startImageRecognition();\n"
        "  await confirmImageOrder();\n"
        "  router.push('/batches/detail');\n"
        "}\n"
        "</script>\n",
    )
    codes_order = {d.code for d in UIWiringAnalyzer().analyze(RunContext(root=tmp_path, change_id=cid))}
    assert "UI_ORCHESTRATION_ORDER_MISMATCH" in codes_order
    assert "UI_UNREACHABLE_AFTER_NAV" not in codes_order

    # Correct orchestration passes cleanly with zero findings!
    write_text(
        tmp_path / "web/src/views/BatchUpload.vue",
        "<template><button @click='confirmOrderAndStartRecognition'>确认顺序并开始识别</button></template>\n"
        "<script setup>\n"
        "const loadDraftImages = () => {};\n"
        "async function confirmOrderAndStartRecognition() {\n"
        "  const res = await confirmImageOrder();\n"
        "  await startImageRecognition(res.id);\n"
        "  router.push('/batches/detail');\n"
        "}\n"
        "</script>\n",
    )
    assert UIWiringAnalyzer().analyze(RunContext(root=tmp_path, change_id=cid)) == []


def test_journey_reachability_blocks_split_dead_state_and_negative_only_tests(tmp_path: Path) -> None:
    cid = "split-bug"
    ir = _make_orchestrated_batch_ir(cid)
    # Introduce:
    # 1. Producer UA-021 navigates to PAGE-002 while UA-022 on PAGE-001 requires pre_state ORDER_CONFIRMED
    ir["ui_actions"][1]["operation_sequence"] = ["confirmImageOrder"]  # missing startImageRecognition
    ir["ui_actions"][1]["post_state"] = "ORDER_CONFIRMED"
    ir["ui_actions"].append(
        {
            "id": "UA-022",
            "page_id": "PAGE-001",
            "element_id": "btn-start",
            "element_type": "button",
            "action_type": "submit",
            "handler": "startRecognitionSubmit",
            "operation_id": "startImageRecognition",
            "pre_state": "ORDER_CONFIRMED",
            "post_state": "RECOGNITION_RUNNING",
        }
    )
    # 2. Step 2 stays on PAGE-001 after Step 1 navigated to PAGE-002, and exceeds max_user_clicks=1
    ir["user_journeys"][0]["steps"].append(
        {
            "step": 2,
            "page_id": "PAGE-001",
            "trigger_action_id": "UA-022",
            "expected_api_calls": ["startImageRecognition"],
        }
    )
    # 3. Only negative test linked to journey
    ir["user_journeys"][0]["verified_by_tc_ids"] = ["TC-010"]
    # 4. Unapproved UX deviation
    ir["ux_deviations"] = [
        {
            "id": "UXD-001",
            "prototype_ref": "proto#upload",
            "original_ux": "1-click confirm & start",
            "proposed_ux": "2 separate buttons",
            "reason": "API split",
        }
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)

    j_codes = {d.code for d in ir_store.validate_journey_reachability(tmp_path, cid)}
    assert {
        "IR_ACTION_UNREACHABLE_STATE",
        "IR_JOURNEY_CLICK_BUDGET",
        "IR_JOURNEY_PAGE_DISCONNECT",
        "IR_JOURNEY_ORCHESTRATION_GAP",
        "IR_JOURNEY_NO_POSITIVE_UI_TEST",
    } <= j_codes

    c_codes = {d.code for d in ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=True)}
    assert "IR_UX_DEVIATION_UNAPPROVED" in c_codes

    # Invalid test_case level (static/manual) rejected
    ir["test_cases"][0]["level"] = "ui-wiring"
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)
    assert "IR_TEST_LEVEL_INVALID" in {
        d.code for d in ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=True)
    }


def test_layered_quality_gates_executes_smoke_writes_receipt_and_parses_reports(tmp_path: Path) -> None:
    cid = "layered-ok"
    ir = _make_orchestrated_batch_ir(cid)
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)

    # 1. Missing component_test_cmd & e2e_cmd on full UI Change -> FAIL
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {
            "stacks": [
                {"id": "web", "kind": "frontend", "path": ".", "test_cmd": f"{sys.executable} -c \"print('unit ok')\""}
            ]
        },
    )
    assert validate_quality_gates_file(tmp_path) == []
    diags_missing = run_quality_gates_config(
        tmp_path, change_id=cid, stage_id="08-implementation", has_frontend_ui=True, track="full"
    )
    assert any(d.code == "QG_FRONTEND_BEHAVIOR_CMD_MISSING" for d in diags_missing)

    # 2. Configure Vitest JSON component report + smoke_cmd (smoke_mode='journey')
    comp_script = (
        "import json, pathlib; "
        "pathlib.Path('comp-report.json').write_text(json.dumps({"
        "'numTotalTests': 1, 'numPassedTests': 1, 'numFailedTests': 0, "
        "'testResults': [{'assertionResults': [{'title': 'TC-046 confirms and starts'}]}]"
        "}))"
    )
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {
            "smoke_mode": "journey",
            "stacks": [
                {
                    "id": "web",
                    "kind": "frontend",
                    "path": ".",
                    "test_cmd": f"{sys.executable} -c \"print('unit ok')\"",
                    "component_test_cmd": f"{sys.executable} -c \"{comp_script}\"",
                    "component_report_path": "comp-report.json",
                    "smoke_cmd": f"{sys.executable} -c \"print('journey smoke ok')\"",
                }
            ],
        },
    )
    diags_ok = run_quality_gates_config(
        tmp_path, change_id=cid, stage_id="08-implementation", has_frontend_ui=True, track="full"
    )
    assert diags_ok == []
    rp = receipt_path(tmp_path, cid, "08-implementation")
    assert rp.is_file()
    rec = json.loads(rp.read_text(encoding="utf-8"))
    assert rec["overall_status"] == "PASS"
    assert rec["smoke_status"] == "PASS"
    assert rec["smoke_mode"] == "journey"
    assert rec["layer_counts"]["component"] == 1
    assert rec["layer_counts"]["smoke"] == 1

    # Stage 09 receipt goes to separate file so Stage 08 pinned receipt stays untouched
    run_quality_gates_config(
        tmp_path, change_id=cid, stage_id="09-independent-verify", has_frontend_ui=True, track="full"
    )
    assert receipt_path(tmp_path, cid, "09-independent-verify").is_file()


def test_anti_substitution_gate_blocks_fake_component_and_missing_smoke_journey(tmp_path: Path) -> None:
    cid = "anti-sub"
    ir = _make_orchestrated_batch_ir(cid)
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)
    write_text(tmp_path / "web/src/utils/calc.spec.ts", "test('TC-046 math', () => expect(1+1).toBe(2));\n")
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {
            "smoke_mode": "journey",
            "stacks": [
                {
                    "id": "web",
                    "kind": "frontend",
                    "path": ".",
                    "component_test_cmd": "echo ok",
                    "smoke_cmd": "echo ok",
                }
            ],
        },
    )
    snap = compute_diff_snapshot(tmp_path, changed_files=["web/src/utils/calc.spec.ts"])
    write_json(
        receipt_path(tmp_path, cid, "08-implementation"),
        {
            "overall_status": "PASS",
            "smoke_status": "PASS",
            "diff_sha256": snap["diff_sha256"],
            "layer_counts": {"component": 1, "smoke": 1},
        },
    )

    # Case 1: static gate substitution (`ui-wiring`) -> FORBIDDEN
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {
            "builder_identity": "b1",
            "verdict": "PASS",
            "diff_sha256": snap["diff_sha256"],
            "smoke_status": "PASS",
            "tc_results": [
                {
                    "tc_id": "TC-046",
                    "declared_level": "component",
                    "executed_level": "ui-wiring",
                    "test_file": "web/src/utils/calc.spec.ts",
                    "status": "PASS",
                }
            ],
        },
    )
    ctx08 = RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="full", has_frontend_ui=True, options={"changed_files": ["web/src/utils/calc.spec.ts"]})
    r_sub = run_single_gate("test-evidence-integrity", ctx08)
    assert r_sub.status == GateStatus.FAIL
    assert "TC_STATIC_SUBSTITUTION_FORBIDDEN" in {d.code for d in r_sub.diagnostics}

    # Case 2: pure utils test pretending to be component test -> HOLLOW
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {
            "builder_identity": "b1",
            "verdict": "PASS",
            "diff_sha256": snap["diff_sha256"],
            "smoke_status": "PASS",
            "tc_results": [
                {
                    "tc_id": "TC-046",
                    "declared_level": "component",
                    "executed_level": "component",
                    "test_file": "web/src/utils/calc.spec.ts",
                    "status": "PASS",
                }
            ],
        },
    )
    r_hollow = run_single_gate("test-evidence-integrity", ctx08)
    assert "TC_COMPONENT_TEST_HOLLOW" in {d.code for d in r_hollow.diagnostics}

    # Case 3: smoke_mode='journey' missing smoke_evidence -> FAIL
    r_bv = run_single_gate("builder-verification", ctx08)
    assert "BV_SMOKE_JOURNEY_MISSING" in {d.code for d in r_bv.diagnostics}

    # Case 4: real component test mounting BatchUpload + clicking + smoke_evidence -> PASS
    write_text(
        tmp_path / "web/src/views/__tests__/BatchUpload.spec.ts",
        "import BatchUpload from '../BatchUpload.vue';\n"
        "it('TC-046 confirms and starts', async () => {\n"
        "  const w = mount(BatchUpload);\n"
        "  await w.find('button').trigger('click');\n"
        "});\n",
    )
    snap2 = compute_diff_snapshot(tmp_path, changed_files=["web/src/views/__tests__/BatchUpload.spec.ts"])
    write_json(
        receipt_path(tmp_path, cid, "08-implementation"),
        {
            "overall_status": "PASS",
            "smoke_status": "PASS",
            "diff_sha256": snap2["diff_sha256"],
            "layer_counts": {"component": 1, "smoke": 1},
        },
    )
    write_json(
        tmp_path / f"changes/{cid}/evidence/builder-verification.json",
        {
            "builder_identity": "b1",
            "verdict": "PASS",
            "diff_sha256": snap2["diff_sha256"],
            "smoke_status": "PASS",
            "smoke_evidence": {"exercised_journeys": ["JRN-001"], "observed_terminal_states": ["DRAFT_READY"]},
            "tc_results": [
                {
                    "tc_id": "TC-046",
                    "declared_level": "component",
                    "executed_level": "component",
                    "test_file": "web/src/views/__tests__/BatchUpload.spec.ts",
                    "test_title": "TC-046 confirms and starts",
                    "status": "PASS",
                }
            ],
        },
    )
    ctx08_ok = RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="full", has_frontend_ui=True, options={"changed_files": ["web/src/views/__tests__/BatchUpload.spec.ts"]})
    assert run_single_gate("test-evidence-integrity", ctx08_ok).status == GateStatus.PASS
    assert run_single_gate("builder-verification", ctx08_ok).status == GateStatus.PASS

    # Stage 09 rejects missing journey_checks and static gate substitution
    write_text(tmp_path / f"changes/{cid}/evidence/independent-verification.md", "# Verify\nPASS\n")
    write_json(
        tmp_path / f"changes/{cid}/evidence/independent-verification.json",
        {
            "builder_identity": "b1",
            "reviewer_identity": "r2",
            "verdict": "PASS",
            "diff_sha256": snap2["diff_sha256"],
            "test_runs": [{"name": "component", "status": "PASS"}],
            "journey_checks": [
                {
                    "journey_id": "JRN-001",
                    "reachability_trace": "",
                    "verified_by_test_file": "ui-wiring",
                    "verdict": "PASS",
                }
            ],
        },
    )
    ctx09 = RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="full", has_frontend_ui=True, options={"changed_files": ["web/src/views/__tests__/BatchUpload.spec.ts"]})
    iv_codes = {d.code for d in run_single_gate("independent-verification", ctx09).diagnostics}
    assert {"IV_JOURNEY_TRACE_MISSING", "IV_JOURNEY_STATIC_SUBSTITUTION"} <= iv_codes


def test_budgets_scope_bloat_rendering_and_handoff_transparency(tmp_path: Path) -> None:
    cid = "render-jrn"
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    ir = _make_orchestrated_batch_ir(cid)
    ir["ux_deviations"] = [
        {
            "id": "UXD-001",
            "prototype_ref": "proto#upload",
            "original_ux": "1 click",
            "proposed_ux": "1 click orchestrated",
            "reason": "kept identical",
            "approved_by": "pm",
        }
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)
    ir_store.render_markdown_views(tmp_path, change_id=cid)

    design_md = (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8")
    trace_md = (tmp_path / f"changes/{cid}/traceability.md").read_text(encoding="utf-8")
    assert "## User Journeys" in design_md and "confirmImageOrder -> startImageRecognition" in design_md
    assert "## UX Deviations" in design_md and "BatchUpload.vue" in design_md
    assert "## User Journeys Traceability" in trace_md and "DRAFT_READY" in trace_md

    # Page/action budgets fail closed in validate_change_ir
    assert "IR_PAGE_BUDGET" in {
        d.code for d in ir_store.validate_change_ir(tmp_path, cid, phase="design", max_pages=1, has_frontend_ui=True)
    }
    assert "IR_UI_ACTION_BUDGET" in {
        d.code for d in ir_store.validate_change_ir(tmp_path, cid, phase="design", max_ui_actions=2, has_frontend_ui=True)
    }

    # Footprint scope bloat emits WARN when exceeding max_changed_files
    many = [f"web/src/f{i}.vue" for i in range(40)]
    fp = check_change_footprint(tmp_path, cid, changed_files=many, max_changed_files=35)
    assert any(d.code == "FOOTPRINT_SCOPE_BLOAT" for d in fp)

    # Handoff markdown surfaces UX Deviations, User Journeys, and warns on 0 component/e2e tests
    out = handoff.render_handoff_markdown(tmp_path, "08-implementation", "done", [], [], change_id=cid)
    md = out.read_text(encoding="utf-8")
    assert "## UX Deviations (Action Required)" in md
    assert "## User Journeys" in md
    assert "## Test Level Breakdown" in md
    assert "0 executed component/e2e behavioral tests" in md
