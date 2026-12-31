"""Tests for in-process GateRunner, OpenAPI schema, UI/Backend wiring, field consistency, and footprint."""
from __future__ import annotations

from pathlib import Path

from conftest import sample_change_ir, write_json, write_text
from digoo.analyzers.footprint import check_change_footprint, check_slice_overlap
from digoo.analyzers.openapi import validate_openapi_contract
from digoo.analyzers.wiring import BackendWiringAnalyzer, FieldConsistencyAnalyzer, UIWiringAnalyzer
from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext
from digoo.gates import run_stage_gates
from digoo.storage import ir_store, state_store


def test_in_process_gate_runner_never_executes_business_repo_scripts(tmp_path: Path) -> None:
    """v4 security invariant: malicious root/scripts/* can NEVER bypass bundled gates."""
    init_project(tmp_path, project_name="SafeRepo", track="full")
    # Create a forged local script that would exit 0 if executed
    write_text(tmp_path / "scripts/check-toolchain.py", "import sys; sys.exit(0)\n")
    # Leave toolchain-report.md missing -> bundled gate MUST still fail!
    ctx = RunContext(root=tmp_path, stage_id="01-bootstrap")
    reports = run_stage_gates(ctx)
    by_id = {r.gate_id: r for r in reports}
    assert by_id["project-layout"].status == GateStatus.PASS
    assert by_id["toolchain"].status == GateStatus.FAIL


def test_openapi_schema_gate_rejects_untyped_objects_and_accepts_typed(tmp_path: Path) -> None:
    bad_spec = tmp_path / "bad.json"
    write_json(
        bad_spec,
        {
            "openapi": "3.0.3",
            "paths": {
                "/orders": {
                    "get": {
                        "operationId": "listOrders",
                        "responses": {
                            "200": {
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {"code": {"type": "integer"}, "data": {"type": "object"}},
                                        }
                                    }
                                }
                            }
                        },
                    }
                }
            },
        },
    )
    diags, _ = validate_openapi_contract(bad_spec)
    assert any(d.code == "OPENAPI_UNTYPED_RESPONSE" for d in diags)

    good_spec = tmp_path / "good.json"
    write_json(
        good_spec,
        {
            "openapi": "3.0.3",
            "paths": {
                "/orders": {
                    "post": {
                        "operationId": "createOrder",
                        "requestBody": {
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "cropName": {"type": "string"},
                                            "memo": {"type": "string"},
                                        },
                                    }
                                }
                            }
                        },
                        "responses": {
                            "200": {
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {
                                                "code": {"type": "integer"},
                                                "data": {
                                                    "type": "object",
                                                    "properties": {
                                                        "cropName": {"type": "string"},
                                                        "memo": {"type": "string"},
                                                    },
                                                },
                                            },
                                        }
                                    }
                                }
                            }
                        },
                    }
                }
            },
        },
    )
    diags_ok, ops = validate_openapi_contract(good_spec)
    assert diags_ok == []
    assert ops["createOrder"]["response"] == {"cropName", "memo"}


def test_ui_backend_and_field_consistency_analyzers(tmp_path: Path) -> None:
    cid = "order-crud"
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid))
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "paths": {
                "/orders": {
                    "post": {
                        "operationId": "createOrder",
                        "responses": {
                            "200": {
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {
                                                "cropName": {"type": "string"},
                                                "memo": {"type": "string"},
                                            },
                                        }
                                    }
                                }
                            }
                        },
                    }
                }
            },
        },
    )

    # Potemkin frontend triggers empty handler, fake toast, missing handler, dropped fields
    write_text(
        tmp_path / "web/src/OrderPage.vue",
        '<template><button @click="() => {}">Save</button></template>\n'
        '<script setup>ElMessage.success("暂未实现");</script>\n',
    )
    ctx = RunContext(root=tmp_path, change_id=cid)
    ui_codes = {d.code for d in UIWiringAnalyzer().analyze(ctx)}
    assert {"UI_EMPTY_HANDLER", "UI_FAKE_TOAST", "UI_HANDLER_MISSING", "UI_FIELD_DROPPED"} <= ui_codes

    # Bad backend triggers hardcoded literal, untyped Map, entity exposure
    write_text(
        tmp_path / "backend/OrderController.java",
        'public class OrderController {\n'
        '  @PostMapping("/orders") public OrderEntity create(@RequestBody OrderEntity req) {\n'
        '    Map<String, Object> view = new HashMap<>();\n'
        '    view.put("memo", "");\n'
        '    view.put("cropName", "corn"); // @wiring-constant: default seed\n'
        '    return req;\n'
        '  }\n'
        '  public Map<String, Object> buildView() { return null; }\n'
        '}\n',
    )
    be_diags = BackendWiringAnalyzer().analyze(ctx)
    be_codes = {d.code for d in be_diags}
    assert {"BACKEND_HARDCODED_RESPONSE", "BACKEND_UNTYPED_MAP", "BACKEND_ENTITY_EXPOSURE"} <= be_codes
    # Waived cropName must NOT be flagged
    assert not any("cropName" in d.message for d in be_diags)

    # Field consistency catches missing SQL column
    write_text(tmp_path / "db/001_orders.sql", "CREATE TABLE orders (id BIGINT, crop_name VARCHAR(64));\n")
    fc_codes = {d.code for d in FieldConsistencyAnalyzer(mode="code").analyze(ctx)}
    assert "FIELD_SQL_COLUMN_MISSING" in fc_codes


