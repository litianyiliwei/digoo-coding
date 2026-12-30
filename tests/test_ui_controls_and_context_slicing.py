"""Tests for structured page controls[], context slicing, template control wiring, and DOM snapshot diff."""
from __future__ import annotations

from pathlib import Path

from conftest import sample_change_ir, write_json, write_text
from digoo.cli.init_cmd import init_project
from digoo.domain import GateStatus, RunContext, Severity
from digoo.engine import context as ctx_engine
from digoo.engine import dag
from digoo.gates.registry import run_single_gate
from digoo.storage import ir_store, state_store


def _setup_filter_page_change(tmp_path: Path, cid: str = "filter-controls") -> dict:
    init_project(tmp_path, project_name="ControlsDemo", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")

    oa = {
        "openapi": "3.0.3",
        "info": {"title": "Questions API", "version": "1.0.0"},
        "paths": {
            "/api/questions": {
                "get": {
                    "operationId": "listQuestions",
                    "parameters": [
                        {"name": "page", "in": "query", "schema": {"type": "integer"}},
                        {
                            "name": "questionType",
                            "in": "query",
                            "style": "form",
                            "explode": True,
                            "schema": {
                                "type": "array",
                                "items": {"type": "string", "enum": ["SINGLE", "MULTI", "FILL"]},
                            },
                        },
                        {
                            "name": "difficulty",
                            "in": "query",
                            "schema": {"type": "string", "enum": ["EASY", "HARD"]},
                        },
                        {"name": "knowledgeId", "in": "query", "schema": {"type": "string"}},
                    ],
                    "responses": {
                        "200": {
                            "description": "OK",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "id": {"type": "string"},
                                            "stem": {"type": "string"},
                                        },
                                    }
                                }
                            },
                        }
                    },
                }
            }
        },
    }
    write_json(tmp_path / f"changes/{cid}/api/openapi.json", oa)

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["pages"] = [
        {
            "id": "PAGE-010",
            "route": "/questions",
            "component_path": "web/src/views/QuestionsView.vue",
            "title": "Questions",
            "prototype_ref": f"changes/{cid}/design/prototype/PAGE-010.html",
            "layout_regions": ["header", "filter-bar", "table"],
            "states": ["default", "loading", "empty"],
            "non_ui_params": [],
            "controls": [
                {
                    "id": "FLT-010-type",
                    "region": "filter-bar",
                    "kind": "pill",
                    "label": "题型",
                    "binds_query_param": "questionType",
                    "options_enum": ["SINGLE", "MULTI", "FILL"],
                    "action_id": "ACT-002",
                    "dom_marker": 'data-testid="filter-type"',
                },
                {
                    "id": "FLT-010-diff",
                    "region": "filter-bar",
                    "kind": "select",
                    "label": "难度",
                    "binds_query_param": "difficulty",
                    "options_enum": ["EASY", "HARD"],
                    "action_id": "ACT-002",
                    "dom_marker": 'data-testid="filter-diff"',
                },
            ],
        },
        {
            "id": "PAGE-011",
            "route": "/public-questions",
            "component_path": "web/src/views/PublicQuestionsView.vue",
            "title": "Public Questions",
            "prototype_ref": f"changes/{cid}/design/prototype/PAGE-011.html",
            "layout_regions": ["header", "filter-bar", "table"],
            "states": ["default"],
        },
    ]
    ch["ui_actions"] = [
        {
            "id": "ACT-001",
            "page_id": "PAGE-010",
            "element_id": "init",
            "element_type": "lifecycle",
            "action_type": "init",
            "handler": "loadQuestions",
            "operation_id": "listQuestions",
            "ac_ids": ["AC-001"],
        },
        {
            "id": "ACT-002",
            "page_id": "PAGE-010",
            "element_id": "filter-bar",
            "label": "题型/难度/知识点/更多筛选",
            "element_type": "filter",
            "action_type": "filter",
            "handler": "handleFilterToggle",
            "operation_id": "listQuestions",
            "ac_ids": ["AC-001"],
        },
        {
            "id": "ACT-003",
            "page_id": "PAGE-011",
            "element_id": "init",
            "element_type": "lifecycle",
            "action_type": "init",
            "handler": "loadPublic",
            "ac_ids": ["AC-001"],
        },
        {
            "id": "ACT-004",
            "page_id": "PAGE-011",
            "element_id": "filter-bar",
            "label": "题型/难度/知识点/更多筛选",
            "element_type": "filter",
            "action_type": "filter",
            "handler": "handlePublicFilter",
            "ac_ids": ["AC-001"],
        },
    ]
    ch["user_journeys"] = [
        {
            "id": "JRN-010",
            "critical": True,
            "entry_page": "PAGE-010",
            "steps": [{"page_id": "PAGE-010", "trigger_action_id": "ACT-002"}],
            "expected_terminal_state": "filtered",
            "verified_by_tc_ids": ["TC-001"],
        }
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    proto_dir = tmp_path / f"changes/{cid}/design/prototype"
    write_text(proto_dir / "index.html", "<html><body>Index</body></html>\n")
    write_text(proto_dir / "PAGE-010.html", "<html><body>Page 10</body></html>\n")
    write_text(proto_dir / "PAGE-011.html", "<html><body>Page 11</body></html>\n")
    dag.set_design_source(
        tmp_path,
        cid,
        mode="generated",
        generator="html",
        reference=f"changes/{cid}/design/prototype/index.html",
    )
    return ch


def test_controls_ir_validation_coarse_warning_and_render(tmp_path: Path) -> None:
    cid = "filter-controls"
    ch = _setup_filter_page_change(tmp_path, cid)
    ch["design_source"] = {"mode": "user-provided", "reference": "mcp://filter-controls"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    diags = ir_store.validate_ui_actions(tmp_path, cid)
    # No errors for PAGE-010 controls; ACT-002 is unpacked into controls[] so only ACT-004 triggers coarse WARN
    assert [d for d in diags if d.severity == Severity.ERROR] == []
    coarse = [d for d in diags if d.code == "IR_UI_ACTION_COARSE"]
    assert len(coarse) == 1 and "ACT-004" in coarse[0].message

    # Invalid/duplicate control entries fail cleanly
    ch["pages"][0]["controls"].append({"id": "FLT-010-type", "label": "Dup", "action_id": "ACT-999"})
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    codes = {d.code for d in ir_store.validate_ui_actions(tmp_path, cid)}
    assert {"IR_CONTROL_DUP", "IR_CONTROL_ACTION_REF"} <= codes

    # design.md renders Page Controls Inventory
    ch["pages"][0]["controls"].pop()
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    ir_store.render_markdown_views(tmp_path, change_id=cid, respect_guard=False)
    design_md = (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8")
    assert "### Page Controls Inventory" in design_md
    assert "FLT-010-type" in design_md and "questionType" in design_md


def test_context_slicing_includes_controls_query_params_and_warns_monolith(tmp_path: Path) -> None:
    cid = "filter-controls"
    _setup_filter_page_change(tmp_path, cid)

    # Full Stage 08 context includes controls[] and OpenAPI api_query_params
    bundle = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    p10 = next(p for p in bundle["pages"] if p["id"] == "PAGE-010")
    assert len(p10["controls"]) == 2
    assert set(p10["api_query_params"]) == {"questionType", "difficulty", "knowledgeId"}
    assert p10["api_query_params"]["questionType"]["items_enum"] == ["SINGLE", "MULTI", "FILL"]
    assert p10["api_query_params"]["questionType"]["style"] == "form"
    assert p10["api_query_params"]["questionType"]["explode"] is True
    txt = ctx_engine.format_stage_context_text(bundle)
    assert "UI_INVENTORY controls=2 api_query_params=3" in txt
    assert "CONTROLS[PAGE-010]:" in txt
    assert "QUERY_PARAMS[PAGE-010]:" in txt

    # Journey/page slicing excludes unrelated PAGE-011 HTML slice and index.html monolith
    scoped = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, journey_id="JRN-010")
    assert [p["id"] for p in scoped["pages"]] == ["PAGE-010"]
    assert {a["id"] for a in scoped["scoped_ui_actions"]} == {"ACT-001", "ACT-002"}
    scoped_paths = {i["path"] for i in scoped["inputs"]}
    assert f"changes/{cid}/design/prototype/PAGE-010.html" in scoped_paths
    assert f"changes/{cid}/design/prototype/PAGE-011.html" not in scoped_paths
    assert f"changes/{cid}/design/prototype/index.html" not in scoped_paths

    # Oversized single-file prototype triggers context_warnings AND Stage 06 PROTO_MONOLITH_TOO_LARGE
    big_proto = tmp_path / f"changes/{cid}/design/prototype.html"
    write_text(big_proto, "<div>" + ("x" * 32_000) + "</div>\n")
    write_text(
        tmp_path / f"changes/{cid}/design/ui-audit.md",
        "# UI Audit\n\n- PAGE-010\n- PAGE-011\n\n## Requirements-UI Consistency Check\nOK\n",
    )
    ch = ir_store._load_json_dict(ir_store.change_ir_path(tmp_path, cid))
    ch["pages"][0]["prototype_ref"] = f"changes/{cid}/design/prototype.html#p10"
    ch["pages"][1]["prototype_ref"] = f"changes/{cid}/design/prototype.html#p11"
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    dag.set_design_source(tmp_path, cid, mode="generated", generator="html", reference=f"changes/{cid}/design/prototype.html")

    b_big = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    assert any("large" in w for w in b_big.get("context_warnings") or [])
    r06 = run_single_gate(
        "ui-design-audit",
        RunContext(root=tmp_path, change_id=cid, stage_id="06-ui-review", track="full", has_frontend_ui=True),
    )
    assert "PROTO_MONOLITH_TOO_LARGE" in {d.code for d in r06.diagnostics}


def test_ui_wiring_catches_missing_control_marker_param_enum_and_uncontrolled_query_param(tmp_path: Path) -> None:
    cid = "filter-controls"
    ch = _setup_filter_page_change(tmp_path, cid)
    ch["design_source"] = {"mode": "user-provided", "reference": "mcp://filter-controls"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # API wrapper declares all params, but Vue component drops difficulty, FILL, and filter-type marker
    write_text(
        tmp_path / "web/src/api/questions.ts",
        "export function listQuestions(params: { questionType?: string[]; difficulty?: string; knowledgeId?: string }) { return params; }\n",
    )
    write_text(
        tmp_path / "web/src/views/QuestionsView.vue",
        """<template>
  <div>
    <button @click="handleFilterToggle">SINGLE MULTI</button>
  </div>
</template>
<script setup lang="ts">
import { listQuestions } from '../api/questions'
const questionType = ['SINGLE', 'MULTI']
function loadQuestions() { return listQuestions({ questionType }) }
function handleFilterToggle() { return listQuestions({ questionType }) }
</script>
""",
    )
    write_text(
        tmp_path / "web/src/views/PublicQuestionsView.vue",
        """<template><button @click="handlePublicFilter">Filter</button></template>
<script setup lang="ts">
function loadPublic() {}
function handlePublicFilter() {}
</script>
""",
    )

    ctx08 = RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="full", has_frontend_ui=True)
    res_bad = run_single_gate("ui-wiring", ctx08)
    assert res_bad.status == GateStatus.FAIL
    codes = {d.code for d in res_bad.diagnostics}
    assert "UI_CONTROL_MARKER_MISSING" in codes
    assert "UI_CONTROL_PARAM_UNBOUND" in codes
    assert "UI_CONTROL_ENUM_MISSING" in codes
    assert "UI_QUERY_PARAM_UNCONTROLLED" in codes

    # Fix component + explicitly declare knowledgeId in non_ui_params -> PASS
    ch["pages"][0]["non_ui_params"] = ["knowledgeId"]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_text(
        tmp_path / "web/src/views/QuestionsView.vue",
        """<template>
  <div>
    <button data-testid="filter-type" @click="handleFilterToggle">SINGLE MULTI FILL</button>
    <select data-testid="filter-diff" v-model="difficulty">
      <option value="EASY">Easy</option>
      <option value="HARD">Hard</option>
    </select>
  </div>
</template>
<script setup lang="ts">
import { listQuestions } from '../api/questions'
const questionType = ['SINGLE', 'MULTI', 'FILL']
const difficulty = ''
function loadQuestions() { return listQuestions({ questionType, difficulty }) }
function handleFilterToggle() { return listQuestions({ questionType, difficulty }) }
</script>
""",
    )
    res_ok = run_single_gate("ui-wiring", ctx08)
    assert res_ok.status == GateStatus.PASS


def test_visual_advisory_requires_control_inventory_and_diffs_dom_snapshots(tmp_path: Path) -> None:
    cid = "filter-controls"
    ch = _setup_filter_page_change(tmp_path, cid)
    ch["design_source"] = {"mode": "user-provided", "reference": "mcp://filter-controls"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    vis_path = tmp_path / f"changes/{cid}/evidence/visual-check.json"
    ctx09 = RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="full", has_frontend_ui=True)

    # 1. Full track rejects prose-only PASS when IR declares pages[].controls[]
    write_json(
        vis_path,
        {
            "overall_verdict": "PASS",
            "checked_pages": [
                {"page_id": "PAGE-010", "verdict": "PASS", "mismatches": []},
                {"page_id": "PAGE-011", "verdict": "PASS", "mismatches": []},
            ],
        },
    )
    r_no_inv = run_single_gate("visual-advisory", ctx09)
    assert r_no_inv.status == GateStatus.FAIL
    assert "VISUAL_CONTROL_INVENTORY_MISSING" in {d.code for d in r_no_inv.diagnostics}

    # 2. Deterministic DOM snapshot diff catches missing control, hidden control, and missing dropdown option
    proto_snap = tmp_path / f"changes/{cid}/evidence/dom-snapshot-proto-PAGE-010.json"
    app_snap = tmp_path / f"changes/{cid}/evidence/dom-snapshot-app-PAGE-010.json"
    write_json(
        proto_snap,
        {
            "controls": [
                {"id": "FLT-010-type", "label": "题型", "options": ["SINGLE", "MULTI", "FILL"]},
                {"id": "FLT-010-diff", "label": "难度", "options": ["EASY", "HARD"]},
                {"id": "FLT-010-source", "label": "来源"},
            ]
        },
    )
    write_json(
        app_snap,
        {
            "controls": [
                {"id": "FLT-010-type", "label": "题型", "options": ["SINGLE", "MULTI"]},
                {"id": "FLT-010-diff", "label": "难度", "visible": False, "options": ["EASY", "HARD"]},
            ]
        },
    )
    write_json(
        vis_path,
        {
            "overall_verdict": "PASS",
            "checked_pages": [
                {
                    "page_id": "PAGE-010",
                    "verdict": "PASS",
                    "prototype_dom_snapshot_path": f"changes/{cid}/evidence/dom-snapshot-proto-PAGE-010.json",
                    "dom_snapshot_path": f"changes/{cid}/evidence/dom-snapshot-app-PAGE-010.json",
                    "mismatches": [],
                },
                {"page_id": "PAGE-011", "verdict": "PASS", "mismatches": []},
            ],
        },
    )
    r_diff = run_single_gate("visual-advisory", ctx09)
    assert r_diff.status == GateStatus.FAIL
    diff_codes = {d.code for d in r_diff.diagnostics}
    assert "VISUAL_DOM_CONTROL_MISSING" in diff_codes
    assert "VISUAL_DOM_OPTIONS_MISSING" in diff_codes

    # 3. Matching snapshots + approved ux_deviation for FLT-010-source -> PASS
    ch["ux_deviations"] = [
        {
            "id": "UXD-001",
            "control_id": "FLT-010-source",
            "prototype_ref": "PAGE-010#source",
            "original_ux": "Source filter",
            "proposed_ux": "Deferred to next milestone",
            "reason": "Product approved",
            "approved_by": "pm@demo",
        }
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    write_json(
        app_snap,
        {
            "controls": [
                {"id": "FLT-010-type", "label": "题型", "options": ["SINGLE", "MULTI", "FILL"]},
                {"id": "FLT-010-diff", "label": "难度", "options": ["EASY", "HARD"]},
            ]
        },
    )
    assert run_single_gate("visual-advisory", ctx09).status == GateStatus.PASS
