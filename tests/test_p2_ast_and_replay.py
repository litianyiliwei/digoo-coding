"""P2 tests: pluggable AST backend (stdlib + tree-sitter CST adapter), Playwright attachment parsing,
browser replay evidence (`interactive_checks[]`), and doctor AST capability reporting.
"""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from conftest import write_json, write_text
from digoo.analyzers.ast_backend import (
    StdlibAstBackend,
    TreeSitterAstBackend,
    ast_capabilities,
    get_ast_backend,
)
from digoo.analyzers.wiring import UIWiringAnalyzer
from digoo.cli import doctor as doctor_mod
from digoo.domain import GateStatus, RunContext
from digoo.engine import handoff
from digoo.gates import run_single_gate
from digoo.gates.verify import receipt_path, run_quality_gates_config
from digoo.storage import ir_store


@dataclass
class _FakeNode:
    type: str
    start_byte: int
    end_byte: int
    children: tuple[_FakeNode, ...] = ()
    fields: dict[str, _FakeNode] | None = None
    start_point: tuple[int, int] = (0, 0)

    def child_by_field_name(self, name: str) -> _FakeNode | None:
        return (self.fields or {}).get(name)


class _FakeTree:
    def __init__(self, root_node: _FakeNode) -> None:
        self.root_node = root_node


class _FakeParser:
    def __init__(self, root_node: _FakeNode) -> None:
        self._root = root_node

    def parse(self, raw: bytes) -> _FakeTree:
        return _FakeTree(self._root)


class _FakeTsMod:
    def __init__(self, root_node: _FakeNode) -> None:
        self._root = root_node

    def Parser(self, lang: Any = None) -> _FakeParser:
        return _FakeParser(self._root)


def test_stdlib_ast_ignores_string_literals_for_calls_and_navigation(tmp_path: Path) -> None:
    caps = ast_capabilities()
    assert caps["active_backend"] in ("stdlib", "tree-sitter")
    assert isinstance(get_ast_backend("stdlib"), StdlibAstBackend)

    cid = "str-immune"
    write_json(
        ir_store.change_ir_path(tmp_path, cid),
        {
            "change_id": cid,
            "has_frontend_ui": True,
            "pages": [{"id": "PAGE-001", "component_path": "web/src/Upload.vue"}],
            "ui_actions": [
                {
                    "id": "UA-001",
                    "page_id": "PAGE-001",
                    "element_type": "lifecycle",
                    "handler": "init",
                },
                {
                    "id": "UA-002",
                    "page_id": "PAGE-001",
                    "element_type": "button",
                    "handler": "submitAll",
                    "operation_sequence": ["confirmImageOrder", "startImageRecognition"],
                },
            ],
            "slice": {"owned": ["web/src/**"], "integration": []},
        },
    )

    # Putting startImageRecognition inside a string literal must NOT count as calling it!
    write_text(
        tmp_path / "web/src/Upload.vue",
        "<template>\n"
        "  <button @click='submitAll'>Go</button>\n"
        "  <button v-if='batch' @click='noop'>View</button>\n"
        "</template>\n"
        "<script setup>\n"
        "const init = () => {};\n"
        "async function submitAll() {\n"
        "  await confirmImageOrder();\n"
        "  console.log('startImageRecognition() not really called');\n"
        "  batch.value = { ok: true };\n"
        "  console.log('router.push(\"/fake\") not real navigation');\n"
        "}\n"
        "const noop = () => {};\n"
        "</script>\n",
    )
    diags = UIWiringAnalyzer(ast_backend=StdlibAstBackend()).analyze(RunContext(root=tmp_path, change_id=cid))
    codes = {d.code for d in diags}
    assert "UI_ORCHESTRATION_STEP_MISSING" in codes
    assert "UI_UNREACHABLE_AFTER_NAV" not in codes


