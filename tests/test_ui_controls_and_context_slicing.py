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


def test_controls_ir_validation_coarse_error_query_param_claim_and_render(tmp_path: Path) -> None:
    cid = "filter-controls"
    ch = _setup_filter_page_change(tmp_path, cid)
    ch["design_source"] = {"mode": "user-provided", "reference": "mcp://filter-controls"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # Full track: undeclared business query param (`knowledgeId`) and coarse bundled `ACT-004` both fail Stage 07
    diags = ir_store.validate_ui_actions(tmp_path, cid, track="full")
    errs_by_code = {d.code: d for d in diags if d.severity == Severity.ERROR}
    assert "IR_UI_ACTION_COARSE" in errs_by_code and "ACT-004" in errs_by_code["IR_UI_ACTION_COARSE"].message
    assert "IR_PAGE_QUERY_PARAM_UNDECLARED" in errs_by_code and "knowledgeId" in errs_by_code["IR_PAGE_QUERY_PARAM_UNDECLARED"].message

    # Standard track: both surface as WARN (never silent INFO/PASS)
    std_diags = ir_store.validate_ui_actions(tmp_path, cid, track="standard")
    assert [d for d in std_diags if d.severity == Severity.ERROR] == []
    std_warns = {d.code for d in std_diags if d.severity == Severity.WARN}
    assert {"IR_UI_ACTION_COARSE", "IR_PAGE_QUERY_PARAM_UNDECLARED"} <= std_warns

    # Claim knowledgeId in non_ui_params + unpack ACT-004 -> clean PASS on full track
    ch["pages"][0]["non_ui_params"] = ["knowledgeId"]
    ch["pages"][1]["controls"] = [{"id": "FLT-011-type", "label": "题型", "action_id": "ACT-004"}]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    assert ir_store.validate_ui_actions(tmp_path, cid, track="full") == []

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


def test_empty_controls_hard_blocks_full_wiring_and_fixed_params_avoids_widget_false_positives(tmp_path: Path) -> None:
    cid = "paper-upload-and-bank"
    init_project(tmp_path, project_name="PaperDemo", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")

    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "info": {"title": "Papers API", "version": "1.0.0"},
            "paths": {
                "/api/papers": {
                    "get": {
                        "operationId": "listMyPapers",
                        "parameters": [
                            {"name": "page", "in": "query", "schema": {"type": "integer"}},
                            {"name": "size", "in": "query", "schema": {"type": "integer"}},
                            {"name": "status", "in": "query", "schema": {"type": "string", "enum": ["TO_CORRECT", "DONE"]}},
                            {"name": "keyword", "in": "query", "schema": {"type": "string"}},
                            {"name": "paperType", "in": "query", "schema": {"type": "string"}},
                        ],
                        "responses": {
                            "200": {
                                "description": "OK",
                                "content": {
                                    "application/json": {
                                        "schema": {"type": "object", "properties": {"id": {"type": "string"}}}
                                    }
                                },
                            }
                        },
                    }
                }
            },
        },
    )

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=True)
    ch["pages"] = [
        {
            "id": "PAGE-003",
            "route": "/upload",
            "component_path": "web/src/views/UploadView.vue",
            "title": "Upload Paper",
        },
        {
            "id": "PAGE-010",
            "route": "/papers",
            "component_path": "web/src/views/PapersView.vue",
            "title": "My Papers",
        },
    ]
    ch["ui_actions"] = [
        {
            "id": "ACT-003",
            "page_id": "PAGE-003",
            "element_id": "recent-upload-init",
            "element_type": "lifecycle",
            "action_type": "init",
            "handler": "loadRecentUpload",
            "operation_id": "listMyPapers",
            "fixed_params": {"status": "TO_CORRECT"},
            "ac_ids": ["AC-001"],
        },
        {
            "id": "ACT-010-init",
            "page_id": "PAGE-010",
            "element_id": "papers-init",
            "element_type": "lifecycle",
            "action_type": "init",
            "handler": "loadPapers",
            "operation_id": "listMyPapers",
            "ac_ids": ["AC-001"],
        },
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    write_text(
        tmp_path / "web/src/views/UploadView.vue",
        "<template><div>Recent</div></template>\n<script setup lang='ts'>function loadRecentUpload() { return listMyPapers({ status: 'TO_CORRECT', page: 1, size: 1 }); }</script>\n",
    )
    write_text(
        tmp_path / "web/src/views/PapersView.vue",
        "<template><div>Papers</div></template>\n<script setup lang='ts'>const status = ''; function loadPapers() { return listMyPapers({ status }); }</script>\n",
    )

    # 1. PAGE-003 with fixed_params has ZERO false positives in Stage 07, context, or Stage 08 ui-wiring; `size` is ignored as envelope
    s07 = ir_store.validate_ui_actions(tmp_path, cid, track="full")
    s07_undeclared = [d for d in s07 if d.code == "IR_PAGE_QUERY_PARAM_UNDECLARED"]
    assert len(s07_undeclared) == 1 and "PAGE-010" in s07_undeclared[0].message
    assert "PAGE-003" not in s07_undeclared[0].message
    assert "size" not in s07_undeclared[0].message

    bundle = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid)
    p03_ctx = next(p for p in bundle["pages"] if p["id"] == "PAGE-003")
    p10_ctx = next(p for p in bundle["pages"] if p["id"] == "PAGE-010")
    assert "api_query_params" not in p03_ctx
    assert set(p10_ctx["api_query_params"]) == {"status", "keyword", "paperType"}

    # 2. Full-track ui-wiring fails (ERROR) for missing unbound params on PAGE-010 even when controls[] is empty (no INFO downgrade),
    #    warns on `status` referenced without controls[], and emits ZERO findings for PAGE-003
    r_full = run_single_gate("ui-wiring", RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="full", has_frontend_ui=True))
    assert r_full.status == GateStatus.FAIL
    assert not any("PAGE-003" in d.message for d in r_full.diagnostics)
    full_errs = [d for d in r_full.diagnostics if d.code == "UI_QUERY_PARAM_UNCONTROLLED" and d.severity == Severity.ERROR]
    full_warns = [d for d in r_full.diagnostics if d.code == "UI_QUERY_PARAM_UNCONTROLLED" and d.severity == Severity.WARN]
    assert {qp for qp in ("keyword", "paperType") if any(qp in d.message for d in full_errs)} == {"keyword", "paperType"}
    assert any("status" in d.message for d in full_warns)

    # 3. Standard-track ui-wiring emits WARN (not silent INFO/PASS) when controls[] is empty and params are missing
    r_std = run_single_gate("ui-wiring", RunContext(root=tmp_path, change_id=cid, stage_id="08-implementation", track="standard", has_frontend_ui=True))
    assert r_std.status == GateStatus.WARN
    assert any(d.code == "UI_QUERY_PARAM_UNCONTROLLED" and d.severity == Severity.WARN for d in r_std.diagnostics)

    # 4. Filter actions are forbidden from abusing fixed_params to escape Stage 07 param claims
    ch["ui_actions"].append(
        {
            "id": "ACT-010-filter",
            "page_id": "PAGE-010",
            "element_id": "filter",
            "element_type": "filter",
            "action_type": "filter",
            "handler": "applyFilter",
            "operation_id": "listMyPapers",
            "fixed_params": ["status"],
            "ac_ids": ["AC-001"],
        }
    )
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    assert any(d.code == "IR_UI_ACTION_FIELD_INVALID" and "fixed_params" in d.message for d in ir_store.validate_ui_actions(tmp_path, cid, track="full"))


