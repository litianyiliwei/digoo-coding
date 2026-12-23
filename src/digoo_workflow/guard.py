"""Stage-boundary write guard (`digoo guard`) decoupled from `.claude/hooks/`."""
from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from . import paths

_PATH_TOKEN = re.compile(
    r"(?:docs|templates|openspec|workflow|prompts|scripts|design)/[A-Za-z0-9_\-./<>*]+"
)
_FILE_TOKEN = re.compile(r"^[A-Za-z0-9_.\-]+\.[A-Za-z0-9]{2,5}$")
_WRITE_TOOLS: frozenset[str] = frozenset({"Write", "Edit", "MultiEdit", "NotebookEdit"})
_ADAPTERS: tuple[str, ...] = ("claude-code", "antigravity", "cursor")

DEFAULT_VOLATILE: frozenset[str] = frozenset(
    {
        "workflow-state.json",
        "AGENTS.md",
        "docs/architecture/baseline-status.md",
        "docs/architecture/baseline-manifest.json",
        "docs/architecture/constraint-registry.json",
        "docs/product/BASELINE-INDEX.md",
        "docs/project/toolchain-report.md",
    }
)


@dataclass(frozen=True)
class GuardDecision:
    """Outcome of evaluating a write target against stage boundaries."""

    allowed: bool
    reason: str = ""


def _norm(path: str) -> str:
    return str(path).replace("\\", "/").strip().rstrip("。.）)")


def _reopen_command(step: str, change_id: str | None = None) -> str:
    parts = ["digoo workflow reopen --step", str(step)]
    if change_id:
        parts += ["--change-id", str(change_id)]
    parts += ["--reason", '"<reason>"']
    return " ".join(parts)


def _declared_outputs(row: dict[str, Any], cid: str | None) -> list[str]:
    result: list[str] = []
    entries = list(row.get("outputs") or []) + list(row.get("optional_outputs") or [])
    for entry in entries:
        text = str(entry)
        match = _PATH_TOKEN.search(text)
        if match:
            path = match.group(0)
            if "<change-id>" in path:
                path = (
                    path.replace("<change-id>", cid)
                    if cid
                    else path.split("<change-id>")[0] or "openspec/changes/"
                )
            result.append(_norm(path))
            continue
        parts = text.strip().split()
        if not parts:
            continue
        token = parts[0].strip("`（）(),")
        if _FILE_TOKEN.match(token) and "/" not in token:
            result.append(_norm(token))
    return result


def _matches(rel: str, declared: str) -> bool:
    return rel.startswith(declared) if declared.endswith("/") else rel == declared


def _extract_pending_steps(items: object) -> set[str]:
    result: set[str] = set()
    if not isinstance(items, list):
        return result
    for item in items:
        if isinstance(item, dict):
            step_id = item.get("step_id")
            if step_id:
                result.add(str(step_id))
        elif isinstance(item, str) and item:
            result.add(item)
    return result


def _lane_check(
    rel: str,
    current: str | None,
    completed: set[str],
    pending_steps: set[str],
    stage_ids: list[str],
    cid: str | None,
    by_step: dict[str, dict[str, Any]],
    volatile: set[str],
    reopen_step: str | None = None,
    reopen_cid: str | None = None,
) -> str | None:
    """Return a deny reason for one lane, or None when the write is allowed."""
    target_step = reopen_step or (current or "")
    target_cid = cid if reopen_step is None else reopen_cid
    if current not in stage_ids:
        current_index = len(stage_ids)
    else:
        current_index = stage_ids.index(current)

    def outputs(step_id: str) -> set[str]:
        row = by_step.get(step_id.split("-")[0])
        return set(_declared_outputs(row, cid)) if row else set()

    allowed: set[str] = set()
    for sid in stage_ids[: current_index + 1]:
        allowed.update(outputs(sid))
    future: set[str] = set()
    for sid in stage_ids[current_index + 1 :]:
        future.update(outputs(sid))
    future_only = future - allowed
    if any(_matches(rel, path) for path in future_only):
        if pending_steps:
            waiting = ", ".join(sorted(pending_steps))
            return (
                f"阶段 {current} 处于待评审（{waiting}），禁止写入后续阶段产物：{rel}。"
                " 请先等待用户评审当前阶段；如需修改当前阶段产物，请先运行 "
                f"{_reopen_command(target_step, target_cid)} 撤回评审（reopen），"
                "修改完成后重新运行 digoo workflow request-review 提交评审。"
            )
        return (
            f"阶段 {current} 尚未完成或尚未推进，禁止提前写入后续阶段产物：{rel}。"
            " 请先完成当前阶段并运行 digoo workflow request-review，结束回合等待用户评审。"
        )

    shared = future | outputs(current) if current in stage_ids else future
    completed_outputs: set[str] = set()
    for sid in completed:
        if sid in stage_ids:
            completed_outputs.update(outputs(sid))
    if any(_matches(rel, path) for path in completed_outputs if path not in volatile and path not in shared):
        return (
            f"{rel} 属于已完成阶段 {current} 之前已批准的产物，不能直接改写；"
            '请先运行 digoo workflow reopen --step <stage> --reason "<reason>" 并重新评审。'
        )

    if current and current in pending_steps:
        if any(_matches(rel, path) for path in outputs(current) if path not in volatile):
            return (
                f"阶段 {current} 正在等待用户评审，{rel} 已进入评审范围；"
                f"如需修改，请先运行 {_reopen_command(target_step, target_cid)} 撤回评审（reopen），"
                "修改完成后重新运行 digoo workflow request-review 提交评审。"
            )
    return None


