"""Domain exception hierarchy for Digoo v4."""
from __future__ import annotations


class DigooError(Exception):
    """Base exception for all Digoo v4 domain errors."""


class ProjectRootError(DigooError):
    """Raised when a path escapes project root or project root is invalid."""


class VersionMismatchError(DigooError):
    """Raised when installed CLI version violates project toolkit_version spec."""


class StateError(DigooError):
    """Raised on missing, corrupted, or conflicting workflow state."""


class TransitionError(DigooError):
    """Raised when a workflow state transition violates DAG/approval invariants."""


class StageGateFailureError(TransitionError):
    """Raised when `finish_stage` fails one or more stage gates, carrying structured `GateReport`s."""

    def __init__(
        self,
        message: str,
        *,
        reports: list[object],
        stage_id: str,
        change_id: str | None = None,
        track: str = "",
    ) -> None:
        super().__init__(message)
        self.reports = reports
        self.stage_id = stage_id
        self.change_id = change_id
        self.track = track


class GuardViolationError(DigooError):
    """Raised when a write violates stage-boundary or frozen-artifact protection."""


class SpecError(DigooError):
    """Raised when the declarative workflow specification is invalid."""


class IRValidationError(DigooError):
    """Raised when structured Canonical IR fails schema or referential checks."""
