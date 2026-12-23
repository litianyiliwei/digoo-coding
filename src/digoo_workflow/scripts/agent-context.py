#!/usr/bin/env python3
"""Print the minimal context bundle for a workflow stage.

Usage:
  digoo agent-context --stage 02
  digoo agent-context --stage 05 --change <change-id>
"""
import csv
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
CONTRACTS = _digoo_paths.toolkit_asset('process/STEP-ARTIFACT-CONTRACTS.json')

STAGE_TEMPLATE_PHASES = {
    '01': {'Project initialization'},
    '02': {'Requirements business analysis', 'Product requirements'},
    '03': {'Project overall architecture design', 'Project baseline governance'},
    '04': {'Proposal breakdown'},
    '05': {'Proposal-level requirements analysis', 'Proposal-level requirements analysis/baseline impact'},
    '06': {'UI design'},
    '07': {'API design', 'Backend design', 'Interface design', 'Feature detailed design', 'Traceability design', 'Test design'},
    '08': {'Development verification'},
    '09': {'Independent verification'},
    '10': {'Acceptance'},
}

_SCRIPT_CMD_MAP = {
    'workflow.py': 'digoo workflow',
    'next-step.py': 'digoo next-step',
    'agent-context.py': 'digoo agent-context',
    'baseline-governance.py': 'digoo baseline',
    'code-context.py': 'digoo code-context',
    'stage08-init.py': 'digoo stage08-init',
    'update-capabilities.py': 'digoo update-capabilities',
    'run-quality-gates.py': 'digoo run-quality-gates',
    'stage-io-report.py': 'digoo stage-io-report',
    'render-handoff.py': 'digoo gen handoff',
    'implementation-snapshot.py': 'digoo gen snapshot',
    'gen-baseline-index.py': 'digoo gen baseline-index',
    'gen-stage-evidence.py': 'digoo gen stage-evidence',
    'gen-traceability.py': 'digoo gen traceability',
    'gen-verification-bundle.py': 'digoo gen verification-bundle',
    'gen-acceptance.py': 'digoo gen acceptance',
}

_PY_SCRIPT_RE = re.compile(r'(?:\bpython3?\s+)?scripts/([A-Za-z0-9_\-]+\.py)\b')
_TEMPLATE_REF_RE = re.compile(r'\btemplates/([A-Za-z0-9_\-./]+)')
_PROCESS_REF_RE = re.compile(r'\bprocess/([A-Za-z0-9_\-.]+)')