def _check_v2(
    state: dict[str, Any],
    rel: str,
    by_step: dict[str, dict[str, Any]],
    volatile: set[str],
    stages: list[dict[str, Any]],
) -> GuardDecision:
    """Multi-lane boundary check. Any matching lane that allows the write wins."""
    project = state.get("project") or {}
    lanes = state.get("changes") or {}

    project_steps = [
        str(s["id"]) for s in stages if isinstance(s, dict) and s.get("scope") == "project"
    ] or [
        "01-project-bootstrap",
        "02-requirements-analysis",
        "03-project-architecture-baseline",
        "04-proposal-planning",
    ]
    change_steps = [
        str(s["id"]) for s in stages if isinstance(s, dict) and s.get("scope") == "change"
    ] or [
        "05-feature-requirements",
        "06-figma-design-review",
        "07-detailed-design",
        "08-implementation-orchestrator",
        "09-independent-verification",
        "10-acceptance-audit",
    ]

    candidates: list[tuple[str, str | None]] = []
    project_pending = _extract_pending_steps(project.get("pending_approvals"))

    project_outputs: set[str] = set()
    for sid in project_steps:
        row = by_step.get(sid.split("-")[0])
        if row:
            project_outputs.update(_declared_outputs(row, None))
    if any(_matches(rel, path) for path in project_outputs):
        candidates.append(("project", None))

    for cid, lane in lanes.items():
        if not isinstance(lane, dict):
            continue
        if str(lane.get("status", "")).upper() == "ABANDONED":
            continue
        lane_outputs: set[str] = set()
        for sid in change_steps:
            row = by_step.get(sid.split("-")[0])
            if row:
                lane_outputs.update(_declared_outputs(row, cid))
        if any(_matches(rel, path) for path in lane_outputs):
            candidates.append(("change", cid))

    reasons: list[str] = []
    for kind, cid in candidates:
        if kind == "project":
            reason = _lane_check(
                rel,
                project.get("current_step"),
                set(project.get("completed_steps") or []),
                project_pending,
                project_steps,
                None,
                by_step,
                volatile,
            )
        else:
            assert cid is not None
            lane = lanes[cid]
            lane_pending = _extract_pending_steps(lane.get("pending_approvals"))
            pending = lane_pending | project_pending
            reopen_step: str | None = None
            reopen_cid: str | None = cid
            lane_cur = lane.get("current_step")
            if project_pending and lane_cur not in lane_pending:
                # A project-lane review freezes every change lane's current
                # artifacts, because the project prefix is not settled yet.
                if isinstance(lane_cur, str) and lane_cur:
                    pending.add(lane_cur)
                proj_cur = project.get("current_step")
                reopen_step = (
                    proj_cur
                    if isinstance(proj_cur, str) and proj_cur in project_pending
                    else sorted(project_pending)[0]
                )
                reopen_cid = None
            reason = _lane_check(
                rel,
                lane_cur,
                set(lane.get("completed_steps") or []),
                pending,
                change_steps,
                cid,
                by_step,
                volatile,
                reopen_step=reopen_step,
                reopen_cid=reopen_cid,
            )
        if reason is None:
            return GuardDecision(True)
        reasons.append(reason)

    if reasons:
        return GuardDecision(False, reasons[0])
    return GuardDecision(True)


