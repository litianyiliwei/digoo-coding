#!/usr/bin/env python3
"""Check the baseline impact record for a Change; --strict requires review approval."""
from pathlib import Path
import argparse, re, sys, subprocess

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('change_id', help='OpenSpec change-id or path to baseline-impact.md')
parser.add_argument('--root', default=None, help='Project root (defaults to repository root)')
parser.add_argument('--strict', action='store_true', help='Require approved baseline decision and design gate')
parser.add_argument('--implementation', action='store_true', help='Also require explicit approval to enter implementation')
args = parser.parse_args()
if args.root:
    ROOT = Path(args.root).resolve()
profile = gm.get_governance_profile(ROOT)
strict = args.strict or args.implementation
arg = Path(args.change_id)
path = arg if arg.is_file() else ROOT / 'openspec/changes' / args.change_id / 'design/baseline-impact.md'
if not path.is_file():
    print(f'ERROR: baseline impact record not found: {path}', file=sys.stderr)
    sys.exit(2)
text = path.read_text(encoding='utf-8')
required_sections = [
    ('## 1. 基线状态快照', '## 1. Baseline Status Snapshot'),
    ('## 2. 固定读取项核验', '## 2. Fixed-Read Verification'),
    ('## 3. 按影响读取项核验', '## 3. Impact-Based Read Verification'),
    ('## 4. 复用与一致性映射', '## 4. Reuse and Consistency Mapping'),
    ('## 5. 变化归属判定', '## 5. Change Ownership Classification'),
    ('## 6. 基线冲突、缺口与候选修订', '## 6. Baseline Conflicts, Gaps, and Candidate Amendments'),
    ('## 7. 在途 Change 版本复核', '## 7. In-Flight Change Version Review'),
    ('## 8. 结论与门禁', '## 8. Conclusion and Gates'),
]
is_compact_change_only = (
    bool(re.search(r'^- (?:本 Change 基线分类|This Change baseline classification)[:：]\s*CHANGE_ONLY\s*$', text, re.M))
    and bool(re.search(r'^- (?:总体结论|Overall conclusion)[:：]\s*COMPATIBLE\s*$', text, re.M))
    and ('## 8. 结论与门禁' in text or '## 8. Conclusion and Gates' in text or '## 结论与门禁' in text)
)
if not is_compact_change_only:
    missing = [zh for zh, en in required_sections if zh not in text and en not in text]
    if missing:
        for item in missing: print(f'ERROR: missing section: {item}')
        sys.exit(1)
if strict:
    allowed_field = ('是否允许进入实现', 'Allowed to enter implementation') if args.implementation else ('是否允许进入详细设计', 'Allowed to enter detailed design')
    checks = {
        'approved review state': re.search(r'^- (?:状态|Status)[:：]\s*APPROVED\s*$', text, re.M),
        'current baseline version recorded': re.search(r'^- (?:当前基线版本|Current baseline version)[:：]\s*(?!\s*$|\s*TODO\s*$).+', text, re.M),
        'classification recorded': re.search(r'^- (?:本 Change 基线分类|This Change baseline classification)[:：]\s*(CHANGE_ONLY|BASELINE_CHANGE_REQUIRED|BASELINE_UPDATE_AFTER_ACCEPTANCE|N/A)\s*$', text, re.M),
        'final conclusion recorded': re.search(r'^- (?:总体结论|Overall conclusion)[:：]\s*(COMPATIBLE|BLOCKED_PENDING_BASELINE_CHANGE|APPROVED_BASELINE_AMENDMENT)\s*$', text, re.M),
        'implementation gate recorded' if args.implementation else 'detailed design gate recorded': re.search(
            r'^- (?:' + '|'.join(map(re.escape, allowed_field)) + r')[:：]\s*(YES|NO)\s*$', text, re.M),
        'Change ID recorded': re.search(r'^- Change ID[:：](?!<change-id>\s*$).+', text, re.M),
        'approval evidence recorded': re.search(r'^- (?:审批人及证据|Approver and evidence)[:：]\s*(?!\s*$|(?:PENDING|TODO|TBD)\b).+', text, re.M | re.I),
    }
    failed = [name for name, ok in checks.items() if not ok]
    if failed:
        print('ERROR: strict baseline impact gate failed: ' + ', '.join(failed))
        sys.exit(1)
    conclusion = re.search(r'^- (?:总体结论|Overall conclusion)[:：]\s*(\S+)\s*$', text, re.M).group(1)
    allow = re.search(r'^- (?:' + '|'.join(map(re.escape, allowed_field)) + r')[:：]\s*(\S+)\s*$', text, re.M).group(1)
    if conclusion == 'BLOCKED_PENDING_BASELINE_CHANGE' or allow != 'YES':
        target = 'implementation' if args.implementation else 'detailed design'
        print(f'ERROR: baseline impact decision blocks {target}.')
        sys.exit(1)
    # Markdown approval fields are not sufficient: the machine-readable binding must also pass.
    inferred_change_id = path.parent.parent.name if path.parent.name == 'design' else ''
    if not inferred_change_id or inferred_change_id.startswith('<'):
        print('ERROR: --strict requires a real openspec/changes/<change-id>/design/baseline-impact.md path.')
        sys.exit(1)
    gate = subprocess.run([sys.executable, str(SCRIPTS_DIR / 'baseline-governance.py'),
                           'check-change', '--change-id', inferred_change_id, '--phase', 'design'],
                          cwd=str(ROOT), capture_output=True, text=True)
    if gate.returncode:
        print('ERROR: machine baseline binding gate failed:')
        print((gate.stdout + gate.stderr).strip())
        sys.exit(1)
print(f'Baseline impact record structure passed: {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}')
if strict:
    target = 'implementation' if args.implementation else 'detailed design'
    print(f'Strict baseline impact gate passed: record approved and {target} allowed.')