def _render_cli_text(text: str) -> str:
    """Rewrite legacy workspace-relative script/template/process paths to `digoo` CLI commands."""
    def _repl_script(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in _SCRIPT_CMD_MAP:
            return _SCRIPT_CMD_MAP[name]
        if name.startswith('check-') and name.endswith('.py'):
            return f"digoo check {name[len('check-'):-3]}"
        return f"digoo {name[:-3]}"

    rendered = _PY_SCRIPT_RE.sub(_repl_script, str(text))
    rendered = _TEMPLATE_REF_RE.sub(lambda m: f"digoo template show {m.group(1)}", rendered)
    rendered = _PROCESS_REF_RE.sub(lambda m: f"digoo doc show {m.group(1)}", rendered)
    return rendered


def collect_stage_templates(step: str) -> list[str]:
    """Return deduplicated template relative paths for the given stage from OUTPUT-TEMPLATE-MATRIX.csv."""
    step_code = str(step).zfill(2)
    phases = STAGE_TEMPLATE_PHASES.get(step_code)
    if not phases:
        return []
    try:
        matrix_path = _digoo_paths.toolkit_asset('process/OUTPUT-TEMPLATE-MATRIX.csv')
    except (ValueError, FileNotFoundError):
        return []
    seen: list[str] = []
    for row in _load_csv_rows_quiet(matrix_path):
        phase = (row.get('phase') or '').strip()
        if phase not in phases:
            continue
        raw_path = (row.get('template_path') or '').strip()
        for cand in [x.strip() for x in raw_path.split(';') if x.strip()]:
            if cand.startswith('templates/'):
                rel = cand[len('templates/'):]
                if rel not in seen:
                    seen.append(rel)
    return seen

RESIDENT = {
    '03': [
        'docs/product/BASELINE-BRIEF.md',
        'docs/product/role-permission-matrix.csv',
        'docs/product/change-sizing.md',
        'docs/product/decisions.md',
        'docs/product/assumptions.md',
        'docs/product/id-conventions.md',
    ],
    '04': [
        'docs/product/BASELINE-BRIEF.md',
        'docs/product/change-sizing.md',
        'docs/product/decisions.md',
        'docs/product/assumptions.md',
        'docs/product/lessons.md',
        'docs/product/id-conventions.md',
    ],
    '05': [
        'docs/product/BASELINE-BRIEF.md',
        'docs/product/change-sizing.md',
        'docs/product/role-permission-matrix.csv',
        'docs/product/decisions.md',
        'docs/product/assumptions.md',
        'docs/product/lessons.md',
        'docs/product/id-conventions.md',
    ],
    '10': [
        'docs/product/BASELINE-BRIEF.md',
        'docs/product/change-sizing.md',
        'docs/product/lessons.md',
        'docs/product/acceptance-policy.md',
    ],
}

PATH_RE = re.compile(r'(?:docs|openspec|scripts|prompts|templates|workflow|\.claude)/[A-Za-z0-9_\-./<>*#]+')


def _strip_long_parens(text: str, *, max_paren_len: int = 60) -> str:
    """Drop long parenthetical explanations in compact mode while keeping short tags."""
    out: list[str] = []
    i = 0
    n = len(text)
    while i < n:
        if text[i] == '(':
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if text[j] == '(':
                    depth += 1
                elif text[j] == ')':
                    depth -= 1
                j += 1
            segment = text[i:j]
            if depth == 0 and len(segment) > max_paren_len:
                if out and out[-1].endswith(' '):
                    out[-1] = out[-1].rstrip(' ')
            else:
                out.append(segment)
            i = j
        else:
            out.append(text[i])
            i += 1
    return re.sub(r'\s{2,}', ' ', ''.join(out)).strip()


def _output_primary_head(rendered: str) -> str:
    """Return the primary artifact path/label before any parenthetical note."""
    return rendered.split(' (', 1)[0].strip()


def _lite_optional_matches(text: str) -> list[str]:
    """Return OPTIONAL_ARTIFACTS entries matched on path/word boundaries."""
    return gm.optional_artifact_matches(text)


def _is_lite_optional_output(rendered: str) -> bool:
    """Match LITE_OPTIONAL_ARTIFACTS only against the declared output path, not prose notes."""
    head = _output_primary_head(rendered)
    return bool(_lite_optional_matches(head))


def _is_lite_optional_token(token: str) -> bool:
    return bool(_lite_optional_matches(token))


LITE_CONSOLIDATED_SPLIT_FALLBACKS = {
    'docs/product/requirements.md': (
        'docs/product/requirements-analysis.md',
        'docs/product/workflows.md',
    ),
    'docs/product/domain-model.csv': (
        'docs/product/data-objects.csv',
        'docs/product/role-permission-matrix.csv',
    ),
    'docs/architecture/architecture.md': (
        'docs/architecture/system-context.md',
        'docs/architecture/logical-erd.md',
        'docs/architecture/data-flows.md',
    ),
    'docs/architecture/conventions.md': (
        'docs/architecture/api-conventions.md',
        'docs/architecture/frontend-conventions.md',
        'docs/architecture/test-strategy.md',
        'docs/architecture/technology-decisions.md',
    ),
}


def load_stage(stage):
    data = json.loads(CONTRACTS.read_text(encoding='utf-8'))
    for row in data.get('steps', []):
        if row.get('step', '').lstrip('0') == stage.lstrip('0'):
            return row
    return None


def check_path(raw, change_id):
    token = raw.split('#', 1)[0].rstrip('。，、；:：)')
    if token.startswith(('design/', 'specs/', 'prompts/', '.claude/', 'scripts/')):
        return token, None
    if token.startswith(('templates/', 'process/')):
        try:
            target = _digoo_paths.toolkit_asset(token)
            return token, target.is_dir() if token.endswith('/') else target.is_file()
        except (ValueError, FileNotFoundError):
            return token, None
    if '<change-id>' in token:
        if not change_id:
            return token, None
        token = token.replace('<change-id>', change_id)
    if '*' in token or token.startswith('openspec/specs'):
        return token, None
    target = ROOT / token
    if token.endswith('/'):
        return token, target.is_dir()
    return token, target.is_file()


def current_layout_strategy():
    layout = ROOT / 'docs/architecture/code-layout.json'
    if not layout.is_file():
        return None
    try:
        data = json.loads(layout.read_text(encoding='utf-8'))
        value = data.get('strategy') if isinstance(data, dict) else None
        return value.strip() if isinstance(value, str) and value.strip() else None
    except Exception:
        return None


def _load_json_quiet(path):
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _load_csv_rows_quiet(path):
    if not path.is_file():
        return []
    try:
        with path.open(newline='', encoding='utf-8-sig') as handle:
            return list(csv.DictReader(handle))
    except Exception:
        return []


def extract_id_slices(root: Path, raw_ids: str, change_id: str | None = None) -> list[tuple[str, list[str]]]:
    """Extract only matching rows/sections for the requested IDs from baseline & Change artifacts."""
    ids = [tok.strip() for tok in re.split(r"[,;\s]+", raw_ids or "") if tok.strip()]
    if not ids:
        return []
    id_patterns = [(tid, re.compile(r"(?<![A-Za-z0-9_-])" + re.escape(tid) + r"(?![A-Za-z0-9_-])")) for tid in ids]
    candidates = [
        "docs/product/requirements.md",
        "docs/product/domain-model.csv",
        "docs/product/workflows.md",
        "docs/product/data-objects.csv",
        "docs/product/business-rules.md",
        "docs/product/role-permission-matrix.csv",
        "docs/product/open-questions.md",
        "docs/architecture/architecture.md",
        "docs/architecture/conventions.md",
        "docs/architecture/data-flows.md",
        "docs/architecture/logical-erd.md",
        "docs/architecture/constraint-registry.json",
    ]
    if change_id:
        candidates.extend([
            f"openspec/changes/{change_id}/design/user-stories.md",
            f"openspec/changes/{change_id}/design/figma-audit.md",
            f"openspec/changes/{change_id}/design/ui-actions.csv",
            f"openspec/changes/{change_id}/design/test-cases.csv",
        ])
    results: list[tuple[str, list[str]]] = []
    for rel in candidates:
        path = root / rel
        if not path.is_file():
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        if not lines:
            continue
        matched: list[str] = []
        if path.suffix.lower() == ".csv":
            header = lines[0]
            hits = [ln for ln in lines[1:] if any(rx.search(ln) for _, rx in id_patterns)]
            if hits:
                matched = [header] + hits
        elif path.suffix.lower() == ".json":
            text = "\n".join(lines)
            try:
                doc = json.loads(text)
            except ValueError:
                doc = None
            if isinstance(doc, dict) and isinstance(doc.get("constraints"), list):
                hits = [
                    json.dumps(item, ensure_ascii=False)
                    for item in doc["constraints"]
                    if isinstance(item, dict) and any(rx.search(str(item.get("id", ""))) for _, rx in id_patterns)
                ]
                matched = hits
        else:
            # Markdown: capture matching heading blocks (## / ###) or matching table rows with their header.
            in_block = False
            block_level = 0
            last_table_header: list[str] = []
            emitted_header = False
            for idx, ln in enumerate(lines):
                heading = re.match(r"^(#{2,4})\s+(.*)$", ln)
                if heading:
                    lvl = len(heading.group(1))
                    if in_block and lvl <= block_level:
                        in_block = False
                    if any(rx.search(heading.group(2)) for _, rx in id_patterns):
                        in_block = True
                        block_level = lvl
                        matched.append(ln)
                        continue
                if in_block:
                    matched.append(ln)
                    continue
                stripped = ln.strip()
                if stripped.startswith("|"):
                    if idx + 1 < len(lines) and re.match(r"^\|\s*:?-{3,}", lines[idx + 1].strip()):
                        last_table_header = [ln, lines[idx + 1]]
                        emitted_header = False
                        continue
                    if re.match(r"^\|\s*:?-{3,}", stripped):
                        continue
                    if any(rx.search(ln) for _, rx in id_patterns):
                        if last_table_header and not emitted_header:
                            matched.extend(last_table_header)
                            emitted_header = True
                        matched.append(ln)
                else:
                    last_table_header = []
                    emitted_header = False
        if matched:
            results.append((rel, matched))
    return results


def discover_change_ids(root: Path, change_id: str | None) -> list[str]:
    """Auto-discover referenced baseline IDs (FLOW/NODE/DO/BR/ROLE) from active Change docs."""
    if not change_id:
        return []
    change_dir = root / "openspec" / "changes" / change_id
    sources = [
        change_dir / "proposal.md",
        change_dir / "design" / "user-stories.md",
    ]
    found: list[str] = []
    seen: set[str] = set()
    id_re = re.compile(r"\b(?:FLOW-\d{3}|NODE-\d{3}-\d{2}|DO-\d{3}|BR-\d{3}|ROLE-\d{3})\b")
    for src in sources:
        if not src.is_file():
            continue
        text = src.read_text(encoding="utf-8", errors="replace")
        for match in id_re.findall(text):
            if match not in seen:
                seen.add(match)
                found.append(match)
                if len(found) >= 12:
                    return found
    return found


def collect_active_lessons(root: Path, limit: int = 5) -> list[str]:
    """Extract up to ``limit`` real LESSON-xxx entries from docs/product/lessons.md."""
    path = root / "docs" / "product" / "lessons.md"
    if not path.is_file():
        return []
    items: list[str] = []
    placeholder_re = re.compile(r"\b(?:PENDING|TODO|TBD)\b|待补充|待填写", re.I)
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line.startswith("|") or "LESSON-" not in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells or not re.fullmatch(r"LESSON-\d{3,}", cells[0]):
            continue
        summary = " — ".join(c for c in cells[1:3] if c)
        if not summary or placeholder_re.search(summary):
            continue
        items.append(f"`{cells[0]}` {summary}")
        if len(items) >= limit:
            break
    return items


def collect_stage_checklist(step):
    """Extract only the current stage's rows from QUESTION-COVERAGE-CHECKLIST.md."""
    step_prefix = f'{str(step).zfill(2)}-'
    try:
        checklist = _digoo_paths.toolkit_asset('process/QUESTION-COVERAGE-CHECKLIST.md')
    except (ValueError, FileNotFoundError):
        return []
    if not checklist.is_file():
        return []
    items = []
    for raw in checklist.read_text(encoding='utf-8').splitlines():
        line = raw.strip()
        if not line.startswith('|'):
            continue
        cells = [c.strip() for c in line.strip('|').split('|')]
        if len(cells) >= 4 and cells[0].startswith(step_prefix):
            items.append((cells[0], cells[1], cells[3]))
    return items


_STAGE03_SIGNAL_RULES = (
    ('multi-tenant isolation & cross-tenant views', re.compile(r'multi[- ]?tenant|tenant|saas|多租户|租户|合作社|多组织|多基地', re.I)),
    ('idempotency, locking & post-commit Outbox/events', re.compile(r'payment|pay\b|order|approval|workflow|idempot|outbox|支付|下单|订单|审批|幂等|防重|结算|库存', re.I)),
    ('file authz (pre-signed/private) & async import/export', re.compile(r'upload|attachment|file\b|export|import|excel|pdf|report|上传|附件|导入|导出|报表|台账|凭证', re.I)),
    ('offline sync, local storage migration & min client version/force-update', re.compile(r'offline|weak network|mini[- ]?program|pda|android|ios|harmonyos|\bapp\b|离线|弱网|小程序|移动端|原生', re.I)),
    ('notification channels/sandbox & webhook signing', re.compile(r'\bsms\b|email|push|notification|webhook|callback|短信|邮件|推送|通知|回调|验签', re.I)),
    ('realtime transport (SSE/WebSocket) auth & reconnect', re.compile(r'websocket|\bsse\b|real[- ]?time|live dashboard|实时|大屏|聊天|协作', re.I)),
    ('multi-instance scheduled-job dedup & leader election', re.compile(r'\bcron\b|schedule[d]? job|batch job|cluster|multi[- ]?instance|定时任务|批处理|集群|多实例', re.I)),
)


def _detect_stage03_conditional_topics(root: Path) -> list[str]:
    """Scan Stage 02 product artifacts for signals that activate conditional Stage 03 topics."""
    candidates = (
        'docs/product/BASELINE-BRIEF.md',
        'docs/product/requirements.md',
        'docs/product/requirements-analysis.md',
        'docs/product/workflows.md',
        'docs/product/domain-model.csv',
        'docs/product/data-objects.csv',
        'docs/product/business-rules.md',
        'docs/product/open-questions.md',
    )
    chunks: list[str] = []
    for rel in candidates:
        path = root / rel
        if not path.is_file():
            continue
        try:
            chunks.append(path.read_text(encoding='utf-8', errors='replace'))
        except OSError:
            continue
    if not chunks:
        return []
    corpus = '\n'.join(chunks)
    return [label for label, rx in _STAGE03_SIGNAL_RULES if rx.search(corpus)]


def collect_preflight_hints(step, change_id):
    """Return dynamic, project-aware preflight hints for key stages."""
    hints = []
    step_num = str(step).lstrip('0') or '0'
    gates_doc = _load_json_quiet(ROOT / 'docs/architecture/quality-gates.json')
    layout_doc = _load_json_quiet(ROOT / 'docs/architecture/code-layout.json')

    if step_num == '3':
        manifest_doc = _load_json_quiet(ROOT / 'docs/architecture/baseline-manifest.json')
        state_doc = _load_json_quiet(ROOT / 'workflow/state/project.json') or _load_json_quiet(ROOT / 'workflow-state.json')
        raw_manifest_ui = str((manifest_doc or {}).get('ui_mode') or '').strip().lower()
        raw_state_ui = str((state_doc or {}).get('ui_mode') or '').strip().lower()
        has_valid_ui = (raw_manifest_ui in gm.UI_MODES) or (raw_state_ui in gm.UI_MODES)
        manifest_frozen = str((manifest_doc or {}).get('status') or '').strip().upper() == 'FROZEN'
        has_ui_history = bool((state_doc or {}).get('ui_mode_history'))
        if not has_valid_ui or (not manifest_frozen and not has_ui_history):
            hints.append(
                'Project UI mode is not yet confirmed with the user: explicitly ask the user to choose one of '
                'design-first | design-prototype-reuse | requirements-direct | mixed (+ ui_platform_modes) | no-ui, and record it via '
                '`digoo workflow set-ui-mode --mode <mode> [--platform-mode <p>=<m>] --reason "<user confirmation>"` '
                '(never silently assume design-first or leave `REPLACE_WITH_UI_MODE`).'
            )
        effective_ui = raw_manifest_ui if raw_manifest_ui in gm.UI_MODES else (raw_state_ui if raw_state_ui in gm.UI_MODES else '')
        core_groups = [
            'AuthN/AuthZ & data-scope injection (incl. multi-device/invalidation/anonymous/service signing)',
            'unified envelope/error codes & shared protocols (pagination/sort allowlist, ID BigInt precision, timezone, currency, enum vs. dict)',
            'runtime aspects (filter order, context propagation & cleanup, tx rollback, audit diff/masking, soft-delete + unique index, locks/idempotency)',
        ]
        if effective_ui != 'no-ui':
            core_groups.append(
                'frontend skeleton (global vs. page/server/URL state, dirty-form guard, logout/multi-tab cleanup, storage versioning, request layer & 401 queue, route/button guards, feedback shell)'
            )
        core_groups.extend([
            'DB migration tool/Expand-Contract, idempotent base seeds vs. demo isolation & shared-contract/payload evolution (DO/DF discriminator, Tolerant Reader vs Fail-Fast, 3-tier write-back)',
            'config/secrets, sandbox/mock toggles, security baseline & shared-module boundary',
        ])
        hints.append(
            'Cross-cutting decision matrix (infer defaults first, confirm only forks/exceptions; `N/A + reason` if unused): '
            + '; '.join(core_groups) + '.'
        )
        cond_topics = _detect_stage03_conditional_topics(ROOT)
        if cond_topics:
            hints.append(
                'Stage 02 signals triggered conditional Stage 03 topic(s): ' + '; '.join(cond_topics) + '.'
            )
        if layout_doc and isinstance(layout_doc.get('roots'), dict):
            layout_roots = [
                str(v).replace('\\', '/').strip('/')
                for v in layout_doc['roots'].values()
                if isinstance(v, str) and v.strip()
            ]
            if gates_doc and isinstance(gates_doc.get('stacks'), list):
                stack_roots = {
                    str(s.get('root', '')).replace('\\', '/').strip('/')
                    for s in gates_doc['stacks']
                    if isinstance(s, dict)
                }
                uncovered = [r for r in layout_roots if r not in stack_roots]
                if uncovered:
                    hints.append(
                        f'code-layout.json root(s) missing from quality-gates.json: {", ".join(uncovered)}'
                    )
                for s in gates_doc['stacks']:
                    if not isinstance(s, dict):
                        continue
                    sid = s.get('id', '?')
                    missing_blocks = []
                    if not s.get('test'):
                        missing_blocks.append('test')
                    if s.get('platform') in ('web', 'app', 'h5', 'mini-program') and not s.get('ui_wiring'):
                        missing_blocks.append('ui_wiring')
                    if missing_blocks:
                        hints.append(
                            f'quality-gates.json stack `{sid}` lacks optional behavioral block(s): {", ".join(missing_blocks)}'
                        )
            elif layout_roots:
                hints.append(
                    f'code-layout.json declares roots ({", ".join(layout_roots)}); when adopting quality-gates.json, configure every root with tools + test (+ ui_wiring/smoke for client stacks).'
                )

    elif step_num == '7' and change_id:
        design_dir = ROOT / 'openspec/changes' / change_id / 'design'
        audit = design_dir / 'figma-audit.md'
        if audit.is_file():
            text = audit.read_text(encoding='utf-8', errors='replace')
            if not re.search(r'^- (?:设计来源状态|Design source status)[:：]\s*N/A\s*$', text, re.M):
                pages = sorted(set(re.findall(r'PAGE-\d{3}', text)))
                if pages:
                    hints.append(
                        f'Frozen UI pages ({len(pages)}): {", ".join(pages)} — map page lifecycle hooks, modals/drawers, and interactive controls in ui-actions.csv; cover every PAGE in test-cases.csv.'
                    )

    elif step_num == '8' and change_id:
        design_dir = ROOT / 'openspec/changes' / change_id / 'design'
        actions = _load_csv_rows_quiet(design_dir / 'ui-actions.csv')
        if actions:
            api_cnt = sum(1 for r in actions if (r.get('action_type') or '').strip().lower() == 'api')
            nav_cnt = sum(1 for r in actions if (r.get('action_type') or '').strip().lower() == 'navigate')
            local_cnt = sum(1 for r in actions if (r.get('action_type') or '').strip().lower() in ('local-ui', 'local-only'))
            dropdown_cnt = sum(1 for r in actions if (r.get('element_type') or '').strip().lower() in ('dropdown', 'select'))
            menu_cnt = sum(1 for r in actions if (r.get('element_type') or '').strip().lower() == 'menu')
            lifecycle_cnt = sum(1 for r in actions if (r.get('element_type') or '').strip().lower() == 'lifecycle')
            modal_cnt = sum(1 for r in actions if (r.get('element_type') or '').strip().lower() == 'modal')
            mock_exists = (design_dir / 'layout-mock-routes.json').is_file()
            hints.append(
                f'UI wiring target: {len(actions)} control(s) in ui-actions.csv '
                f'({api_cnt} api, {nav_cnt} navigate, {local_cnt} local; {lifecycle_cnt} lifecycle, {modal_cnt} modal, {dropdown_cnt} dropdown/select, {menu_cnt} menu); '
                f'layout-mock-routes.json: {"present" if mock_exists else "absent"}.'
            )
        tcs = _load_csv_rows_quiet(design_dir / 'test-cases.csv')
        if tcs:
            auto_ids = []
            manual_cnt = 0
            for r in tcs:
                status = (r.get('status') or '').strip().lower()
                if status == 'n/a':
                    continue
                level = (r.get('level') or '').strip().lower()
                auto = (r.get('automation') or '').strip().lower()
                if level == 'manual' or auto.startswith('manual'):
                    manual_cnt += 1
                else:
                    tid = (r.get('test_id') or '').strip()
                    if tid:
                        auto_ids.append(tid)
            hints.append(
                f'Test closure target: {len(auto_ids)} automated TEST-xxx case(s) to tag in test names/reports, {manual_cnt} manual case(s).'
            )
        if gates_doc and isinstance(gates_doc.get('stacks'), list):
            stack_desc = []
            for s in gates_doc['stacks']:
                if not isinstance(s, dict):
                    continue
                caps = [k for k in ('test', 'ui_wiring', 'smoke') if s.get(k)]
                stack_desc.append(f"{s.get('id', '?')}[{','.join(caps) or 'static-only'}]")
            if stack_desc:
                hints.append('Configured stacks in quality-gates.json: ' + ', '.join(stack_desc))
        stack_refs = gm.detect_stack_references(ROOT)
        if stack_refs:
            hints.append('Stack references (load only active stack): ' + ', '.join(f'`{r}`' for r in stack_refs))

    elif step_num == '9' and change_id:
        design_dir = ROOT / 'openspec/changes' / change_id / 'design'
        if gates_doc:
            affected, uncovered, _ = gm.resolve_affected_stacks(ROOT, change_id, gates_doc)
            if affected:
                ids = [str(s.get('id', '?')) for s in affected]
                hints.append(
                    f'Affected stacks to independently re-test ({len(ids)}): {", ".join(ids)} (record stack_id in test_runs + run check-test-execution.py --independent).'
                )
            if uncovered:
                hints.append(f'WARNING: uncovered code-layout roots detected: {", ".join(uncovered)}')
        if (design_dir / 'ui-actions.csv').is_file():
            hints.append(
                'UI Change detected: ui_wiring_check is HARD (reuse Stage 08 ui-wiring-check.json via diff_sha256 fingerprint or run check-ui-wiring.py --independent); '
                'check-figma-layout.py and check-design-tokens.py are optional non-blocking advisory visual checks.'
            )

    return hints


def main():
    args = sys.argv[1:]
    stage = None
    change_id = None
    root_arg = None
    extract_ids = None
    show_checklist = False
    while args:
        arg = args.pop(0)
        if arg == '--stage' and args:
            stage = args.pop(0)
        elif arg == '--change' and args:
            change_id = args.pop(0)
        elif arg == '--root' and args:
            root_arg = args.pop(0)
        elif arg == '--extract-ids' and args:
            extract_ids = args.pop(0)
        elif arg == '--checklist':
            show_checklist = True
        elif arg == '--full':
            pass
        else:
            print(f'Unknown argument: {arg}', file=sys.stderr)
            sys.exit(2)
    if not stage:
        print('Usage: agent-context.py --stage <02|05> [--change <change-id>] [--extract-ids ID1,ID2] [--checklist] [--full] [--root <dir>]', file=sys.stderr)
        sys.exit(2)
    global ROOT, CONTRACTS
    if root_arg:
        ROOT = Path(root_arg).resolve()
    CONTRACTS = _digoo_paths.toolkit_asset('process/STEP-ARTIFACT-CONTRACTS.json')
    row = load_stage(stage.split('-')[0])
    if not row:
        print(f'Unknown stage: {stage}', file=sys.stderr)
        sys.exit(2)

    contract = json.loads(CONTRACTS.read_text(encoding='utf-8'))
    profile = (contract.get('input_policy') or {}).get('stage_profiles', {}).get(row['step'])
    full = '--full' in sys.argv
    missing = []

    gov_profile = gm.get_governance_profile(ROOT)
    ui_ctx = gm.resolve_ui_context(ROOT, change_id)
    step_num_int = int(str(row.get("step", "0")).lstrip("0") or "0")
    print(f'# Agent Context Bundle: {row["step"]} {row["title"]}')
    print(f'- Skill: `{row["skill"]}`')
    print(f'- Scope: {row.get("scope", "—")}')
    print(f'- Governance: `{gov_profile}` (behavioral-first; opt-in audit artifacts marked [OPTIONAL])')
    if step_num_int >= 3:
        manifest_ui_doc = _load_json_quiet(ROOT / 'docs/architecture/baseline-manifest.json')
        state_ui_doc = _load_json_quiet(ROOT / 'workflow/state/project.json') or _load_json_quiet(ROOT / 'workflow-state.json')
        has_configured_ui = (
            str((manifest_ui_doc or {}).get('ui_mode') or '').strip().lower() in gm.UI_MODES
            or str((state_ui_doc or {}).get('ui_mode') or '').strip().lower() in gm.UI_MODES
        )
        if step_num_int == 3 and not has_configured_ui:
            print('- UI mode: `UNCONFIRMED` (explicitly ask the user in Stage 03 and run `digoo workflow set-ui-mode`)')
        else:
            ui_detail = f'`{ui_ctx["effective_ui_mode"]}`'
            if ui_ctx["design_first_platforms"] or ui_ctx["direct_platforms"]:
                ui_detail += (
                    f' ({ui_ctx["effective_ui_mode"]}: {", ".join(ui_ctx["design_first_platforms"]) or "none"}; '
                    f'requirements-direct: {", ".join(ui_ctx["direct_platforms"]) or "none"})'
                )
            print(f'- UI mode: {ui_detail}')
    print('')

    sg = row.get('start_guidance')
    if isinstance(sg, dict) and (sg.get('must_do') or sg.get('avoid')):
        print('## Start-of-Stage Guidance (read BEFORE acting)')
        for item in sg.get('must_do') or []:
            print(f'- [DO] {_render_cli_text(item)}')
        for item in sg.get('avoid') or []:
            print(f'- [AVOID] {_render_cli_text(item)}')
        print('')

    hints = collect_preflight_hints(row['step'], change_id)
    if step_num_int == 6 and change_id and not ui_ctx['has_visual_design']:
        skip_mode = 'no-ui' if not ui_ctx['has_frontend_ui'] else 'requirements-direct'
        hints.append(
            f'UI mode is `{ui_ctx["effective_ui_mode"]}` (no Stage 06 visual design required). '
            f'Close Stage 06 with: `digoo workflow skip-stage --step 06-figma-design-review '
            f'--change-id {change_id} --mode {skip_mode} --reason "..."`'
        )
    elif step_num_int == 7 and change_id and ui_ctx['has_frontend_ui'] and not ui_ctx['has_visual_design']:
        hints.append(
            f'UI mode is `{ui_ctx["effective_ui_mode"]}`: declare `PAGE-00N` routes & viewports in `design.md` '
            'and map every control/lifecycle in `design/ui-actions.csv` (`figma-layout.csv` / tokens are waived).'
        )
    if hints:
        print('## Live Preflight Hints')
        for h in hints:
            print(f'- {_render_cli_text(h)}')
        print('')

    checklist_items = collect_stage_checklist(row['step'])
    if checklist_items:
        step_code = str(row['step']).zfill(2)
        if show_checklist or full:
            print(f'## Stage Question Checklist ({step_code}-*; via `digoo doc show QUESTION-COVERAGE-CHECKLIST`)')
            for item_id, topic, landing in checklist_items:
                print(f'- `{item_id}` {topic} → {landing}')
            print('')
        else:
            print(f'- Optional checklist ({step_code}-*): {len(checklist_items)} item(s) available via `digoo agent-context --stage {step_code} --checklist` (omitted by default).')
            print('')

    if extract_ids:
        slices = extract_id_slices(ROOT, extract_ids, change_id)
        print(f'## Extracted ID Slices ({extract_ids})')
        if not slices:
            print('- No matching rows/sections found in project/change baseline artifacts.')
        else:
            for rel, matched_lines in slices:
                print(f'### `{rel}`')
                for ml in matched_lines:
                    print(ml)
        print('')
    elif change_id and str(row['step']).lstrip('0') in ('5', '6', '7'):
        auto_ids = discover_change_ids(ROOT, change_id)
        if auto_ids:
            slices = extract_id_slices(ROOT, ','.join(auto_ids), change_id)
            if slices:
                print(f'## Auto-Extracted Baseline Slices ({", ".join(auto_ids)})')
                emitted = 0
                for rel, matched_lines in slices:
                    if emitted >= 60:
                        print('- ...(truncated; pass `--extract-ids` for targeted lookup)')
                        break
                    print(f'### `{rel}`')
                    for ml in matched_lines:
                        if emitted >= 60:
                            break
                        print(ml)
                        emitted += 1
                print('')

    if str(row['step']).lstrip('0') in ('4', '5', '7', '8'):
        lessons = collect_active_lessons(ROOT, limit=5)
        if lessons:
            print('## Active Lessons (from docs/product/lessons.md)')
            for lesson in lessons:
                print(f'- {lesson}')
            print('')

    if profile:
        lean = profile.get('lean') or []
        max_files = profile.get('max_files', 8)
        print('## 0. Lean inputs (default reads, within budget)')
        for item in lean:
            rendered_in = _render_cli_text(str(item) if full else _strip_long_parens(str(item)))
            opt_hits = _lite_optional_matches(rendered_in)
            if opt_hits:
                rendered_in += f' [optional: {", ".join(opt_hits)}]'
            print(f'- {rendered_in}')
            optional = bool(
                re.search(
                    r'\b(?:if|when)\s+(?:present|applicable|configured|visual\s+UI|frontend\s+UI|UI\s+is\s+involved|modifying|quality\s+gates|needed)\b|\bgenerated by\b|\boptional\b|\bopt-in\b',
                    str(item),
                    re.I,
                )
            )
            for raw in PATH_RE.findall(str(item)):
                token, exists = check_path(raw, change_id)
                split_fallbacks = LITE_CONSOLIDATED_SPLIT_FALLBACKS.get(token, ())
                satisfied_by_split = bool(split_fallbacks and any((ROOT / fb).is_file() for fb in split_fallbacks))
                satisfied_by_consolidated = bool(gm.consolidated_replacement(token, ROOT))
                ui_waived = (
                    (not ui_ctx['has_visual_design'] and any(m in token for m in ('figma-audit.md', 'figma-layout.csv', 'figma-code/', 'ui-html/', 'figma-layout-check.json')))
                    or (not ui_ctx['has_frontend_ui'] and any(m in token for m in ('ui-actions.csv', 'ui-wiring-check.json', 'frontend-conventions.md')))
                )
                is_opt = optional or _is_lite_optional_token(token) or ui_waived
                if exists is False:
                    if satisfied_by_split or satisfied_by_consolidated:
                        print(f'  - `{token}` [OPTIONAL; alternate baseline layout present]')
                    elif is_opt:
                        print(f'  - `{token}` [OPTIONAL; absent]')
                    else:
                        missing.append(token)
                        print(f'  - `{token}` [MISSING]')
                elif exists is True:
                    print(f'  - `{token}` [OK]')
        print(f'- Budget (advisory): {len(lean)}/{max_files} lean read groups; if exceeded, narrow the scope or record why the extra reads are needed.')
        if len(lean) > max_files:
            print(f'CONTEXT_BUDGET_WARNING: lean {len(lean)} > advisory max_files {max_files}; over-budget is advisory, not a gate.')
        print('')
        script_inputs = profile.get('script_inputs') or []
        if script_inputs:
            print('## 1b. Script-managed inputs (read by gate scripts; do not preload into coding context)')
            print('- ' + ', '.join(str(x).replace('<change-id>', change_id or '<change-id>') for x in script_inputs))
            print('')
        print('## 1. On-demand inputs (read only after a trigger; not counted in the default budget)')
        on_demand_items = profile.get('on_demand') or []
        if full:
            for item in on_demand_items:
                print(f'- {_render_cli_text(item)}')
        elif on_demand_items:
            print(f'- {len(on_demand_items)} on-demand source(s) omitted by default; pass `--full` to list or `--extract-ids ID1,ID2` to slice.')
        print('')
        if full:
            print('## 2. Full contract inputs (for audit)')
            for item in row.get('inputs', []):
                print(f'- {_render_cli_text(item)}')
            print('')
    else:
        print('## 0. Resident reads (read first)')
        for path in RESIDENT.get(row['step'].lstrip('0'), []):
            token, exists = check_path(path, change_id)
            print(f'- `{token}` [{"OK" if exists else "MISSING"}]')
            if exists is False:
                missing.append(token)
        print('')
        print('## 1. Contract inputs')
        for item in row.get('inputs', []):
            print(f'- {_render_cli_text(item)}')
            for raw in PATH_RE.findall(item):
                token, exists = check_path(raw, change_id)
                if exists is False:
                    missing.append(token)
                    print(f'  - `{token}` [MISSING]')
                elif exists is True:
                    print(f'  - `{token}` [OK]')
        print('')

    strategy = current_layout_strategy()
    ui_context_is_explicit = bool(
        ui_ctx['effective_ui_mode'] in ('no-ui', 'requirements-direct')
        or ui_ctx['declared_platforms']
        or ui_ctx['audit_status']
    )
    print('## 3. Contract outputs')
    omitted_optional = 0
    for item in row.get('outputs', []):
        raw_rendered = item.replace("<change-id>", change_id or "<change-id>")
        rendered = raw_rendered if full else _strip_long_parens(raw_rendered)
        head = _output_primary_head(raw_rendered)
        is_opt_out = _is_lite_optional_output(raw_rendered)
        if not full and is_opt_out:
            omitted_optional += 1
            continue
        if strategy in ('footprint', 'none') and ('capabilities.csv' in head or 'modules.csv' in head):
            rendered += f' [strategy={strategy}: registry gate skipped]'
        if is_opt_out:
            rendered += ' [OPTIONAL]'
        elif ui_context_is_explicit and not ui_ctx['has_visual_design'] and any(m in head for m in ('figma-audit.md', 'figma-layout.csv', 'figma-code/', 'figma-assets/', 'ui-html/', 'figma-layout-check.json')):
            rendered += f' [N/A in ui_mode={ui_ctx["effective_ui_mode"]}]'
        elif ui_context_is_explicit and not ui_ctx['has_frontend_ui'] and any(m in head for m in ('ui-actions.csv', 'ui-wiring-check.json', 'frontend-conventions.md')):
            rendered += f' [N/A in ui_mode={ui_ctx["effective_ui_mode"]}]'
        print(f'- {_render_cli_text(rendered)}')
    optional_declared = row.get('optional_outputs') or []
    total_opt = omitted_optional + len(optional_declared)
    if full and optional_declared:
        print('### Optional / legacy split outputs (opt-in)')
        for item in optional_declared:
            print(f'- {_render_cli_text(item.replace("<change-id>", change_id or "<change-id>"))} [OPTIONAL]')
    elif not full and total_opt:
        print(f'- ({total_opt} opt-in / legacy split output(s) omitted by default; pass `--full` to list)')

    stage_templates = collect_stage_templates(row['step'])
    if stage_templates:
        print('')
        print('## 3b. Templates & Process Docs')
        limit = len(stage_templates) if full else min(len(stage_templates), 6)
        for rel in stage_templates[:limit]:
            print(f'- `digoo template show {rel}`')
        if not full and len(stage_templates) > limit:
            print(f'- ({len(stage_templates) - limit} more template(s) available; pass `--full` or run `digoo template list`)')
        print('- Process policy: `digoo doc show INPUT-OUTPUT-POLICY`')

    print('')
    print('## 4. Gates')
    step_num = str(row.get('step', '')).zfill(2)
    has_unified_gate = step_num in {f'{i:02d}' for i in range(1, 11)}
    if has_unified_gate:
        cmd = f'digoo check stage --step {step_num}'
        if int(step_num) >= 5:
            cmd += f' --change-id {change_id or "<change-id>"}'
        print(f'- Single-command gate: `{cmd}` (auto-honors ui_mode/strategy/API)')
    raw_gate = row.get('gate', '—')
    gate_text = _render_cli_text(raw_gate)
    if full or not has_unified_gate:
        print(gate_text if full else f'- Underlying checks: {_strip_long_parens(gate_text)}')
    skipped_here = [g for g in gm.OPTIONAL_GATES if g in raw_gate]
    if skipped_here:
        print(_render_cli_text(f'- Governance note: `unified` makes opt-in audit gate(s) run only when their files exist ({", ".join(skipped_here)}); behavioral & applicable UI gates remain HARD.'))
    if strategy in ('footprint', 'none') and ('check-capabilities.py' in raw_gate or 'check-modules.py' in raw_gate):
        print(_render_cli_text(f'- Strategy note: `code-layout.json` strategy is `{strategy}`; `check-capabilities.py` and `check-modules.py` emit SKIPPED and do not enforce module-package registries.'))
    print('')
    print('## 5. Approval and next-stage inputs')
    approval_text = _render_cli_text(row.get("approval", "—"))
    print(f'- Approval: {approval_text if full else _strip_long_parens(approval_text)}')
    if full:
        for item in row.get('next_inputs', []):
            print(f'- {_render_cli_text(item)}')

    if missing:
        print('')
        print(f'MISSING inputs: {len(missing)}', file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
