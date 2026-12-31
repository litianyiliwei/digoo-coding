"""Immutable domain models shared across storage, engine, gates, CLI, and MCP."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any


class Severity(str, Enum):
    ERROR = "error"
    WARN = "warn"
    INFO = "info"


class GateStatus(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    WARN = "WARN"
    SKIP = "SKIP"
    PLANNED = "PLANNED"


@dataclass(frozen=True)
class Diagnostic:
    """Structured machine-readable finding emitted by gates and analyzers."""

    code: str
    severity: Severity
    message: str
    path: str = ""
    line: int = 0
    fix_hint: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity.value,
            "message": self.message,
            "path": self.path,
            "line": self.line,
            "fix_hint": self.fix_hint,
        }


@dataclass(frozen=True)
class GateReport:
    """Outcome of executing a single gate in-process."""

    gate_id: str
    status: GateStatus
    advisory: bool = False
    summary: str = ""
    reason: str = ""
    duration_ms: float = 0.0
    diagnostics: tuple[Diagnostic, ...] = ()

    @property
    def passed(self) -> bool:
        return self.status in (GateStatus.PASS, GateStatus.SKIP, GateStatus.PLANNED) or (
            self.advisory and self.status == GateStatus.WARN
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.gate_id,
            "status": self.status.value,
            "advisory": self.advisory,
            "summary": self.summary,
            "reason": self.reason,
            "duration_ms": round(self.duration_ms, 2),
            "diagnostics": [d.to_dict() for d in self.diagnostics],
        }


@dataclass(frozen=True)
class InputSpec:
    """Strongly-typed stage input contract (symmetric with ArtifactSpec)."""

    path: str
    required: bool = True
    when: str = ""
    source: str = "stage"  # "stage" | "init" | "external"
    tracks: tuple[str, ...] = ()
    alt_paths: tuple[str, ...] = ()
    description: str = ""
    priority: str = "primary"  # "primary" | "view" | "on_demand"


@dataclass(frozen=True)
class GuidanceSpec:
    """Declarative stage guidance item with optional condition and track scoping."""

    text: str
    when: str = ""
    tracks: tuple[str, ...] = ()


@dataclass(frozen=True)
class ArtifactSpec:
    """Strongly-typed artifact contract (replaces free-text prose path regex)."""

    path: str
    required: bool = True
    volatile: bool = False
    mutable_by_design: bool = False
    ir_backed: bool = False
    kind: str = "contract"  # "ir" | "contract" | "evidence" | "view"
    terminal: bool = False
    alt_paths: tuple[str, ...] = ()
    when: str = ""
    description: str = ""


@dataclass(frozen=True)
class GateBinding:
    """Declarative binding of a gate to a workflow stage."""

    gate_id: str
    when: str = ""
    advisory: bool = False
    params: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StageSpec:
    """Declarative stage definition in the Single Source of Truth spec."""

    id: str
    code: str
    title: str
    scope: str  # "project" | "change"
    role_skill: str
    dependencies: tuple[str, ...] = ()
    conditional: bool = False
    human_approval_required: bool = True
    risk_level: str = "high"
    independent_session_required: bool = False
    session_boundary: str = "continue"  # "continue" | "fresh_recommended" | "fresh_required"
    inputs: tuple[InputSpec, ...] = ()
    artifacts: tuple[ArtifactSpec, ...] = ()
    gates: tuple[GateBinding, ...] = ()
    guidance: tuple[str, ...] = ()
    guidance_items: tuple[GuidanceSpec, ...] = ()


@dataclass(frozen=True)
class TrackSpec:
    """Adaptive workflow track (full | standard | micro)."""

    id: str
    title: str
    description: str
    project_stages: tuple[str, ...]
    change_stages: tuple[str, ...]
    ac_budget: int = 30
    max_pages: int = 0
    max_ui_actions: int = 0
    max_changed_files: int = 0

    @property
    def all_stages(self) -> tuple[str, ...]:
        return self.project_stages + self.change_stages


@dataclass(frozen=True)
class GuardDecision:
    """Outcome of evaluating a write target against stage boundaries."""

    allowed: bool
    reason: str = ""
    rule: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {"allowed": self.allowed, "reason": self.reason, "rule": self.rule}


@dataclass(frozen=True)
class RunContext:
    """Explicit immutable execution context passed to every engine/gate function.

    Eliminates module-level `ROOT` singletons and makes all operations safe for
    in-process concurrency and deterministic testing.
    """

    root: Path
    change_id: str | None = None
    stage_id: str | None = None
    track: str = "full"
    has_frontend_ui: bool | None = None
    options: dict[str, Any] = field(default_factory=dict)
