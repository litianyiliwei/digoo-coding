# Prompt 03: Project Architecture Baseline

- Stage: `03-project-architecture-baseline` | Skill: `.claude/skills/project-architecture-baseline/SKILL.md`
- Methods: built-in `brainstorming`, `opensource-reference-research` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- Tech stack / legacy repo / third-party APIs / layout strategy: `<confirm via interview>`

## Entry
1. `python scripts/workflow.py check-entry --step 03-project-architecture-baseline`
2. `python scripts/agent-context.py --stage 03`

Follow `.claude/skills/project-architecture-baseline/SKILL.md` (`lite` default uses consolidated `templates/project-baseline/lite/*`; `standard` uses split `templates/project-baseline/*`).

## Mandatory Deliverable Handoff
- Run `python scripts/check-stage.py --step 03` (with `--require-frozen` after owner freeze approval), generate evidence (`gen-stage-evidence.py --step 03-project-architecture-baseline`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves.
