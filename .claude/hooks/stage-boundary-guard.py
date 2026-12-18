#!/usr/bin/env python3
"""PreToolUse hook: stop writes that cross the current review boundary.

Reads Claude Code hook JSON on stdin. Denies Write/Edit/MultiEdit/NotebookEdit
when the target is:
  - workflow-state.json (state may only be written by scripts/workflow.py),
  - an artifact declared as an output of a stage after the current stage,
  - an artifact declared by an already completed stage (unless it is explicitly
    volatile, e.g. machine-managed state or a generated index), or
  - an artifact of the current stage while its review is pending.

All other writes are allowed (no output, exit 0).
Deliberately conservative: unknown tools, missing state or unreadable contracts
are left to the normal permission system. Bash-driven writes are not intercepted.
"""
import json
import re
import sys
from pathlib import Path

PATH_TOKEN = re.compile(r'(?:docs|templates|openspec|workflow|prompts|scripts|design)/[A-Za-z0-9_\-./<>*]+')
FILE_TOKEN = re.compile(r'^[A-Za-z0-9_.\-]+\.[A-Za-z0-9]{2,5}$')
DEFAULT_VOLATILE = {
    'workflow-state.json',
    'AGENTS.md',
    'docs/architecture/baseline-status.md',
    'docs/architecture/baseline-manifest.json',
    'docs/architecture/constraint-registry.json',
    'docs/product/BASELINE-INDEX.md',
    'docs/project/toolchain-report.md',
}


def deny(reason: str) -> int:
    print(json.dumps({
        "hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": reason,
        }
    }, ensure_ascii=False))
    return 0


def norm(path: str) -> str:
    return str(path).replace('\\', '/').strip().rstrip('。.）)')


def reopen_command(step: str, change_id: str | None = None) -> str:
    parts = ['python scripts/workflow.py reopen --step', str(step)]
    if change_id:
        parts += ['--change-id', str(change_id)]
    parts += ['--reason', '"<reason>"']
    return ' '.join(parts)


def declared_outputs(row, cid):
    paths = []
    entries = list(row.get('outputs', [])) + list(row.get('optional_outputs', []))
    for entry in entries:
        text = str(entry)
        match = PATH_TOKEN.search(text)
        if match:
            path = match.group(0)
            if '<change-id>' in path:
                path = path.replace('<change-id>', cid) if cid else path.split('<change-id>')[0] or 'openspec/changes/'
            paths.append(norm(path))
            continue
        token = text.strip().split()[0].strip('`（）(),')
        if FILE_TOKEN.match(token) and '/' not in token:
            paths.append(norm(token))
    return paths


def _lane_check(rel, current, completed, pending_steps, stage_ids, cid, by_step, volatile,
                reopen_step=None, reopen_cid=None):
    """Return a deny reason for one lane, or None when the write is allowed."""
    target_step = reopen_step or current
    target_cid = cid if reopen_step is None else reopen_cid
    if current not in stage_ids:
        current_index = len(stage_ids)
    else:
        current_index = stage_ids.index(current)

    def outputs(step_id):
        row = by_step.get(step_id.split('-')[0])
        return set(declared_outputs(row, cid)) if row else set()

    def matches(path):
        return rel.startswith(path) if path.endswith('/') else rel == path

    allowed = set()
    for sid in stage_ids[:current_index + 1]:
        allowed.update(outputs(sid))
    future = set()
    for sid in stage_ids[current_index + 1:]:
        future.update(outputs(sid))
    future_only = future - allowed
    if any(matches(path) for path in future_only):
        if pending_steps:
            waiting = ', '.join(str(x) for x in sorted(pending_steps))
            return (f'阶段 {current} 处于待评审（{waiting}），禁止写入后续阶段产物：{rel}。'
                    ' 请先等待用户评审当前阶段；如需修改当前阶段产物，请先运行 '
                    f'{reopen_command(target_step, target_cid)} 撤回评审（reopen），'
                    '修改完成后重新运行 workflow.py request-review 提交评审。')
        return (f'阶段 {current} 尚未完成或尚未推进，禁止提前写入后续阶段产物：{rel}。'
                ' 请先完成当前阶段并运行 workflow.py request-review，结束回合等待用户评审。')

    shared = future | outputs(current) if current in stage_ids else future
    completed_outputs = set()
    for sid in completed:
        if sid in stage_ids:
            completed_outputs.update(outputs(sid))
    if any(matches(path) for path in completed_outputs if path not in volatile and path not in shared):
        return (f'{rel} 属于已完成阶段 {current} 之前已批准的产物，不能直接改写；'
                '请先运行 workflow.py reopen --step <stage> --reason <reason> 并重新评审。')

    if current in pending_steps:
        if any(matches(path) for path in outputs(current) if path not in volatile):
            return (f'阶段 {current} 正在等待用户评审，{rel} 已进入评审范围；'
                    f'如需修改，请先运行 {reopen_command(target_step, target_cid)} 撤回评审（reopen），'
                    '修改完成后重新运行 workflow.py request-review 提交评审。')
    return None


