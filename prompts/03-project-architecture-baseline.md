# Prompt 03: Project Overall Architecture Design

- Stage ID: `03-project-architecture-baseline` (project-level)
- Authoritative Skill: `.claude/skills/project-architecture-baseline/SKILL.md`
- Required method skill: `.claude/skills/opensource-reference-research/SKILL.md` (plus built-in `brainstorming` in Stage 03 Skill)

## User Input
- Technology stack preferences & constraints: `<must be confirmed via interview; never assume>`
- Known open-source reference repositories (if any): `<GitHub/Gitee URLs or none>`
- Existing system repo/branch/commit (if extending): `<path/URL or N/A + reason>`
- Third-party interfaces (or `NONE + reason`): `<list or NONE + reason>`
- Static analysis adoption preference: `<adopt / not adopt>`
- Code layout strategy: `<module-packages | footprint | none>`

## Entry Commands (Run First)
1. `python scripts/workflow.py check-entry --step 03-project-architecture-baseline`
2. `python scripts/agent-context.py --stage 03`

## Execution Rules
Follow `.claude/skills/project-architecture-baseline/SKILL.md` (the single source of truth for interview topics, open-source reference research, baseline artifacts, cross-cutting/frontend conventions, `code-layout.json`, optional `quality-gates.json`, and freeze audit). Use the `03-*` checklist (extracted from `process/QUESTION-COVERAGE-CHECKLIST.md`) and `Live Preflight Hints` printed by `agent-context.py --stage 03`.

## Mandatory Deliverable Handoff
- Run: `check-required-files.py --strict`, `check-architecture-baseline.py --strict`, `check-quality-gates.py --root . --strict`, `check-method-evidence.py --step 03-project-architecture-baseline --evidence workflow/evidence/project/03-project-architecture-baseline.json`, and `baseline-governance.py audit --require-frozen`.
- Run `python scripts/workflow.py request-review --step 03-project-architecture-baseline --evidence workflow/evidence/project/03-project-architecture-baseline.json --summary "<summary>"`, present `templates/workflow/step-handoff-report.md`, and end the turn.
- Run `python scripts/workflow.py approve` and `transition` only after the user explicitly approves this stage. Never edit `workflow-state.json` directly.