def test_tree_sitter_ast_backend_traverses_cst_accurately() -> None:
    src = (
        "const submit = async () => { confirmOrder(); startRecog(); };\n"
        "{batch && <button onClick={submit}>Go</button>}"
    )

    def span(sub: str) -> tuple[int, int]:
        i = src.index(sub)
        return i, i + len(sub)

    c1_fn = _FakeNode("identifier", *span("confirmOrder"))
    c1 = _FakeNode("call_expression", *span("confirmOrder()"), fields={"function": c1_fn})
    c2_fn = _FakeNode("identifier", *span("startRecog"))
    c2 = _FakeNode("call_expression", *span("startRecog()"), fields={"function": c2_fn})
    body = _FakeNode("statement_block", *span("{ confirmOrder(); startRecog(); }"), children=(c1, c2))
    arrow = _FakeNode("arrow_function", *span("async () => { confirmOrder(); startRecog(); }"), fields={"body": body})
    decl_name = _FakeNode("identifier", *span("submit"))
    declarator = _FakeNode("variable_declarator", *span("submit = async () => { confirmOrder(); startRecog(); }"), fields={"name": decl_name, "value": arrow})

    jsx_attr = _FakeNode(
        "jsx_attribute",
        *span("onClick={submit}"),
        children=(
            _FakeNode("property_identifier", *span("onClick")),
            _FakeNode("jsx_expression_container", *span("{submit}")),
        ),
    )
    cond_left = _FakeNode("identifier", *span("batch"))
    cond_right = _FakeNode("jsx_element", *span("<button onClick={submit}>Go</button>"), children=(jsx_attr,))
    cond = _FakeNode(
        "binary_expression",
        *span("batch && <button onClick={submit}>Go</button>"),
        children=(cond_left, cond_right),
        fields={"left": cond_left, "right": cond_right},
        start_point=(1, 1),
    )
    root = _FakeNode("program", 0, len(src), children=(declarator, cond))
    backend = TreeSitterAstBackend(ts_mod=_FakeTsMod(root), languages={".tsx": object()})

    funcs = backend.parse_functions(src, suffix=".tsx")
    assert len(funcs) == 1 and funcs[0].name == "submit"
    assert [name for name, _ in funcs[0].calls] == ["confirmOrder", "startRecog"]
    assert "submit" in backend.extract_jsx_event_handlers(src, suffix=".tsx")
    guarded = backend.extract_jsx_guarded_controls(src, suffix=".tsx")
    assert len(guarded) == 1 and guarded[0].var == "batch" and guarded[0].line == 2