def check_v2(state, rel, by_step, volatile):
    """Multi-lane boundary check. Any matching lane that allows the write wins."""
    project = state.get('project') or {}
    lanes = state.get('changes') or {}
    project_steps = ['01-project-bootstrap', '02-requirements-analysis',
                     '03-project-architecture-baseline', '04-proposal-planning']
    change_steps = ['05-feature-requirements', '06-figma-design-review',
                    '07-detailed-design', '08-implementation-orchestrator',
                    '09-independent-verification', '10-acceptance-audit']
    candidates = []
    project_pending = {x.get('step_id') if isinstance(x, dict) else x
                       for x in (project.get('pending_approvals') or [])}
    project_outputs = set()
    for sid in project_steps:
        row = by_step.get(sid.split('-')[0])
        if row:
            project_outputs.update(declared_outputs(row, None))
    if any(rel.startswith(path) if path.endswith('/') else rel == path for path in project_outputs):
        candidates.append(('project', None))
    for cid, lane in lanes.items():
        if str(lane.get('status', '')).upper() == 'ABANDONED':
            continue
        lane_outputs = set()
        for sid in change_steps:
            row = by_step.get(sid.split('-')[0])
            if row:
                lane_outputs.update(declared_outputs(row, cid))
        if any(rel.startswith(path) if path.endswith('/') else rel == path for path in lane_outputs):
            candidates.append(('change', cid))

    reasons = []
    for kind, cid in candidates:
        if kind == 'project':
            reason = _lane_check(rel, project.get('current_step'), set(project.get('completed_steps') or []),
                                 project_pending, project_steps, None, by_step, volatile)
        else:
            lane = lanes[cid]
            lane_pending = {x.get('step_id') if isinstance(x, dict) else x
                            for x in (lane.get('pending_approvals') or [])}
            pending = lane_pending | project_pending
            reopen_step = None
            reopen_cid = cid
            if project_pending and lane.get('current_step') not in lane_pending:
                # A project-lane review freezes every change lane's current
                # artifacts, because the project prefix is not settled yet.
                pending.add(lane.get('current_step'))
                proj_cur = project.get('current_step')
                reopen_step = proj_cur if proj_cur in project_pending else sorted(project_pending)[0]
                reopen_cid = None
            reason = _lane_check(rel, lane.get('current_step'), set(lane.get('completed_steps') or []),
                                 pending, change_steps, cid, by_step, volatile,
                                 reopen_step=reopen_step, reopen_cid=reopen_cid)
        if reason is None:
            return 0
        reasons.append(reason)
    if reasons:
        return deny(reasons[0])
    # A path that belongs to no declared lane output is left to the permission system.
    return 0


