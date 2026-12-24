"""In-process gate registry and execution engine."""
from .registry import list_registered_gates, register_gate, run_single_gate, run_stage_gates

__all__ = ["list_registered_gates", "register_gate", "run_single_gate", "run_stage_gates"]
