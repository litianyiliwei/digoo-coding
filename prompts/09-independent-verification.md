# Prompt 09: Independent Verification and Acceptance Evidence

- Stage: `09-independent-verification` | Skill: `.claude/skills/independent-verifier/SKILL.md`
- Method: `verification-before-completion` (read-only Verifier in a separate session from Builder)
- Change ID & running UI URL (if UI): `<change-id; url or N/A>`

## Entry
1. `python scripts/workflow.py check-entry --step 09-independent-verification --change-id <change-id>`
2. `python scripts/agent-context.py --stage 09 --change <change-id>`

Follow `.claude/skills/independent-verifier/SKILL.md` (re-run real affected-stack tests independently; in `lite` profile, unchanged Stage 08 static/wiring evidence may be fingerprint-verified via `verified_diff_sha256`).

## Mandatory Deliverable Handoff
- Run `check-change-footprint.py <change-id> --verify` and `check-independent-verification.py --report ... --evidence ...`, generate evidence (`gen-stage-evidence.py`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves (`PASS` required).