def test_footprint_and_cross_change_slice_overlap(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="SliceDemo", track="micro")
    state_store.create_change_state(tmp_path, "chg-a", track="micro")
    state_store.create_change_state(tmp_path, "chg-b", track="micro")

    ir_a = sample_change_ir("chg-a", has_frontend_ui=False)
    ir_a["slice"] = {"owned": ["src/orders/**"], "integration": ["src/shared/router.ts"]}
    ir_b = sample_change_ir("chg-b", has_frontend_ui=False)
    ir_b["slice"] = {"owned": ["src/orders/billing/**"], "integration": []}
    write_json(ir_store.change_ir_path(tmp_path, "chg-a"), ir_a)
    write_json(ir_store.change_ir_path(tmp_path, "chg-b"), ir_b)

    # Out-of-slice file blocked, in-slice file allowed
    fp_bad = check_change_footprint(tmp_path, "chg-a", changed_files=["src/orders/a.py", "src/payments/x.py"])
    assert len(fp_bad) == 1 and fp_bad[0].code == "FOOTPRINT_OUT_OF_SLICE"

    # Reviewer-approved footprint-delta.json authorizes utility edit
    write_json(tmp_path / "changes/chg-a/evidence/footprint-delta.json", {"approved_paths": ["src/payments/x.py"]})
    assert check_change_footprint(tmp_path, "chg-a", changed_files=["src/orders/a.py", "src/payments/x.py"]) == []

    # Overlapping slices across active Changes detected
    overlaps = check_slice_overlap(tmp_path)
    assert len(overlaps) == 1 and overlaps[0].code == "SLICE_OVERLAP"


def test_ui_empty_handler_covers_extended_events(tmp_path: Path) -> None:
    cid = "ext-events"
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid))
    ctx = RunContext(root=tmp_path, change_id=cid)

    # Vue extended events with empty inline handlers are flagged
    write_text(
        tmp_path / "web/src/Filter.vue",
        "<template>\n"
        '  <input @input="() => {}" @blur="() => {}" @keydown="() => {}" />\n'
        '  <el-select @update:modelValue="() => {}" @clear="() => {}" />\n'
        '  <el-select @update:model-value="() => {}" />\n'
        "</template>\n"
        "<script setup></script>\n",
    )
    vue_empty = [d for d in UIWiringAnalyzer().analyze(ctx) if d.code == "UI_EMPTY_HANDLER"]
    assert len(vue_empty) == 6

    # JSX extended events: empty is flagged, non-empty is not
    (tmp_path / "web/src/Filter.vue").unlink()
    write_text(
        tmp_path / "web/src/Filter.tsx",
        "export function Filter() {\n"
        "  return (\n"
        "    <div>\n"
        "      <input onKeyDown={() => {}} onChange={(e) => handleChange(e)} />\n"
        "      <select onBlur={() => { validate(); }} />\n"
        "    </div>\n"
        "  );\n"
        "}\n",
    )
    tsx_empty = [d for d in UIWiringAnalyzer().analyze(ctx) if d.code == "UI_EMPTY_HANDLER"]
    assert len(tsx_empty) == 1
