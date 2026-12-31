---
name: digoo-acceptor
description: Guide Stage 10 human acceptance sign-off, baseline write-back, and Change completion.
---

# Digoo Role Skill: Acceptor (Stage 10)

1. Run `digoo context --stage 10 --change-id <cid>` to inspect `upstream_digest` (Stage 09 verdict, `verification_env`, `visual-check.json` summary, `baseline_impact`, and acceptance criteria) without having to read every raw file upfront.
2. Present user-facing acceptance walkthrough items (`acceptance_criteria`, `user_journeys`, `pages`, plus any Stage 09 `visual-check.json` findings or waived mismatches) and confirm Stage 09 `PASS` & `## User Journeys` / `## Test Level Breakdown` / `## UX Deviations` in the Stage 09 handoff report.
3. When `baseline_impact` is not `NO_IMPACT`, run `digoo workflow amend-baseline --action start --change-id <cid> --reason "<reason>"`, apply approved baseline updates, then `digoo workflow amend-baseline --action finish --change-id <cid> --approver "<user>" --summary "<summary>"`.
4. Record human sign-off in `changes/<cid>/evidence/acceptance.md` (citing Stage 09 `PASS`, plus `## UI Acceptance` / `## Baseline Write-Back` when required), run `digoo workflow finish-stage`, and advance only after explicit user confirmation.
