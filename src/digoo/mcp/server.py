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
from digoo.domain import RunContext, StageGateFailureError
from digoo.engine import context as ctx_engine
from digoo.engine import dag, guard
from digoo.gates import run_stage_gates
from digoo.gates.registry import summarize_gate_reports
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
                "page_id": {
                    "type": "string",
                    "description": "Optional PAGE-00N filter to keep Stage 07-09 context lean (scoped controls, query params, prototype slice).",
                },
                "journey_id": {
                    "type": "string",
                    "description": "Optional JRN-00N filter to scope pages/actions/prototype/API/test-case slice.",
                },
                "op_id": {
                    "type": "string",
                    "description": "Optional OpenAPI operationId filter for backend/full-stack task slicing.",
                },
                "ac_id": {
                    "type": "string",
                    "description": "Optional AC-00N filter to slice linked actions, APIs, field mappings, and test cases.",
                },
                "format": {
                    "type": "string",
                    "enum": ["text", "json"],
                    "description": "Output format (default 'text' for minimal context overhead; 'json' for compact JSON).",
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
                "rerun": {"type": "boolean", "description": "Force re-running quality-tests instead of reusing a matching PASS receipt."},
                "base_ref": {"type": "string", "description": "Optional git base ref for footprint/diff computation."},
                "preview": {"type": "boolean", "description": "Skip stage entry check (preview gates only)."},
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
                "reviewer_focus": {
                    "type": "string",
                    "description": "Optional concise reviewer focus points written directly into the review packet and handoff report.",
                },
                "rerun": {"type": "boolean", "description": "Force re-running quality-tests instead of reusing a matching PASS receipt."},
                "base_ref": {"type": "string", "description": "Optional git base ref for footprint/diff computation."},
                "preview": {"type": "boolean", "description": "Skip stage entry check (preview gates only)."},
            },
            "required": ["stage", "summary"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_start_change",
        "description": "Start a new isolated Change lane after verifying project completion, frozen baseline, and roadmap deps.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_id": {"type": "string"},
                "track": {"type": "string", "enum": ["full", "standard", "micro"]},
            },
            "required": ["change_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_set_design_source",
        "description": "Record Stage 06 prototype provenance (mode, generator/mcp_server, reference) in Change IR.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_id": {"type": "string"},
                "mode": {"type": "string", "enum": ["user-provided", "generated"]},
                "generator": {"type": "string", "enum": ["mcp", "html"]},
                "mcp_server": {"type": "string"},
                "reference": {"type": "string"},
            },
            "required": ["change_id", "mode", "reference"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_prepare_builder_evidence",
        "description": "Auto-populate Stage 08 builder-verification.json from the protected engine receipt and live diff_sha256.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_id": {"type": "string"},
                "builder": {"type": "string"},
                "smoke_evidence": {"type": "object"},
                "base_ref": {"type": "string"},
            },
            "required": ["change_id", "builder"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_prepare_verifier_evidence",
        "description": "Auto-populate Stage 09 independent-verification.json from the protected independent receipt, live diff_sha256, and Change IR skeletons.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_id": {"type": "string"},
                "reviewer": {"type": "string"},
                "mode": {"type": "string"},
                "target": {"type": "string"},
                "base_ref": {"type": "string"},
            },
            "required": ["change_id", "reviewer"],
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_ir_scaffold",
        "description": "Create non-destructive starter IR templates for project baseline Stages 02-04.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stage": {"type": "string", "enum": ["02", "03", "04", "all"]},
            },
            "additionalProperties": False,
        },
    },
    {
        "name": "digoo_ir_validate",
        "description": "Validate project IRs (domain/roadmap/governance) and optional Change IR.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "change_id": {"type": "string"},
                "phase": {"type": "string", "enum": ["requirements", "design"]},
            },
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

    def _call_tool(self, name: str, args: dict[str, Any]) -> tuple[dict[str, Any] | str, bool]:
        try:
            if name == "digoo_next_step":
                return dag.next_step(self.root), False

            if name == "digoo_context":
                spec = load_workflow_spec()
                stage = spec.resolve_stage(str(args["stage"]))
                cid = args.get("change_id") or None
                if stage.scope == "change" and not cid:
                    raise ValueError(f"Stage {stage.id} is change-scoped and requires change_id.")
                bundle = ctx_engine.build_stage_context(
                    self.root,
                    stage.id,
                    change_id=cid,
                    extract_ids=args.get("extract_ids") or None,
                    page_id=args.get("page_id") or None,
                    journey_id=args.get("journey_id") or None,
                    op_id=args.get("op_id") or None,
                    ac_id=args.get("ac_id") or None,
                )
                fmt = str(args.get("format") or "text").strip().lower()
                if fmt == "json":
                    return bundle, False
                return ctx_engine.format_stage_context_text(bundle), False

            if name == "digoo_check_stage":
                spec = load_workflow_spec()
                stage = spec.resolve_stage(str(args["stage"]))
                cid = args.get("change_id") or None
                proj = state_store.load_project_state(self.root) if state_store.has_state(self.root) else {}
                track = str(proj.get("track") or "full")
                if cid and state_store.change_state_path(self.root, cid).is_file():
                    track = str(state_store.load_change_state(self.root, cid).get("track") or track)
                gate_opts: dict[str, Any] = {}
                if args.get("rerun"):
                    gate_opts["rerun"] = True
                if args.get("base_ref"):
                    gate_opts["base_ref"] = str(args["base_ref"])
                ctx = RunContext(
                    root=self.root,
                    change_id=cid,
                    stage_id=stage.id,
                    track=track,
                    has_frontend_ui=ir_store.change_has_frontend_ui(self.root, cid),
                    options=gate_opts,
                )
                if not bool(args.get("preview", False)) and not bool(args.get("dry_run", False)) and state_store.has_state(self.root):
                    entry_errors = dag.check_entry(self.root, stage.id, change_id=cid)
                    if entry_errors:
                        return {
                            "stage_id": stage.id,
                            "change_id": cid,
                            "status": "BLOCKED",
                            "entry_errors": entry_errors,
                            "checks": [],
                        }, True
                reports = run_stage_gates(ctx, dry_run=bool(args.get("dry_run", False)))
                summary = summarize_gate_reports(
                    reports,
                    stage_id=stage.id,
                    change_id=cid,
                    track=track,
                    dry_run=bool(args.get("dry_run", False)),
                )
                return summary, not bool(summary["passed"])

            if name == "digoo_finish_stage":
                fin_opts: dict[str, Any] = {}
                if args.get("rerun"):
                    fin_opts["rerun"] = True
                if args.get("base_ref"):
                    fin_opts["base_ref"] = str(args["base_ref"])
                try:
                    res = dag.finish_stage(
                        self.root,
                        str(args["stage"]),
                        summary=str(args["summary"]),
                        change_id=args.get("change_id") or None,
                        options=fin_opts,
                        reviewer_focus=str(args.get("reviewer_focus") or ""),
                    )
                except StageGateFailureError as exc:
                    return summarize_gate_reports(
                        exc.reports,  # type: ignore[arg-type]
                        stage_id=exc.stage_id,
                        change_id=exc.change_id,
                        track=exc.track,
                    ), True
                gates = res.get("gates") or []
                compact: dict[str, Any] = {
                    "stage_id": res["stage_id"],
                    "change_id": res["change_id"],
                    "status": res["status"],
                    "review_packet": res["review_packet"],
                    "handoff_report": res["handoff_report"],
                    "artifact_count": len(res.get("artifacts") or []),
                    "gates_passed": sum(1 for g in gates if g.get("status") in ("PASS", "SKIP", "PLANNED") or (g.get("advisory") and g.get("status") == "WARN")),
                    "gates_total": len(gates),
                }
                if res.get("current_step"):
                    compact["current_step"] = res["current_step"]
                if res.get("next_session_boundary"):
                    compact["next_session_boundary"] = res["next_session_boundary"]
                if res.get("auto_skipped"):
                    compact["auto_skipped"] = res["auto_skipped"]
                return compact, False

            if name == "digoo_start_change":
                res = dag.start_change(
                    self.root,
                    str(args["change_id"]),
                    track=args.get("track") or None,
                )
                return res, False

            if name == "digoo_set_design_source":
                ds = dag.set_design_source(
                    self.root,
                    str(args["change_id"]),
                    mode=str(args["mode"]),
                    generator=str(args.get("generator") or ""),
                    mcp_server=str(args.get("mcp_server") or ""),
                    reference=str(args["reference"]),
                )
                return {"change_id": str(args["change_id"]), "design_source": ds}, False

            if name == "digoo_prepare_builder_evidence":
                cid = str(args["change_id"])
                doc = dag.prepare_builder_evidence(
                    self.root,
                    cid,
                    builder_identity=str(args["builder"]),
                    smoke_evidence=args.get("smoke_evidence") if isinstance(args.get("smoke_evidence"), dict) else None,
                    base_ref=args.get("base_ref") or None,
                )
                return {
                    "path": f"changes/{cid}/evidence/builder-verification.json",
                    "written": True,
                    "verdict": doc.get("verdict"),
                    "diff_sha256": str(doc.get("diff_sha256") or "")[:12],
                    "smoke_status": doc.get("smoke_status"),
                    "tc_count": len(doc.get("tc_results") or []),
                    "receipt_ref": doc.get("receipt_ref", ""),
                }, False

            if name == "digoo_prepare_verifier_evidence":
                cid = str(args["change_id"])
                doc = dag.prepare_verifier_evidence(
                    self.root,
                    cid,
                    reviewer_identity=str(args["reviewer"]),
                    mode=str(args.get("mode") or ""),
                    target=str(args.get("target") or ""),
                    base_ref=args.get("base_ref") or None,
                )
                pending: list[str] = []
                if doc.get("verdict") == "PENDING":
                    pending.append("receipt_missing")
                venv = doc.get("verification_env") or {}
                if isinstance(venv, dict):
                    if not venv.get("mode"):
                        pending.append("verification_env.mode")
                    if not venv.get("target"):
                        pending.append("verification_env.target")
                    for ec in venv.get("external_interface_checks") or []:
                        if isinstance(ec, dict) and not ec.get("verdict"):
                            pending.append(f"external_interface_checks[{ec.get('id')}]")
                for jc in doc.get("journey_checks") or []:
                    if isinstance(jc, dict) and (not jc.get("reachability_trace") or not jc.get("verdict")):
                        pending.append(f"journey_checks[{jc.get('journey_id')}]")
                return {
                    "path": f"changes/{cid}/evidence/independent-verification.json",
                    "written": True,
                    "verdict": doc.get("verdict"),
                    "diff_sha256": str(doc.get("diff_sha256") or "")[:12],
                    "tc_count": len(doc.get("tc_results") or []),
                    "pending_fields": pending,
                }, False

            if name == "digoo_ir_scaffold":
                res = ir_store.scaffold_project_artifacts(
                    self.root,
                    stage=str(args.get("stage") or "all"),
                )
                return res, False

            if name == "digoo_ir_validate":
                diags = []
                if ir_store.domain_ir_path(self.root).is_file():
                    diags.extend(ir_store.validate_domain_ir(self.root))
                if ir_store.roadmap_ir_path(self.root).is_file():
                    diags.extend(ir_store.validate_roadmap_ir(self.root))
                if ir_store.governance_ir_path(self.root).is_file():
                    diags.extend(ir_store.validate_governance_ir(self.root))
                cid = args.get("change_id") or None
                if cid:
                    diags.extend(
                        ir_store.validate_change_ir(
                            self.root,
                            str(cid),
                            phase=str(args.get("phase") or "design"),
                            has_frontend_ui=ir_store.change_has_frontend_ui(self.root, str(cid)),
                        )
                    )
                has_err = any(str(getattr(d.severity, "value", d.severity)).upper() == "ERROR" for d in diags)
                return {
                    "status": "FAIL" if has_err else "PASS",
                    "diagnostics": [d.to_dict() for d in diags],
                }, has_err

            if name == "digoo_write_artifact":
                rel = str(args["path"])
                content = str(args["content"])
                decision = guard.evaluate_write(self.root, rel, content=content)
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
            spec = load_workflow_spec()
            return ok(
                {
                    "protocolVersion": PROTOCOL_VERSION,
                    "serverInfo": {
                        "name": "digoo",
                        "version": __version__,
                        "spec_version": spec.spec_version,
                        "spec_sha256": spec.raw_sha256,
                    },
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
            rendered = (
                payload
                if isinstance(payload, str)
                else json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
            )
            return ok(
                {
                    "content": [{"type": "text", "text": rendered}],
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
