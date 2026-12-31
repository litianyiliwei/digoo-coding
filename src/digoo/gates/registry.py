"""In-process Gate Registry and concurrent GateRunner (zero subprocess fanout)."""
from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable

from digoo.domain import Diagnostic, GateBinding, GateReport, GateStatus, RunContext, Severity
from digoo.engine import conditions
from digoo.spec import load_workflow_spec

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
    return conditions.resolve_flags(
        ctx.root,
        ctx.change_id,
        has_frontend_ui=ctx.has_frontend_ui,
    )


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
        if not conditions.is_active(binding.when, flags):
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

    # Execute serial gates (e.g. `quality-tests`) BEFORE parallel gates so
    # receipt-producing gates write fresh evidence before `test-evidence-integrity` reads it.
    def _effective_advisory(b: GateBinding) -> bool:
        if b.gate_id == "visual-advisory" and ctx.track != "full":
            return True
        return b.advisory

    for idx, binding in serial_jobs:
        ordered_results[idx] = run_single_gate(binding.gate_id, ctx, advisory=_effective_advisory(binding))

    if parallel_jobs:
        workers = min(max_workers, len(parallel_jobs))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = [
                (idx, pool.submit(run_single_gate, b.gate_id, ctx, advisory=_effective_advisory(b)))
                for idx, b in parallel_jobs
            ]
            for idx, fut in futs:
                ordered_results[idx] = fut.result()

    return [ordered_results[i] for i in range(len(stage.gates))]


def summarize_gate_reports(
    reports: list[GateReport],
    *,
    stage_id: str = "",
    change_id: str | None = None,
    track: str = "",
    dry_run: bool = False,
    max_info: int = 3,
    max_priority_fixes: int = 3,
) -> dict[str, object]:
    """Build a compact, folded gate summary shared by CLI `check stage`, `finish-stage`, and MCP."""
    sev_rank = {Severity.ERROR: 0, Severity.WARN: 1, Severity.INFO: 2}
    failed = [r for r in reports if not r.passed]
    status = "PLANNED" if dry_run else ("FAIL" if failed else "PASS")
    checks: list[dict[str, object]] = []
    total_info_omitted = 0
    # Per-gate deduplicated error queues for round-robin priority_fixes (so one noisy gate cannot starve others)
    gate_error_queues: list[list[dict[str, object]]] = []

    for r in reports:
        ordered = sorted(r.diagnostics, key=lambda d: sev_rank.get(d.severity, 3))
        non_info = [d for d in ordered if d.severity != Severity.INFO]
        info_diags = [d for d in ordered if d.severity == Severity.INFO]
        keep_info = info_diags if len(info_diags) <= max_info else info_diags[: max(0, max_info - 1)]
        omitted = len(info_diags) - len(keep_info)
        total_info_omitted += omitted

        entry: dict[str, object] = {
            "id": r.gate_id,
            "status": r.status.value,
            "advisory": r.advisory,
            "passed": r.passed,
            "duration_ms": round(r.duration_ms, 1),
            "summary": r.summary or r.reason or "ok",
        }
        if r.status == GateStatus.WARN and not r.advisory:
            entry["blocking_warn"] = True

        # Deduplicate identical fix_hint strings within the same gate (e.g. repeated 450-char schema templates)
        seen_hints: set[str] = set()
        diags_out: list[dict[str, object]] = []
        for d in non_info + keep_info:
            dd = d.to_dict()
            hint = str(dd.get("fix_hint") or "").strip()
            if hint:
                if hint in seen_hints:
                    dd.pop("fix_hint", None)
                else:
                    seen_hints.add(hint)
            diags_out.append(dd)
        if diags_out:
            entry["diagnostics"] = diags_out
        if omitted:
            entry["info_omitted"] = omitted
        checks.append(entry)

        if not r.passed:
            by_code: dict[str, dict[str, object]] = {}
            for d in non_info:
                if d.severity != Severity.ERROR:
                    continue
                if d.code not in by_code:
                    by_code[d.code] = {
                        "gate_id": r.gate_id,
                        "code": d.code,
                        "count": 1,
                        "message": d.message,
                        "fix_hint": d.fix_hint,
                    }
                else:
                    by_code[d.code]["count"] = int(by_code[d.code]["count"]) + 1  # type: ignore[arg-type]
            if by_code:
                gate_error_queues.append(list(by_code.values()))

    priority_fixes: list[dict[str, object]] = []
    if gate_error_queues and max_priority_fixes > 0:
        idx_per_gate = [0] * len(gate_error_queues)
        while len(priority_fixes) < max_priority_fixes:
            progressed = False
            for gi, q in enumerate(gate_error_queues):
                pos = idx_per_gate[gi]
                if pos < len(q):
                    priority_fixes.append(q[pos])
                    idx_per_gate[gi] = pos + 1
                    progressed = True
                    if len(priority_fixes) >= max_priority_fixes:
                        break
            if not progressed:
                break

    result: dict[str, object] = {
        "stage_id": stage_id,
        "change_id": change_id,
        "track": track,
        "status": status,
        "passed": len(failed) == 0,
        "checks": checks,
    }
    if total_info_omitted:
        result["info_omitted"] = total_info_omitted
    if failed and priority_fixes:
        result["priority_fixes"] = priority_fixes
    return result
