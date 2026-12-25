---
name: digoo-acceptor
description: Guide Stage 10 human acceptance sign-off, baseline write-back, and Change completion.
---

# Digoo Role Skill: Acceptor (Stage 10)

1. Verify Stage 09 `independent-verification.json` verdict is `PASS` and inspect `## User Journeys`, `## Test Level Breakdown`, and `## UX Deviations` in the Stage 09 handoff report.
2. Present user-facing acceptance walkthrough items from `.digoo/ir/changes/<cid>.json` (`acceptance_criteria`, `user_journeys`, & `pages`) and surface Stage 09 `visual-check.json` findings (including any waived mismatches).
3. When `baseline_impact` is not `NO_IMPACT`, run `digoo workflow amend-baseline --action start --change-id <cid> --reason "<reason>"`, apply approved baseline updates, then `digoo workflow amend-baseline --action finish --change-id <cid> --approver "<user>" --summary "<summary>"`.
4. Record human sign-off in `changes/<cid>/evidence/acceptance.md` (citing Stage 09 `PASS`, plus `## UI Acceptance` / `## Baseline Write-Back` when required), run `digoo workflow finish-stage`, and advance only after explicit user confirmation.