def test_playwright_attachments_parsing_and_browser_replay_gate(tmp_path: Path) -> None:
    cid = "replay-e2e"
    write_json(
        ir_store.change_ir_path(tmp_path, cid),
        {
            "change_id": cid,
            "has_frontend_ui": True,
            "design_source": {"mode": "user-provided", "reference": "mcp://replay-ui"},
            "browser_replay_required": True,
            "pages": [{"id": "PAGE-001", "route": "/upload"}],
            "ui_actions": [
                {"id": "UA-001", "page_id": "PAGE-001", "element_type": "lifecycle", "handler": "init"},
                {
                    "id": "UA-021",
                    "page_id": "PAGE-001",
                    "element_type": "button",
                    "handler": "confirmAndStart",
                    "operation_sequence": ["confirmImageOrder", "startImageRecognition"],
                },
            ],
            "user_journeys": [
                {
                    "id": "JRN-001",
                    "title": "Upload confirm and start",
                    "critical": True,
                    "entry_page": "PAGE-001",
                    "steps": [
                        {
                            "step": 1,
                            "page_id": "PAGE-001",
                            "trigger_action_id": "UA-021",
                            "expected_api_calls": ["confirmImageOrder", "startImageRecognition"],
                        }
                    ],
                    "expected_terminal_state": "DRAFT_READY",
                    "verified_by_tc_ids": ["TC-046"],
                }
            ],
            "test_cases": [
                {"id": "TC-046", "ac_ids": ["AC-001"], "level": "e2e", "polarity": "positive", "summary": "replay"}
            ],
        },
    )

    # 1. Playwright JSON report with attachments parsed cleanly by verify.py
    pw_script = (
        "import json, pathlib; "
        "pathlib.Path('pw.json').write_text(json.dumps({"
        "'stats': {'expected': 1, 'unexpected': 0, 'skipped': 0}, "
        "'suites': [{'specs': [{'title': 'TC-046 replay', 'tests': [{'results': [{'attachments': ["
        "{'name': 'trace', 'contentType': 'application/zip', 'path': 'artifacts/trace.zip'}"
        "]}]}]}]}]"
        "}))"
    )
    write_json(
        tmp_path / "docs/architecture/quality-gates.json",
        {
            "browser_replay_required": True,
            "stacks": [
                {
                    "id": "web",
                    "kind": "frontend",
                    "path": ".",
                    "e2e_cmd": f"{sys.executable} -c \"{pw_script}\"",
                    "e2e_report_path": "pw.json",
                }
            ],
        },
    )
    assert run_quality_gates_config(tmp_path, change_id=cid, stage_id="09-independent-verify", has_frontend_ui=True, track="full") == []
    rec = json.loads(receipt_path(tmp_path, cid, "09-independent-verify").read_text(encoding="utf-8"))
    assert rec["commands"][0]["report"]["attachments"][0]["path"] == "artifacts/trace.zip"

    # 2. Missing interactive_checks when browser_replay_required=true -> FAIL
    vis_path = tmp_path / f"changes/{cid}/evidence/visual-check.json"
    ctx09 = RunContext(root=tmp_path, change_id=cid, stage_id="09-independent-verify", track="full", has_frontend_ui=True)
    write_json(
        vis_path,
        {"overall_verdict": "PASS", "checked_pages": [{"page_id": "PAGE-001", "verdict": "PASS", "mismatches": []}]},
    )
    assert "VISUAL_REPLAY_MISSING" in {d.code for d in run_single_gate("visual-advisory", ctx09).diagnostics}

    # 3. Wrong API order, missing state, missing artifact, failed verdict all caught
    write_json(
        vis_path,
        {
            "overall_verdict": "PASS",
            "checked_pages": [{"page_id": "PAGE-001", "verdict": "PASS", "mismatches": []}],
            "interactive_checks": [
                {
                    "journey_id": "JRN-001",
                    "page_id": "PAGE-001",
                    "observed_dom_state": "WAITING",
                    "network_calls": ["startImageRecognition", "confirmImageOrder"],
                    "trace_path": "artifacts/missing.zip",
                    "verdict": "FAIL",
                }
            ],
        },
    )
    bad_codes = {d.code for d in run_single_gate("visual-advisory", ctx09).diagnostics}
    assert {
        "VISUAL_REPLAY_FAILED",
        "VISUAL_REPLAY_ARTIFACT_MISSING",
        "VISUAL_REPLAY_STATE_MISMATCH",
        "VISUAL_REPLAY_API_MISMATCH",
    } <= bad_codes

    # 4. Valid replay evidence + real artifact passes & renders in handoff.md
    write_text(tmp_path / "artifacts/trace.zip", "zip-bytes")
    write_json(
        vis_path,
        {
            "overall_verdict": "PASS",
            "checked_pages": [{"page_id": "PAGE-001", "verdict": "PASS", "mismatches": []}],
            "interactive_checks": [
                {
                    "journey_id": "JRN-001",
                    "page_id": "PAGE-001",
                    "final_url": "/batches/42",
                    "observed_dom_state": "status=DRAFT_READY",
                    "network_calls": ["confirmImageOrder", "startImageRecognition"],
                    "trace_path": "artifacts/trace.zip",
                    "verdict": "PASS",
                }
            ],
        },
    )
    assert run_single_gate("visual-advisory", ctx09).status == GateStatus.PASS
    md_path = handoff.render_handoff_markdown(tmp_path, "09-independent-verify", "ok", [], [], change_id=cid)
    md_text = md_path.read_text(encoding="utf-8")
    assert "## Browser Replay Verification" in md_text
    assert "confirmImageOrder -> startImageRecognition" in md_text
    assert "artifacts/trace.zip" in md_text

    # 5. Doctor surfaces AST backend & grammar availability
    doc = doctor_mod.run_doctor(tmp_path)
    runtime = next(c for c in doc["checks"] if c["id"] == "runtime")
    assert "analyzer_backend=" in runtime["detail"]
    assert "typescript=" in runtime["detail"]
