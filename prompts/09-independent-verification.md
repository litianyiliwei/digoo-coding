# Prompt 09: Unified Independent Code Review and Verification

- Stage: `09-independent-verification` | Skill: `.claude/skills/independent-verifier/SKILL.md`
- Reference & Method: `.claude/skills/independent-verifier/references/code-review-checklist.md`, `verification-before-completion` (read-only Reviewer/Verifier in a separate session from Builder; applies to all modes)
- Change ID & running UI URL (if UI): `<change-id; url or N/A>`

## Entry
1. `python scripts/workflow.py check-entry --step 09-independent-verification --change-id <change-id>`
2. `python scripts/agent-context.py --stage 09 --change <change-id>`

Follow `.claude/skills/independent-verifier/SKILL.md` (perform unified independent code review in `design/evidence/code-review.md` + re-run affected-stack tests & HTML-SSOT UI checks independently; auto-render JSON/MD via `scripts/gen-verification-bundle.py`).

## Mandatory Deliverable Handoff
- Run `python scripts/gen-verification-bundle.py <change-id> --verifier <verifier-id> --builder <builder-id>` and `python scripts/check-stage.py --step 09 --change-id <change-id>`.
- Generate evidence (`gen-stage-evidence.py`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn. Run `workflow.py approve` and `transition` only after the user explicitly approves (`PASS` required).
