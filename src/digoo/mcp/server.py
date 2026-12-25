"""Pure-stdlib JSON-RPC 2.0 stdio MCP Server (`digoo mcp`).

Provides typed workflow tools, precision IR queries, and universal stage-boundary
write protection (`digoo_write_artifact`) for every MCP-capable AI coding agent.
Supports both newline-delimited JSON-RPC and Content-Length framed streams.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, BinaryIO

from digoo import __version__
from digoo.analyzers.footprint import compute_diff_snapshot
from digoo.domain import RunContext
from digoo.engine import context as ctx_engine
from digoo.engine import dag, guard
from digoo.gates import run_stage_gates
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store, paths, state_store

PROTOCOL_VERSION = "2024-11-05"

TOOLS_SPEC: list[dict[str, Any]] = [
    {
        "name": "digoo_next_step",
        "description": "Determine the single safe next runnable workflow stage across project and Change lanes.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "digoo_context",
        "description": "Load a minimal stage context bundle (inputs, outputs, gates, guidance, and optional IR ID slice).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage": {"type": "string", "description": "Stage code (01..10) or full stage ID."},
                "change_id": {"type": "string", "description": "Change ID for stages 05..10."},
                "extract_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Optional IR IDs (FLOW/DO/BR/AC/PAGE/TC) to precision-slice.",
                },
            },
            "required": ["stage"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_check_stage",
        "description": "Execute all declarative gates for a workflow stage in-process and return structured diagnostics.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage": {"type": "string"},
                "change_id": {"type": "string"},
                "dry_run": {"type": "boolean"},
            },
            "required": ["stage"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_finish_stage",
        "description": "Atomically run stage gates, record evidence, freeze SHA-256 review packet, and render handoff report.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage": {"type": "string"},
                "change_id": {"type": "string"},
                "summary": {"type": "string"},
            },
            "required": ["stage", "summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_write_artifact",
        "description": "Write a repository file ONLY after passing Digoo stage-boundary guard (universal protection across all agents).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Project-relative file path to write."},
                "content": {"type": "string", "description": "UTF-8 file contents."},
            },
            "required": ["path", "content"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_ir_query",
        "description": "Precision-query Canonical IR entries by ID (FLOW/NODE/DO/BR/ROLE/AC/PAGE/TC).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "ids": {"type": "array", "items": {"type": "string"}},
                "change_id": {"type": "string"},
            },
            "required": ["ids"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_ir_render",
        "description": "Deterministically render human-readable Markdown views from `.digoo/ir/*.json`.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_id": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_diff_snapshot",
        "description": "Compute deterministic diff_sha256 and changed code files for Stage 08 -> 09 pinning.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_id": {"type": "string"},
                "base_ref": {"type": "string"},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_spec_overview",
        "description": "Return the auto-derived workflow tracks, stage contracts, and declarative gate overview.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
]

RESOURCES_SPEC: list[dict[str, Any]] = [
    {
        "uri": "digoo://spec/overview",
        "name": "Workflow Stage & Gate Overview",
        "mimeType": "text/markdown",
        "description": "Auto-derived overview from workflow.spec.json",
    },
    {
        "uri": "digoo://state/summary",
        "name": "Live Workflow State Summary",
        "mimeType": "application/json",
        "description": "Current project and Change lane statuses",
    },
]


class DigooMCPServer:
    """Stateless-per-request JSON-RPC 2.0 MCP handler bound to an explicit project root."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()

    def _call_tool(self, name: str, args: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        try:
            if name == "digoo_next_step":
                return dag.next_step(self.root), False

            if name == "digoo_context":
                bundle = ctx_engine.build_stage_context(
                    self.root,
                    str(args["stage"]),
                    change_id=args.get("change_id") or None,
                    extract_ids=args.get("extract_ids") or None,
                )
                return bundle, False

            if name == "digoo_check_stage":
                spec = load_workflow_spec()
                stage = spec.resolve_stage(str(args["stage"]))
                cid = args.get("change_id") or None
                proj = state_store.load_project_state(self.root) if state_store.has_state(self.root) else {}
                track = str(proj.get("track") or "full")
                if cid and state_store.change_state_path(self.root, cid).is_file():
                    track = str(state_store.load_change_state(self.root, cid).get("track") or track)
                ctx = RunContext(
                    root=self.root,
                    change_id=cid,
                    stage_id=stage.id,
                    track=track,
                    has_frontend_ui=ir_store.change_has_frontend_ui(self.root, cid),
                )
                reports = run_stage_gates(ctx, dry_run=bool(args.get("dry_run", False)))
                passed = all(r.passed for r in reports)
                return {
                    "stage_id": stage.id,
                    "change_id": cid,
                    "status": "PASS" if passed else "FAIL",
                    "checks": [r.to_dict() for r in reports],
                }, not passed

            if name == "digoo_finish_stage":
                res = dag.finish_stage(
                    self.root,
                    str(args["stage"]),
                    summary=str(args["summary"]),
                    change_id=args.get("change_id") or None,
                )
                return res, False

            if name == "digoo_write_artifact":
                rel = str(args["path"])
                content = str(args["content"])
                decision = guard.evaluate_write(self.root, rel)
                if not decision.allowed:
                    return {
                        "written": False,
                        "blocked": True,
                        "rule": decision.rule,
                        "reason": decision.reason,
                    }, True
                target, norm_rel = paths.safe_resolve_under(self.root, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")
                return {"written": True, "path": norm_rel, "bytes": len(content.encode("utf-8"))}, False

            if name == "digoo_ir_query":
                res = ir_store.query_ir_by_ids(
                    self.root,
                    list(args.get("ids") or []),
                    change_id=args.get("change_id") or None,
                )
                return res, False

            if name == "digoo_ir_render":
                written = ir_store.render_markdown_views(self.root, change_id=args.get("change_id") or None)
                return {"rendered": written}, False

            if name == "digoo_diff_snapshot":
                return (
                    compute_diff_snapshot(
                        self.root,
                        change_id=args.get("change_id") or None,
                        base_ref=args.get("base_ref") or None,
                    ),
                    False,
                )

            if name == "digoo_spec_overview":
                return {"markdown": load_workflow_spec().render_overview_markdown()}, False

            return {"error": f"Unknown tool: {name!r}"}, True
        except Exception as exc:
            return {"error": str(exc), "type": type(exc).__name__}, True

    def _read_resource(self, uri: str) -> dict[str, Any]:
        if uri == "digoo://spec/overview":
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "text/markdown",
                        "text": load_workflow_spec().render_overview_markdown(),
                    }
                ]
            }
        if uri == "digoo://state/summary":
            payload = dag.next_step(self.root) if state_store.has_state(self.root) else {"status": "UNINITIALIZED"}
            return {
                "contents": [
                    {
                        "uri": uri,
                        "mimeType": "application/json",
                        "text": json.dumps(payload, indent=2, ensure_ascii=False),
                    }
                ]
            }
        raise ValueError(f"Unknown resource URI: {uri!r}")

    def handle_request(self, req: dict[str, Any]) -> dict[str, Any] | None:
        """Process one JSON-RPC 2.0 request dict; returns None for notifications."""
        req_id = req.get("id")
        method = str(req.get("method") or "")
        params = req.get("params") or {}

        if req_id is None and method.startswith("notifications/"):
            return None

        def ok(result: Any) -> dict[str, Any]:
            return {"jsonrpc": "2.0", "id": req_id, "result": result}

        def err(code: int, message: str) -> dict[str, Any]:
            return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}

        if method == "initialize":
            return ok(
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "serverInfo": {"name": "digoo", "version": __version__},
                    "capabilities": {"tools": {}, "resources": {}},
                }
            )
        if method == "ping":
            return ok({})
        if method == "tools/list":
            return ok({"tools": TOOLS_SPEC})
        if method == "tools/call":
            tname = str(params.get("name") or "")
            targs = params.get("arguments") or {}
            if not isinstance(targs, dict):
                return err(-32602, "Tool arguments must be a JSON object")
            payload, is_error = self._call_tool(tname, targs)
            return ok(
                {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2, ensure_ascii=False)}],
                    "isError": is_error,
                }
            )
        if method == "resources/list":
            return ok({"resources": RESOURCES_SPEC})
        if method == "resources/read":
            uri = str(params.get("uri") or "")
            try:
                return ok(self._read_resource(uri))
            except Exception as exc:
                return err(-32602, str(exc))

        return err(-32601, f"Method not found: {method!r}")


