"""In-process Gate Registry and concurrent GateRunner (zero subprocess fanout)."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable

from digoo.domain import Diagnostic, GateBinding, GateReport, GateStatus, RunContext, Severity
from digoo.engine.ui_policy import resolve_ui_capabilities
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store

GateFunc = Callable[[RunContext], list[Diagnostic]]


@dataclass(frozen=True)
class RegisteredGate:
    gate_id: str
    fn: GateFunc
    parallel_safe: bool = True
    description: str = ""


_REGISTRY: dict[str, RegisteredGate] = {}


def register_gate(gate_id: str, *, parallel_safe: bool = True, description: str = "") -> Callable[[GateFunc], GateFunc]:
    def decorator(fn: GateFunc) -> GateFunc:
        _REGISTRY[gate_id] = RegisteredGate(
            gate_id=gate_id, fn=fn, parallel_safe=parallel_safe, description=description
        )
        return fn

    return decorator


def list_registered_gates() -> list[str]:
    from digoo.gates import builtin_gates  # noqa: F401  ensure registration

    return sorted(_REGISTRY)


def _condition_flags(ctx: RunContext) -> dict[str, bool]:
    ui_caps = ctx.ui_caps or resolve_ui_capabilities(ctx.root, ctx.change_id)
    has_api = False
    if ctx.change_id:
        api_dir = ctx.root / "changes" / ctx.change_id / "api"
        has_api = any((api_dir / name).is_file() for name in ("openapi.json", "openapi.yaml", "openapi.yml"))
    has_qg = (ctx.root / "docs" / "architecture" / "quality-gates.json").is_file()
    has_gov = ir_store.governance_ir_path(ctx.root).is_file()
    return {
        "has_frontend_ui": ui_caps.has_frontend_ui,
        "has_visual_design": ui_caps.has_visual_design,
        "has_visual_fidelity_checks": ui_caps.has_visual_fidelity_checks,
        "has_api": has_api,
        "has_quality_gates": has_qg,
        "has_governance_ir": has_gov,
    }


def run_single_gate(gate_id: str, ctx: RunContext, *, advisory: bool = False) -> GateReport:
    from digoo.gates import builtin_gates  # noqa: F401

    entry = _REGISTRY.get(gate_id)
    if entry is None:
        return GateReport(
            gate_id=gate_id,
            status=GateStatus.FAIL,
            advisory=advisory,
            summary=f"Unknown gate: {gate_id!r}",
            diagnostics=(Diagnostic("GATE_UNKNOWN", Severity.ERROR, f"Gate {gate_id!r} is not registered"),),
        )
    t0 = time.perf_counter()
    try:
        diags = entry.fn(ctx)
    except Exception as exc:
        elapsed = (time.perf_counter() - t0) * 1000.0
        return GateReport(
            gate_id=gate_id,
            status=GateStatus.WARN if advisory else GateStatus.FAIL,
            advisory=advisory,
            summary=f"Unhandled gate error: {exc}",
            duration_ms=elapsed,
            diagnostics=(Diagnostic("GATE_EXCEPTION", Severity.ERROR, str(exc)),),
        )
    elapsed = (time.perf_counter() - t0) * 1000.0
    has_err = any(d.severity == Severity.ERROR for d in diags)
    has_warn = any(d.severity == Severity.WARN for d in diags)
    if has_err:
        status = GateStatus.WARN if advisory else GateStatus.FAIL
        summary = f"{sum(1 for d in diags if d.severity == Severity.ERROR)} error(s)"
    elif has_warn:
        status = GateStatus.WARN
        summary = f"{sum(1 for d in diags if d.severity == Severity.WARN)} warning(s)"
    else:
        status = GateStatus.PASS
        summary = "ok"
    return GateReport(
        gate_id=gate_id,
        status=status,
        advisory=advisory,
        summary=summary,
        duration_ms=elapsed,
        diagnostics=tuple(diags),
    )


def run_stage_gates(ctx: RunContext, *, dry_run: bool = False, max_workers: int = 4) -> list[GateReport]:
    """Execute all declarative gates bound to `ctx.stage_id` strictly in-process.

    Never executes untrusted scripts from the business repository (`root/scripts/`).
    """
    from digoo.gates import builtin_gates  # noqa: F401

    if not ctx.stage_id:
        raise ValueError("RunContext.stage_id is required to run stage gates")
    spec = load_workflow_spec()
    stage = spec.resolve_stage(ctx.stage_id)
    flags = _condition_flags(ctx)

    ordered_results: dict[int, GateReport] = {}
    parallel_jobs: list[tuple[int, GateBinding]] = []
    serial_jobs: list[tuple[int, GateBinding]] = []

    for idx, binding in enumerate(stage.gates):
        if binding.when and not flags.get(binding.when, False):
            ordered_results[idx] = GateReport(
                gate_id=binding.gate_id,
                status=GateStatus.SKIP,
                advisory=binding.advisory,
                reason=f"condition '{binding.when}' is false",
            )
            continue
        if dry_run:
            ordered_results[idx] = GateReport(
                gate_id=binding.gate_id,
                status=GateStatus.PLANNED,
                advisory=binding.advisory,
                summary="planned",
            )
            continue
        reg = _REGISTRY.get(binding.gate_id)
        if reg and reg.parallel_safe:
            parallel_jobs.append((idx, binding))
        else:
            serial_jobs.append((idx, binding))

    if parallel_jobs:
        workers = min(max_workers, len(parallel_jobs))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [
                (idx, pool.submit(run_single_gate, b.gate_id, ctx, advisory=b.advisory))
                for idx, b in parallel_jobs
            ]
            for idx, fut in futs:
                ordered_results[idx] = fut.result()

    for idx, binding in serial_jobs:
        ordered_results[idx] = run_single_gate(binding.gate_id, ctx, advisory=binding.advisory)

    return [ordered_results[i] for i in range(len(stage.gates))]
