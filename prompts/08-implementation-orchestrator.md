# Prompt 08: Implementation, TDD, Verification, and Code Review

- Stage: `08-implementation-orchestrator` | Skill: `.claude/skills/implementation-orchestrator/SKILL.md`
- On-demand refs: active `references/stack-*.md` (shown by `stage08-init.py`), Phase 3 `references/code-review-checklist.md`, optional `opensource-reference-research`
- Change ID & running UI URL (if UI): `<change-id; url or N/A>`

## Entry
1. `python scripts/stage08-init.py <change-id>` (runs `workflow.py check-entry`, baseline check, snapshot, `code-context`, and prints a compact Work Card + active stack refs)

Follow `.claude/skills/implementation-orchestrator/SKILL.md` (load stack contracts/files on demand; use `design/footprint-delta.json` for Reviewer-approved non-frozen utility tweaks).

## Mandatory Deliverable Handoff
- Run `verify-before-completion.py <change-id> --static-identity <builder>`, independent `check-code-review.py --change <change-id> --strict`, `baseline-governance.py check-change --phase implementation`, and `check-change-footprint.py <change-id>`.
- Generate evidence (`gen-stage-evidence.py`), run `workflow.py request-review`, render handoff via `render-handoff.py`, and end the turn. Run `workflow.py approve` and `transition` only after the user explicitly approves (or under `risk-based` fast-track); never run Stage 09 in the Builder session.