def _read_message(stream: BinaryIO) -> tuple[dict[str, Any] | None, str]:
    """Read either a Content-Length framed or newline-delimited JSON-RPC message."""
    while True:
        first_line = stream.readline()
        if not first_line:
            return None, "jsonl"
        stripped = first_line.strip()
        if not stripped:
            continue
        if stripped.startswith(b"{"):
            return json.loads(stripped.decode("utf-8")), "jsonl"
        # Content-Length header framing
        headers: dict[str, str] = {}
        line = first_line
        while line and line.strip():
            decoded = line.decode("ascii", errors="replace")
            if ":" in decoded:
                k, _, v = decoded.partition(":")
                headers[k.strip().lower()] = v.strip()
            line = stream.readline()
        length = int(headers.get("content-length") or 0)
        if length <= 0:
            return None, "framed"
        body = stream.read(length)
        return json.loads(body.decode("utf-8")), "framed"


def _write_message(stream: BinaryIO, payload: dict[str, Any], mode: str) -> None:
    encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    if mode == "framed":
        header = f"Content-Length: {len(encoded)}\r\n\r\n".encode("ascii")
        stream.write(header + encoded)
    else:
        stream.write(encoded + b"\n")
    stream.flush()


def serve_stdio(
    root: Path,
    *,
    in_stream: BinaryIO | None = None,
    out_stream: BinaryIO | None = None,
) -> int:
    """Run blocking stdio MCP JSON-RPC 2.0 loop until EOF."""
    server = DigooMCPServer(root)
    inp = in_stream if in_stream is not None else sys.stdin.buffer
    out = out_stream if out_stream is not None else sys.stdout.buffer

    while True:
        try:
            msg, mode = _read_message(inp)
        except Exception as exc:
            _write_message(
                out,
                {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {exc}"}},
                "jsonl",
            )
            continue
        if msg is None:
            break
        response = server.handle_request(msg)
        if response is not None:
            _write_message(out, response, mode)
    return 0