def test_visual_advisory_blocks_prose_pass_when_prototype_html_has_controls_even_if_ir_controls_empty(tmp_path: Path) -> None:
    cid = "proto-html-controls"
    init_project(tmp_path, project_name="ProtoControls", track="full")
    state_store.create_change_state(tmp_path, cid, track="full")

    ch = sample_change_ir(cid, has_frontend_ui=True, has_api=False)
    ch["pages"] = [
        {
            "id": "PAGE-010",
            "route": "/questions",
            "prototype_ref": f"changes/{cid}/design/prototype/PAGE-010.html",
        },
        {
            "id": "PAGE-011",
            "route": "/public-questions",
            "prototype_ref": f"changes/{cid}/design/prototype/PAGE-011.html",
        },
    ]
    ch["ui_actions"].append(
        {
            "id": "ACT-011-init",
            "page_id": "PAGE-011",
            "element_id": "init",
            "element_type": "lifecycle",
            "action_type": "init",
            "handler": "loadPublic",
            "ac_ids": ["AC-001"],
        }
    )
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    proto_dir = tmp_path / f"changes/{cid}/design/prototype"
    write_text(proto_dir / "index.html", "<html><body><a href='PAGE-010.html'>P10</a></body></html>\n")
    # PAGE-010 uses static HTML filter controls; PAGE-011 builds its filter bar via a JS template helper
    write_text(
        proto_dir / "PAGE-010.html",
        "<html><body><select name='questionType'><option>SINGLE</option></select><input type='checkbox' name='tag'></body></html>\n",
    )
    write_text(
        proto_dir / "PAGE-011.html",
        "<html><body><div id='root'></div><script>function questionFilterBarHTML(){ return `<select name=\"difficulty\"><option>EASY</option></select><button>筛选</button>`; }</script></body></html>\n",
    )
    dag.set_design_source(
        tmp_path,
        cid,
        mode="generated",
        generator="html",
        reference=f"changes/{cid}/design/prototype/index.html",
    )

    vis_path = tmp_path / f"changes/{cid}/evidence/visual-check.json"
    ctx09 = RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="full", has_frontend_ui=True)

    # 1. Even with empty pages[].controls[], prose-only PASS or empty controls:[] is rejected for both static & JS-rendered prototypes
    write_json(
        vis_path,
        {
            "overall_verdict": "PASS",
            "checked_pages": [
                {"page_id": "PAGE-010", "verdict": "PASS", "mismatches": []},
                {"page_id": "PAGE-011", "verdict": "PASS", "controls": [], "mismatches": []},
            ],
        },
    )
    r_bad = run_single_gate("visual-advisory", ctx09)
    assert r_bad.status == GateStatus.FAIL
    inv_msgs = [d.message for d in r_bad.diagnostics if d.code == "VISUAL_CONTROL_INVENTORY_MISSING"]
    assert any("PAGE-010" in m for m in inv_msgs)
    assert any("PAGE-011" in m for m in inv_msgs)

    # 2. Providing per-control checks or DOM snapshot passes cleanly
    snap_p11 = tmp_path / f"changes/{cid}/evidence/dom-p11.json"
    write_json(snap_p11, {"controls": [{"id": "difficulty", "label": "难度"}]})
    write_json(
        vis_path,
        {
            "overall_verdict": "PASS",
            "checked_pages": [
                {
                    "page_id": "PAGE-010",
                    "verdict": "PASS",
                    "controls": [{"control_id": "questionType", "status": "PRESENT"}],
                    "mismatches": [],
                },
                {
                    "page_id": "PAGE-011",
                    "verdict": "PASS",
                    "dom_snapshot_path": f"changes/{cid}/evidence/dom-p11.json",
                    "mismatches": [],
                },
            ],
        },
    )
    assert run_single_gate("visual-advisory", ctx09).status == GateStatus.PASS