def _under_amendment_paths(root: Path) -> set[str]:
    """Files whose baseline domain is currently open for amendment."""
    mpath = root / "docs" / "architecture" / "baseline-manifest.json"
    if not mpath.is_file():
        return set()
    try:
        manifest = json.loads(mpath.read_text(encoding="utf-8"))
    except Exception:
        return set()
    if not isinstance(manifest, dict) or manifest.get("status") != "UNDER_AMENDMENT":
        return set()
    result: set[str] = set()
    domains = manifest.get("domains") or {}
    if not isinstance(domains, dict):
        return set()
    for cfg in domains.values():
        if not isinstance(cfg, dict) or cfg.get("status") != "UNDER_AMENDMENT":
            continue
        for item in cfg.get("files") or []:
            if not isinstance(item, dict):
                continue
            path = _norm(str(item.get("path", "")))
            if path:
                result.add(path)
    arch_cfg = domains.get("architecture")
    if isinstance(arch_cfg, dict) and arch_cfg.get("status") == "UNDER_AMENDMENT":
        result.add("docs/architecture/code-layout.json")
    return result


def evaluate_write(target_path: str | Path, proj_root: Path) -> GuardDecision:
    """Evaluate whether writing `target_path` inside `proj_root` crosses stage boundaries."""
    if not str(target_path).strip():
        return GuardDecision(True)

    root = Path(proj_root).resolve()
    target = Path(target_path)
    target = (root / target).resolve() if not target.is_absolute() else target.resolve()
    try:
        rel = target.relative_to(root).as_posix()
    except ValueError:
        return GuardDecision(True)

    from . import state_store

    try:
        layout = state_store.detect_layout(root)
    except state_store.StateConflictError as exc:
        return GuardDecision(False, str(exc))
    if layout == "missing":
        return GuardDecision(True)

    if rel == "workflow-state.json" or rel == "workflow/state" or rel.startswith("workflow/state/"):
        return GuardDecision(
            False,
            "workflow-state.json 与 workflow/state/** 只能由 digoo workflow 命令写入；禁止直接编辑状态文件。",
        )

    try:
        state = state_store.load_state(root)
    except Exception:
        marker = state_store.SPLIT_PROJECT_REL if layout == "split" else state_store.LEGACY_STATE_REL
        return GuardDecision(
            False,
            f"{marker} 无法解析；在修复状态文件前禁止写入任何受治理产物。",
        )
    if not isinstance(state, dict):
        marker = state_store.SPLIT_PROJECT_REL if layout == "split" else state_store.LEGACY_STATE_REL
        return GuardDecision(
            False,
            f"{marker} 格式无效；在修复状态文件前禁止写入任何受治理产物。",
        )

    if rel in _under_amendment_paths(root):
        return GuardDecision(True)

    try:
        stages_path = paths.toolkit_asset("process/WORKFLOW-STAGES.json")
        contract_path = paths.toolkit_asset("process/STEP-ARTIFACT-CONTRACTS.json")
        stages = json.loads(stages_path.read_text(encoding="utf-8"))["stages"]
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
    except Exception:
        return GuardDecision(True)

    if not isinstance(stages, list) or not isinstance(contract, dict):
        return GuardDecision(True)

    order = [s["id"] for s in stages if isinstance(s, dict) and "id" in s]
    scope_by_id = {
        str(s.get("id")): str(s.get("scope") or "")
        for s in stages
        if isinstance(s, dict)
    }
    by_step = {
        str(row.get("step")): row
        for row in contract.get("steps", [])
        if isinstance(row, dict)
    }
    volatile = set(DEFAULT_VOLATILE)
    volatile.update(
        _norm(x)
        for x in (contract.get("handoff_policy") or {}).get("volatile_artifacts", [])
        if isinstance(x, str)
    )

    if (
        str(state.get("state_schema_version")) in ("2.0", "3.0")
        and isinstance(state.get("project"), dict)
        and isinstance(state.get("changes"), dict)
    ):
        return _check_v2(state, rel, by_step, volatile, stages)

    current = state.get("current_step")
    if current not in order:
        return GuardDecision(True)
    cid = state.get("active_change_id") or ""
    completed = set(state.get("completed_steps") or [])
    pending_steps = _extract_pending_steps(state.get("pending_approvals"))
    current_index = order.index(current)

    allowed: set[str] = set()
    for sid in order[: current_index + 1]:
        row = by_step.get(sid.split("-")[0])
        if row:
            allowed.update(_declared_outputs(row, cid))
    future_paths: set[str] = set()
    for sid in order[current_index + 1 :]:
        row = by_step.get(sid.split("-")[0])
        if row:
            future_paths.update(_declared_outputs(row, cid))
    current_outputs: set[str] = set()
    current_row = by_step.get(current.split("-")[0])
    if current_row:
        current_outputs.update(_declared_outputs(current_row, cid))

    future_only = future_paths - allowed
    if any(_matches(rel, path) for path in future_only):
        if pending_steps:
            waiting = ", ".join(sorted(pending_steps))
            reopen_cid = cid if scope_by_id.get(current) == "change" else None
            reason = (
                f"阶段 {current} 处于待评审（{waiting}），禁止写入后续阶段产物：{rel}。"
                " 请先等待用户评审当前阶段；如需修改当前阶段产物，请先运行 "
                f"{_reopen_command(current, reopen_cid)} 撤回评审（reopen），"
                "修改完成后重新运行 digoo workflow request-review 提交评审。"
            )
        else:
            reason = (
                f"阶段 {current} 尚未完成或尚未推进，禁止提前写入后续阶段产物：{rel}。"
                " 请先完成当前阶段并运行 digoo workflow request-review，结束回合等待用户评审。"
            )
        return GuardDecision(False, reason)

    shared_artifacts = future_paths | current_outputs
    completed_outputs: set[str] = set()
    for sid in order:
        if sid not in completed:
            continue
        row = by_step.get(sid.split("-")[0])
        if row:
            completed_outputs.update(_declared_outputs(row, cid))
    if any(
        _matches(rel, path)
        for path in completed_outputs
        if path not in volatile and path not in shared_artifacts
    ):
        return GuardDecision(
            False,
            f"{rel} 属于已完成阶段 {current} 之前已批准的产物，不能直接改写；"
            '请先运行 digoo workflow reopen --step <stage> --reason "<reason>" 并重新评审。',
        )

    if current in pending_steps:
        if any(_matches(rel, path) for path in current_outputs if path not in volatile):
            reopen_cid = cid if scope_by_id.get(current) == "change" else None
            return GuardDecision(
                False,
                f"阶段 {current} 正在等待用户评审，{rel} 已进入评审范围；"
                f"如需修改，请先运行 {_reopen_command(current, reopen_cid)} 撤回评审（reopen），"
                "修改完成后重新运行 digoo workflow request-review 提交评审。",
            )

    return GuardDecision(True)


