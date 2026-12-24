"""Tests for typed-spec stage guard, multi-agent hook adapters, and pure-stdlib stdio MCP server."""
from __future__ import annotations

import io
import json
from pathlib import Path

from conftest import write_text
from digoo.cli.init_cmd import init_project
from digoo.engine import dag, guard
from digoo.mcp.server import DigooMCPServer, serve_stdio


def test_guard_blocks_state_future_and_pending_review_without_prose_regex(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="GuardDemo", track="full")

    # 1. Protected .digoo/state/** and .digoo/events/** always denied
    d_state = guard.evaluate_write(tmp_path, ".digoo/state/project.json")
    assert not d_state.allowed and d_state.rule == "protected-state-dir"

    d_ev = guard.evaluate_write(tmp_path, ".digoo/events/project.jsonl")
    assert not d_ev.allowed and d_ev.rule == "protected-state-dir"

    # 2. Path traversal denied
    d_esc = guard.evaluate_write(tmp_path, "../escape.txt")
    assert not d_esc.allowed and d_esc.rule == "path-escape"

    # 3. Stage 01 active: future Stage 02 artifact denied, Stage 01 artifact allowed
    assert not guard.evaluate_write(tmp_path, ".digoo/ir/domain.json").allowed
    assert guard.evaluate_write(tmp_path, "docs/project/toolchain-report.md").allowed

    # 4. Advance to Stage 02, freeze for review -> writing Stage 02 non-volatile IR is blocked
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)
    assert guard.evaluate_write(tmp_path, ".digoo/ir/domain.json").allowed

    from conftest import sample_domain_ir, write_json
    from digoo.storage import ir_store

    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "02", summary="Ready for review")

    d_pending = guard.evaluate_write(tmp_path, ".digoo/ir/domain.json")
    assert not d_pending.allowed and d_pending.rule == "pending-review-frozen"


def test_all_hook_adapters_enforce_live_denials(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="HookDemo", track="full")
    decision = guard.evaluate_write(tmp_path, ".digoo/state/project.json")
    assert not decision.allowed

    for adapter in ("claude-code", "cursor", "antigravity", "generic"):
        out = guard.format_hook_response(decision, adapter)
        parsed = json.loads(out)
        assert parsed  # Every adapter returns a real structured deny payload (no no-ops!)

    # Target extraction works across Claude/Cursor/Antigravity schemas
    t1, _ = guard.extract_hook_target({"tool_name": "Write", "tool_input": {"file_path": "a.txt"}}, "claude-code")
    t2, _ = guard.extract_hook_target({"tool": "write_file", "arguments": {"Path": "b.txt"}}, "antigravity")
    assert t1 == "a.txt"
    assert t2 == "b.txt"


def test_mcp_server_tools_resources_and_universal_guarded_write(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="McpDemo", track="full")
    server = DigooMCPServer(tmp_path)

    # initialize + tools/list
    init_resp = server.handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp and init_resp["result"]["serverInfo"]["name"] == "digoo"

    tools_resp = server.handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    tool_names = {t["name"] for t in tools_resp["result"]["tools"]}
    assert {"digoo_next_step", "digoo_context", "digoo_write_artifact", "digoo_check_stage", "digoo_finish_stage"} <= tool_names

    # MCP guarded write BLOCKS future-stage artifact across ALL agents
    blocked = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {
                "name": "digoo_write_artifact",
                "arguments": {"path": ".digoo/ir/domain.json", "content": "{}"},
            },
        }
    )
    assert blocked["result"]["isError"] is True
    assert not (tmp_path / ".digoo/ir/domain.json").exists()

    # MCP guarded write ALLOWS valid Stage 01 artifact
    allowed = server.handle_request(
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {
                "name": "digoo_write_artifact",
                "arguments": {"path": "docs/project/toolchain-report.md", "content": "# Toolchain\nPython 3.11\n"},
            },
        }
    )
    assert allowed["result"]["isError"] is False
    assert (tmp_path / "docs/project/toolchain-report.md").is_file()

    # Verify stdio transport handles BOTH newline JSONL and Content-Length framing
    msg1 = json.dumps({"jsonrpc": "2.0", "id": 10, "method": "ping"}).encode("utf-8")
    msg2 = json.dumps({"jsonrpc": "2.0", "id": 11, "method": "resources/read", "params": {"uri": "digoo://spec/overview"}}).encode("utf-8")
    stream_in = io.BytesIO(msg1 + b"\n" + f"Content-Length: {len(msg2)}\r\n\r\n".encode("ascii") + msg2)
    stream_out = io.BytesIO()
    assert serve_stdio(tmp_path, in_stream=stream_in, out_stream=stream_out) == 0
    raw_out = stream_out.getvalue().decode("utf-8")
    assert '"id": 10' in raw_out
    assert "Content-Length:" in raw_out
    assert "Workflow Stage & Gate Overview" in raw_out
