# Prompt 09: Unified Independent Code Review and Verification

- Stage: `09-independent-verification` | Skill: `.claude/skills/independent-verifier/SKILL.md`
- Reference & Method: `.claude/skills/independent-verifier/references/code-review-checklist.md`, `verification-before-completion` (read-only Reviewer/Verifier in a separate session from Builder)
- Change ID & running UI URL (if UI): `<change-id; url or N/A>`

## Entry
1. `python scripts/workflow.py check-entry --step 09-independent-verification --change-id <change-id>`
2. `python scripts/agent-context.py --stage 09 --change <change-id>`

Follow `.claude/skills/independent-verifier/SKILL.md` (perform unified independent code review in `design/evidence/code-review.md` + re-run affected-stack tests; verify HARD `ui_wiring_check` for all frontend UI modes; optionally run non-blocking advisory visual checks `check-figma-layout.py` / `check-design-tokens.py` via `check-stage.py --step 09 [--tokens ...] [--base-url ...]`; auto-render JSON/MD via `scripts/gen-verification-bundle.py`).

## Mandatory Deliverable Handoff
- Run `python scripts/gen-verification-bundle.py <change-id> --verifier <verifier-id> --builder <builder-id>`, then `python scripts/workflow.py finish-stage --step 09-independent-verification --change-id <change-id> --summary "<summary>" [--tokens <token.css>] [--base-url <url>]` (runs `check-stage.py --step 09`, `gen-stage-evidence.py`, `workflow.py request-review`, and `render-handoff.py`), fill `## Reviewer Focus`, and end the turn.
- Run `workflow.py approve --transition` only after the user explicitly approves (`PASS` required).
