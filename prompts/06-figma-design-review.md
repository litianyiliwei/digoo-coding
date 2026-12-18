# Prompt 06: UI / Prototype Design and Requirements-UI Consistency Review

- Stage: `06-figma-design-review` | Skill: `.claude/skills/figma-design-review/SKILL.md`
- Change ID & UI/prototype source: `<change-id; HTML / Figma / Pencil / MasterGo / Axure / prototype URL or file | requirements-direct (skip Stage 06) | no-ui>`

## Entry
1. Conditional Skip (`no-ui` / `requirements-direct` / direct-only `mixed`): auto-skipped at Stage 05→07 transition (or manually via `python scripts/workflow.py skip-stage --step 06-figma-design-review --change-id <change-id> --mode <no-ui|requirements-direct> --reason "<reason>"`)
2. Visual / Prototype Change (`design-first` / cross-platform `mixed`): `python scripts/workflow.py check-entry --step 06-figma-design-review --change-id <change-id>` and `python scripts/agent-context.py --stage 06 --change <change-id>`

Follow `.claude/skills/figma-design-review/SKILL.md` (design software/Skill owns internal artifact structure; Stage 06 authors single-file `design/figma-audit.md` with frozen `PAGE-00N` index, `Requirements Coverage`, inline 6-dimension `Requirements-UI Consistency Check` & `UI-DIFF-###` discrepancies, and user review sign-off; separate `design/evidence/ui-review.md` and `figma-layout.csv` are opt-in; never save screenshots).

## Mandatory Deliverable Handoff
- Run `python scripts/workflow.py finish-stage --step 06-figma-design-review --change-id <change-id> --summary "<summary>"` (runs `check-stage.py --step 06`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py` surfacing the consistency check & `UI-DIFF-###` table directly for user review), fill `## Reviewer Focus`, and end the turn.
- Run `workflow.py approve --transition` only after the user explicitly approves.
