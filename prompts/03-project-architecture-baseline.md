# Prompt 03: Project Architecture Baseline

- Stage: `03-project-architecture-baseline` | Skill: `.claude/skills/project-architecture-baseline/SKILL.md`
- Methods: built-in `brainstorming`, `opensource-reference-research` | Checklist: `process/QUESTION-COVERAGE-CHECKLIST.md` (`--checklist` on demand)
- Tech stack / UI strategy (`ui_mode`) / legacy repo / third-party APIs / layout strategy: `<confirm via interview>`

## Entry
1. `python scripts/workflow.py check-entry --step 03-project-architecture-baseline`
2. `python scripts/agent-context.py --stage 03`

Follow `.claude/skills/project-architecture-baseline/SKILL.md` (select & freeze project `ui_mode` [`design-first | requirements-direct | mixed | no-ui`] in `baseline-manifest.json`; consolidated `templates/project-baseline/lite/*` recommended, split `templates/project-baseline/*` also supported).

## Mandatory Deliverable Handoff
- Run `python scripts/workflow.py finish-stage --step 03-project-architecture-baseline --summary "<summary>"` (runs `check-stage.py --step 03`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`), fill `## Reviewer Focus`, and end the turn.
- Only after the user explicitly approves: run `workflow.py approve`, then `baseline-governance.py freeze --promote-drafts`, then `workflow.py transition`.
