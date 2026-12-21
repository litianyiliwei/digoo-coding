#!/usr/bin/env python3
"""Check one-to-one workflow step contracts against bundled Skill files and DAG."""
from pathlib import Path
import json, re, sys
from digoo_workflow import paths as _digoo_paths  # noqa: E402

TOOLKIT_ROOT = _digoo_paths.toolkit_root()
data = json.loads(_digoo_paths.toolkit_asset('process/STEP-ARTIFACT-CONTRACTS.json').read_text(encoding='utf-8'))
stages = json.loads(_digoo_paths.toolkit_asset('process/WORKFLOW-STAGES.json').read_text(encoding='utf-8'))['stages']
SKILLS_DIR = _digoo_paths.toolkit_asset('skills')
errors = []
seen = set()
contract_by_skill = {}

for row in data.get('steps', []):
    sid = row.get('skill')
    if not sid or sid in seen:
        errors.append(f'duplicate/missing skill id: {sid}')
        continue
    seen.add(sid)
    contract_by_skill[sid] = row
    if not row.get('inputs') or not row.get('outputs') or not row.get('next_inputs'):
        errors.append(f'incomplete contract arrays: {sid}')
    sg = row.get('start_guidance')
    if not isinstance(sg, dict) or not sg.get('must_do') or not sg.get('avoid'):
        errors.append(f'start_guidance must define non-empty must_do and avoid lists: {sid}')
    else:
        for sg_key in ('must_do', 'avoid'):
            if not isinstance(sg.get(sg_key), list) or any(not isinstance(x, str) or not x.strip() for x in sg.get(sg_key)):
                errors.append(f'start_guidance.{sg_key} must be a list of non-empty strings: {sid}')
    skill = SKILLS_DIR / sid / 'SKILL.md'
    if not skill.is_file():
        errors.append(f'missing Skill: {skill.relative_to(TOOLKIT_ROOT)}')
    else:
        skill_text = skill.read_text(encoding='utf-8')
        if '## 输入/输出/交接契约（强制）' not in skill_text and '## Input/Output/Handoff Contract' not in skill_text:
            errors.append(f'Skill missing handoff contract section: {sid}')

# Cross-check contract rows against the authoritative stage DAG (process/WORKFLOW-STAGES.json).
# workflow-orchestrator is the "next step" entry point, intentionally not a DAG stage.
ORCHESTRATOR_SKILLS = {'workflow-orchestrator'}
dag_skills = {s['skill'] for s in stages}
if dag_skills | ORCHESTRATOR_SKILLS != seen:
    errors.append(f'Contract/DAG skill mismatch: contract-only={sorted(seen - dag_skills)} dag-only={sorted(dag_skills - seen)}')
for s in stages:
    row = contract_by_skill.get(s['skill'])
    if row and row.get('prompt') != s.get('prompt'):
        errors.append(f"Prompt metadata mismatch for {s['skill']}: contract={row.get('prompt')} dag={s.get('prompt')}")
    if s.get('conditional') and not (row or {}).get('conditional'):
        errors.append(f"Conditional DAG stage has no contract conditional spec: {s['id']}")
    if (row or {}).get('conditional') and not s.get('conditional'):
        errors.append(f"Contract declares a conditional spec for a non-conditional DAG stage: {s['id']}")

# Validate the method policy covers 02-10 and that its required skills are
# actually mentioned in the matching Skill (not just in the contract).
dag_ids = {s['id'] for s in stages}
policy = data.get('method_policy') or {}
policy_steps = {str(k).split('-')[0] for k in policy}
required_steps = {'02', '03', '04', '05', '06', '07', '08', '09', '10'}
missing_policy = required_steps - policy_steps
if missing_policy:
    errors.append('method_policy missing stages: ' + ', '.join(sorted(missing_policy)))
for key, rule in policy.items():
    if key not in dag_ids:
        errors.append(f'method_policy references unknown stage id: {key}')
        continue
    row = next((r for r in data['steps'] if str(r.get('step')) == str(key).split('-')[0]), None)
    if not row:
        errors.append(f'method_policy stage has no contract row: {key}')
        continue
    sid = row.get('skill')
    skill_file = SKILLS_DIR / sid / 'SKILL.md'
    skill_text = skill_file.read_text(encoding='utf-8') if skill_file.is_file() else ''
    for requirement in rule.get('required', []):
        name = str(requirement.get('skill') or '').strip()
        if not name:
            errors.append(f'method_policy {key}: empty required skill')
            continue
        if skill_file.is_file() and name not in skill_text:
            errors.append(f'method_policy {key}: skill {name} not mentioned in {skill_file.relative_to(TOOLKIT_ROOT)}')

