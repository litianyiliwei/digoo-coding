# Prompt 08: Implementation, TDD, and Builder Verification

- Stage: `08-implementation-orchestrator` | Skill: `.claude/skills/implementation-orchestrator/SKILL.md`
- On-demand refs: active `references/stack-*.md` (shown by `stage08-init.py`), optional `opensource-reference-research`
- Change ID & running UI URL (if UI): `<change-id; url or N/A>`

## Entry
1. `python scripts/stage08-init.py <change-id>` (runs `workflow.py check-entry`, baseline check, snapshot, `code-context`, and prints a compact Work Card + active stack refs)

Follow `.claude/skills/implementation-orchestrator/SKILL.md` (batch milestone-sized Changes by stack/slice; wire `design/ui-actions.csv` for ALL frontend UI modes — verified HARD by `check-ui-wiring.py`; visual layout/token checks run optionally in Stage 09 as non-blocking advisory checks; unified independent code review + verification runs in Stage 09).

## Mandatory Deliverable Handoff
- Run `python scripts/workflow.py finish-stage --step 08-implementation-orchestrator --change-id <change-id> --summary "<summary>" --static-identity <builder>` (runs `check-stage.py --step 08`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`), fill `## Reviewer Focus`, and end the turn.
- Run `workflow.py approve --transition` only after the user explicitly approves (or under `risk-based` fast-track); never run Stage 09 in the Builder session.