def under_amendment_paths(root: Path) -> set[str]:
    """Files whose baseline domain is currently open for amendment.

    Baseline governance requires editing frozen domain files while an amendment
    is open; those files are declared outputs of completed stage 03, so the
    completed-stage rule would otherwise block the documented BCR flow. Exempt
    only files declared by domains that are themselves UNDER_AMENDMENT, plus
    the architecture code layout companion file.
    """
    mpath = root / 'docs/architecture/baseline-manifest.json'
    if not mpath.is_file():
        return set()
    try:
        manifest = json.loads(mpath.read_text(encoding='utf-8'))
    except Exception:
        return set()
    if manifest.get('status') != 'UNDER_AMENDMENT':
        return set()
    paths = set()
    domains = manifest.get('domains') or {}
    for cfg in domains.values():
        if not isinstance(cfg, dict) or cfg.get('status') != 'UNDER_AMENDMENT':
            continue
        for item in cfg.get('files') or []:
            path = norm(str(item.get('path', '')))
            if path:
                paths.add(path)
    if isinstance(domains.get('architecture'), dict) and domains['architecture'].get('status') == 'UNDER_AMENDMENT':
        paths.add('docs/architecture/code-layout.json')
    return paths


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except Exception:
        return 0
    if payload.get('tool_name') not in ('Write', 'Edit', 'MultiEdit', 'NotebookEdit'):
        return 0
    tool_input = payload.get('tool_input') or {}
    raw = tool_input.get('file_path') or tool_input.get('notebook_path') or ''
    if not raw:
        return 0

    root = Path(payload.get('cwd') or '.').resolve()
    state_path = root / 'workflow-state.json'
    if not state_path.is_file():
        return 0
    try:
        state = json.loads(state_path.read_text(encoding='utf-8'))
    except Exception:
        return deny('workflow-state.json 无法解析；在修复状态文件前禁止写入任何受治理产物。')

    target = Path(raw)
    target = (root / target).resolve() if not target.is_absolute() else target.resolve()
    try:
        rel = target.relative_to(root).as_posix()
    except ValueError:
        return 0

    if rel in under_amendment_paths(root):
        return 0

    if rel == 'workflow-state.json':
        return deny('workflow-state.json 只能由 scripts/workflow.py 命令写入；禁止直接编辑状态文件。')

    try:
        stages = json.loads((root / 'process/WORKFLOW-STAGES.json').read_text(encoding='utf-8'))['stages']
        contract = json.loads((root / 'process/STEP-ARTIFACT-CONTRACTS.json').read_text(encoding='utf-8'))
    except Exception:
        return 0
    order = [s['id'] for s in stages]
    scope_by_id = {
        str(s.get('id')): str(s.get('scope') or '')
        for s in stages
        if isinstance(s, dict)
    }
    by_step = {str(row.get('step')): row for row in contract.get('steps', [])}
    volatile = set(DEFAULT_VOLATILE)
    volatile.update(norm(x) for x in (contract.get('handoff_policy') or {}).get('volatile_artifacts', []) if isinstance(x, str))
    if str(state.get('state_schema_version')) == '2.0' and isinstance(state.get('project'), dict) and isinstance(state.get('changes'), dict):
        return check_v2(state, rel, by_step, volatile)
    current = state.get('current_step')
    if current not in order:
        return 0
    cid = state.get('active_change_id') or ''
    completed = set(state.get('completed_steps') or [])
    pending_steps = {x.get('step_id') if isinstance(x, dict) else x for x in (state.get('pending_approvals') or [])}
    current_index = order.index(current)

    def matches(declared: str) -> bool:
        if declared.endswith('/'):
            return rel.startswith(declared)
        return rel == declared

    # 1. Never write a future stage's declared output ahead of its stage.
    # A path also declared by an earlier/current stage is a shared artifact,
    # not a future-only artifact (e.g. design.md by 05/07).
    allowed = set()
    for sid in order[:current_index + 1]:
        row = by_step.get(sid.split('-')[0])
        if row:
            allowed.update(declared_outputs(row, cid))
    future_paths = set()
    for sid in order[current_index + 1:]:
        row = by_step.get(sid.split('-')[0])
        if row:
            future_paths.update(declared_outputs(row, cid))
    current_outputs = set()
    current_row = by_step.get(current.split('-')[0])
    if current_row:
        current_outputs.update(declared_outputs(current_row, cid))
    future_only = future_paths - allowed
    if any(matches(path) for path in future_only):
        if pending_steps:
            waiting = ', '.join(str(x) for x in sorted(pending_steps))
            reopen_cid = cid if scope_by_id.get(current) == 'change' else None
            reason = (f'阶段 {current} 处于待评审（{waiting}），禁止写入后续阶段产物：{rel}。'
                      ' 请先等待用户评审当前阶段；如需修改当前阶段产物，请先运行 '
                      f'{reopen_command(current, reopen_cid)} 撤回评审（reopen），'
                      '修改完成后重新运行 workflow.py request-review 提交评审。')
        else:
            reason = f'阶段 {current} 尚未完成或尚未推进，禁止提前写入后续阶段产物：{rel}。'
            reason += ' 请先完成当前阶段并运行 workflow.py request-review，结束回合等待用户评审。'
        return deny(reason)

    # 2. Approved stage artifacts are read-only until that stage is reopened.
    # Shared artifacts (also declared by the current or a later stage) are
    # intentionally writable by their later owner; their handoff is mutable.
    shared_artifacts = future_paths | current_outputs
    completed_outputs = set()
    for sid in order:
        if sid not in completed:
            continue
        row = by_step.get(sid.split('-')[0])
        if row:
            completed_outputs.update(declared_outputs(row, cid))
    if any(matches(path) for path in completed_outputs if path not in volatile and path not in shared_artifacts):
        return deny(f'{rel} 属于已完成阶段 {current} 之前已批准的产物，不能直接改写；请先运行 workflow.py reopen --step <stage> --reason <reason> 并重新评审。')

    # 3. While a review is pending, the reviewed stage's artifacts are frozen.
    if current in pending_steps:
        if any(matches(path) for path in current_outputs if path not in volatile):
            reopen_cid = cid if scope_by_id.get(current) == 'change' else None
            return deny(
                f'阶段 {current} 正在等待用户评审，{rel} 已进入评审范围；'
                f'如需修改，请先运行 {reopen_command(current, reopen_cid)} 撤回评审（reopen），'
                '修改完成后重新运行 workflow.py request-review 提交评审。'
            )

    return 0


if __name__ == '__main__':
    raise SystemExit(main())