# Validate the question-coverage policy: checklist files exist and the four guided
# stages reference the checklist in their Skill.
coverage = data.get('question_coverage_policy') or {}
for key in ('checklist', 'checklist_zh'):
    rel = str(coverage.get(key) or '')
    path = TOOLKIT_ROOT / rel if rel else None
    if not rel or not path or not path.is_file():
        errors.append(f'question_coverage_policy.{key} is missing or unreadable: ' + rel)
checklist_rel = str(coverage.get('checklist') or '')
checklist_path = TOOLKIT_ROOT / checklist_rel if checklist_rel else None
if checklist_path and checklist_path.is_file():
    checklist_text = checklist_path.read_text(encoding='utf-8')
    for prefix in ('02', '03', '05', '07'):
        if not re.search(r'\| ' + prefix + r'-T\d{2}-\d{2} \|', checklist_text):
            errors.append(f'question coverage checklist has no items for stage {prefix}')
for key in ('02', '03', '05', '07'):
    row = next((r for r in data['steps'] if str(r.get('step')) == key), None)
    if not row:
        errors.append(f'question coverage stage has no contract row: {key}')
        continue
    sid = row.get('skill')
    skill_file = SKILLS_DIR / sid / 'SKILL.md'
    skill_text = skill_file.read_text(encoding='utf-8') if skill_file.is_file() else ''
    if 'QUESTION-COVERAGE-CHECKLIST' not in skill_text:
        errors.append(f'question coverage: Skill {sid} does not reference QUESTION-COVERAGE-CHECKLIST')

# Validate lean-context policies: every requirements/design/Change stage has a
# lean default read set within its declared file budget, plus on-demand inputs.
input_policy = data.get('input_policy') or {}
output_policy = data.get('output_policy') or {}
if not input_policy.get('stage_profiles'):
    errors.append('input_policy.stage_profiles is missing')
if not output_policy.get('summary_budgets'):
    errors.append('output_policy.summary_budgets is missing')
profiles = input_policy.get('stage_profiles') or {}
for step in ('02', '03', '04', '05', '06', '07', '08', '09', '10'):
    profile = profiles.get(step)
    if not profile:
        errors.append(f'input_policy missing stage profile: {step}')
        continue
    lean = profile.get('lean') or []
    on_demand = profile.get('on_demand') or []
    max_files = profile.get('max_files')
    if not lean:
        errors.append(f'input_policy {step}: lean must be non-empty')
    if not on_demand:
        errors.append(f'input_policy {step}: on_demand must be non-empty')
    if 'max_files' in profile and (not isinstance(max_files, int) or max_files < 1):
        errors.append(f'input_policy {step}: max_files must be a positive integer when present')
    for name, items in (('lean', lean), ('on_demand', on_demand)):
        for item in items:
            if not str(item).strip():
                errors.append(f'input_policy {step}: empty {name} entry')
if not output_policy.get('principle'):
    errors.append('output_policy.principle is missing')
if not output_policy.get('rules'):
    errors.append('output_policy.rules is missing')
if not output_policy.get('stage_focus'):
    errors.append('output_policy.stage_focus is missing')
if not (TOOLKIT_ROOT / 'templates/workflow/step-handoff-report.md').is_file():
    errors.append('missing handoff report template')

# Guard the hand-maintained human contract table against drift from the machine
# contract: every declared docs/ or openspec/ artifact path must appear in the
# matching step row.
CONTRACTS_MD = TOOLKIT_ROOT / 'process/STEP-ARTIFACT-CONTRACTS.md'
ARTIFACT_RE = re.compile(r'(?:docs/|openspec/)[A-Za-z0-9_./<>-]+?\.(?:md|csv|json|ya?ml)')
if not CONTRACTS_MD.is_file():
    errors.append('missing contract document: process/STEP-ARTIFACT-CONTRACTS.md')
else:
    md_lines = CONTRACTS_MD.read_text(encoding='utf-8').splitlines()
    try:
        start = md_lines.index('## Stage Contract Master Table')
    except ValueError:
        start = 0
        errors.append('contract md missing "## Stage Contract Master Table" heading')
    table_lines = md_lines[start:]

    def md_row(step):
        for line in table_lines:
            if re.match(r'^\|\s*' + re.escape(str(step)) + r'\s', line):
                return line
        return None

    for row in data.get('steps', []):
        step = str(row.get('step'))
        line = md_row(step)
        if line is None:
            errors.append(f'contract md has no table row for step {step}')
            continue
        for kind in ('outputs', 'inputs'):
            for entry in row.get(kind, []):
                for token in ARTIFACT_RE.findall(str(entry)):
                    if token not in line:
                        errors.append(f'contract md step {step} {kind} omits {token}')

if errors:
    print('Step contract check failed:')
    for e in errors:
        print('ERROR:', e)
    sys.exit(1)
print(f'Step contracts passed: {len(seen)} rows aligned with {len(stages)} DAG stages; all Skills and handoff report template linked.')
