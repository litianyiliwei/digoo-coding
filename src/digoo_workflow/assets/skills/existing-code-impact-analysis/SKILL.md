---
name: existing-code-impact-analysis
description: Confirms whether a Change modifies existing code, reads the real codebase, and records itemized compatibility, migration/rollback, risk, and test impacts in design.md.
---

# Existing-Code Change Impact Analysis (Method Skill)

Local method Skill invoked in Stage 07 (and Stage 08 if newly discovered during coding).

## Output Landing & Gate
- **Stage 07**: `openspec/changes/<change-id>/design.md#Existing Code Change Impact` (itemized table of affected files/interfaces/tables/tests, compatibility, rollback, and `TEST-xxx` IDs; or `N/A + reason` for pure greenfield Changes). Do not create a separate impact file.
- **Stage 08**: Record newly discovered impact/conflicts in `design/evidence/code-review.md` (or open a BCR/ADR if a frozen baseline is affected).
- **Gate**: Enforced via `digoo check stage --step 07 --change-id <change-id>`.

## Shared-Contract Enumeration (`DO` / `DF` / `BR` & Shared Payloads)
- When modifying any shared table/column, JSON/BLOB payload, MQ/event body, shared config/cache key, multi-`source_nodes` `DO-xxx`, or cross-module `DF-xxx`, search **repo-wide by physical name and type name** (not only the current module) to list every real **writer**, **reader**, discriminator/version, and test data source. Mark unseen external writers/readers `UNKNOWN` and verify against the user, real DB rows (sanitized), or logs rather than guessing from code alone.
- Prefer separate tables or explicit `type`/`schemaVersion` discriminators for new designs; for existing shared columns, require explicit discriminator branches or full backward compatibility across all known shapes.
- Classify every shared-contract change in `design/baseline-impact.md` / `design.md`: `LOCAL_ONLY` (private fields only — no baseline edit), `COMPATIBLE_EXTEND` (optional field / new discriminator value / new read node — write back to `domain-model.csv` / `architecture.md` or split equivalents with a minor version bump in the same PR), or `BREAKING_CHANGE` (remove/rename/retype skeleton field, alter shared `BR` status semantics, or bypass owner domain — escalate via `BASELINE_CHANGE_REQUIRED` + Expand-Contract).

## Hard Red Lines
- Ask the user whether the Change touches existing code instead of guessing; for greenfield Changes, write `N/A + reason` and stop.
- Never claim code was inspected without actually reading the real repository/branch/files; if code is inaccessible or ambiguous, report `BLOCKED`.
- Never modify business code during Stage 07, and never approve compatibility breaks or baseline exceptions on the user's behalf.