def run_guard(argv: list[str], *, stdin_text: str | None = None) -> int:
    """CLI handler for `digoo guard`."""
    parser = argparse.ArgumentParser(
        prog="digoo guard",
        description=(
            "Stage-boundary write guard for agent tool-use hooks. "
            "Live PreToolUse enforcement is currently implemented for --adapter claude-code; "
            "antigravity and cursor adapters are pass-through no-ops."
        ),
    )
    parser.add_argument(
        "--adapter",
        choices=_ADAPTERS,
        default="claude-code",
        help="Hook payload adapter format (default: claude-code).",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Project root directory (default: payload cwd or detected project root).",
    )
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 0

    if args.adapter in ("antigravity", "cursor"):
        return 0

    raw_stdin = stdin_text if stdin_text is not None else sys.stdin.read()
    if not raw_stdin or not raw_stdin.strip():
        return 0
    try:
        payload = json.loads(raw_stdin)
    except Exception:
        return 0
    if not isinstance(payload, dict):
        return 0
    if payload.get("tool_name") not in _WRITE_TOOLS:
        return 0

    tool_input = payload.get("tool_input")
    if not isinstance(tool_input, dict):
        return 0
    raw_target = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not isinstance(raw_target, str) or not raw_target.strip():
        return 0

    raw_cwd = payload.get("cwd")
    payload_cwd = Path(raw_cwd) if isinstance(raw_cwd, str) and raw_cwd.strip() else None
    proj_root = paths.project_root(explicit=args.root, cwd=payload_cwd)

    decision = evaluate_write(raw_target, proj_root)
    if not decision.allowed:
        print(
            json.dumps(
                {
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": decision.reason,
                    }
                },
                ensure_ascii=False,
            )
        )
    return 0