def test_control_exception_fields_validation_render_and_checklist(tmp_path: Path) -> None:
    cid = "control-exceptions"
    ch = _setup_filter_page_change(tmp_path, cid)

    # 1. Valid optional exception fields pass validation, render in Exceptions column, and emit compact interaction_checklist
    ch["pages"][0]["controls"] = [
        {
            "id": "FLT-010-type",
            "region": "filter-bar",
            "kind": "select",
            "label": "题型",
            "binds_query_param": "questionType",
            "options_enum": ["SINGLE", "MULTI", "FILL"],
            "action_id": "ACT-002",
            "dom_marker": 'data-testid="filter-type"',
            "resets": ["FLT-010-diff"],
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
            "depends_on": ["FLT-010-type"],
        },
        {
            "id": "FLT-010-kw",
            "region": "filter-bar",
            "kind": "input",
            "label": "关键词",
            "binds_query_param": "knowledgeId",
            "action_id": "ACT-002",
            "trigger": "input",
            "debounce_ms": 300,
        },
        {
            "id": "FLT-010-plain",
            "region": "filter-bar",
            "kind": "select",
            "label": "普通筛选",
            "action_id": "ACT-002",
        },
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    diags_ok = ir_store.validate_ui_actions(tmp_path, cid, track="full")
    assert not [d for d in diags_ok if d.code in ("IR_CONTROL_INVALID", "IR_CONTROL_REF")]

    ir_store.render_markdown_views(tmp_path, change_id=cid, respect_guard=False)
    design_md = (tmp_path / f"changes/{cid}/design.md").read_text(encoding="utf-8")
    assert "| Exceptions |" in design_md
    assert "resets=FLT-010-diff" in design_md
    assert "depends_on=FLT-010-type" in design_md
    assert "trigger=input; debounce=300ms" in design_md

    bundle = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, page_id="PAGE-010")
    p10 = bundle["pages"][0]
    checklist = p10.get("interaction_checklist") or []
    assert [item["id"] for item in checklist] == ["FLT-010-type", "FLT-010-diff", "FLT-010-kw"]
    assert checklist[0] == {"id": "FLT-010-type", "label": "题型", "resets": ["FLT-010-diff"]}
    assert checklist[2] == {"id": "FLT-010-kw", "label": "关键词", "trigger": "input", "debounce_ms": 300}

    # 2. When a page has no exception fields, interaction_checklist is omitted entirely
    ch["pages"][0]["controls"] = [
        {
            "id": "FLT-010-plain",
            "region": "filter-bar",
            "kind": "select",
            "label": "普通筛选",
            "action_id": "ACT-002",
        }
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    bundle_plain = ctx_engine.build_stage_context(tmp_path, "08", change_id=cid, page_id="PAGE-010")
    assert "interaction_checklist" not in bundle_plain["pages"][0]

    # 3. Invalid trigger, debounce_ms (negative/bool), self-ref, and unknown same-page control ref fail validation
    ch["pages"][1]["controls"] = [
        {"id": "FLT-011-other", "label": "其他页控件", "action_id": "ACT-004"}
    ]
    ch["pages"][0]["controls"] = [
        {
            "id": "FLT-010-bad1",
            "label": "坏触发",
            "trigger": "mouseover",
            "debounce_ms": -10,
            "resets": ["FLT-010-bad1", "FLT-011-other"],
        },
        {
            "id": "FLT-010-bad2",
            "label": "坏防抖",
            "debounce_ms": True,
            "depends_on": ["FLT-MISSING"],
        },
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)
    diags_bad = ir_store.validate_ui_actions(tmp_path, cid, track="full")
    msgs = [d.message for d in diags_bad if d.code in ("IR_CONTROL_INVALID", "IR_CONTROL_REF")]
    assert any("field 'trigger'" in m for m in msgs)
    assert any("FLT-010-bad1" in m and "debounce_ms" in m for m in msgs)
    assert any("FLT-010-bad2" in m and "debounce_ms" in m for m in msgs)
    assert any("cannot reference itself" in m for m in msgs)
    assert any("FLT-011-other" in m for m in msgs)
    assert any("FLT-MISSING" in m for m in msgs)
