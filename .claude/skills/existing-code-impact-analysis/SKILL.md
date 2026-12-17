---
name: existing-code-impact-analysis
description: Confirms whether a Change modifies existing code, reads the real codebase, and records itemized compatibility, migration/rollback, risk, and test impacts in design.md.
---

# Existing-Code Change Impact Analysis (Method Skill)

Local method Skill invoked in Stage 07 (and Stage 08 if newly discovered during coding).

## Output Landing & Gate
- **Stage 07**: `openspec/changes/<change-id>/design.md#Existing Code Change Impact` (itemized table of affected files/interfaces/tables/tests, compatibility, rollback, and `TEST-xxx` IDs; or `N/A + reason` for pure greenfield Changes). Do not create a separate impact file.
- **Stage 08**: Record newly discovered impact/conflicts in `design/evidence/code-review.md` (or open a BCR/ADR if a frozen baseline is affected).
- **Gate**: Enforced via `python scripts/check-stage.py --step 07 --change-id <change-id>`.

## Hard Red Lines
- Ask the user whether the Change touches existing code instead of guessing; for greenfield Changes, write `N/A + reason` and stop.
- Never claim code was inspected without actually reading the real repository/branch/files; if code is inaccessible or ambiguous, report `BLOCKED`.
- Never modify business code during Stage 07, and never approve compatibility breaks or baseline exceptions on the user's behalf.
