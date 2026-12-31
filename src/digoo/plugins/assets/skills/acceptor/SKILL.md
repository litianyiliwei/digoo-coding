---
name: digoo-acceptor
description: Guide Stage 10 human acceptance sign-off, baseline write-back, and Change completion.
---

# Digoo Role Skill: Acceptor (Stage 10)

1. Run `digoo context --stage 10 --change-id <cid>` to inspect the self-contained `upstream_digest` (`stage09_verification` verdict & env, `visual_check` summary & any page issues, `exceptions_summary`, `baseline_impact`, `acceptance_criteria`, and `user_journeys` with entry pages & terminal states) — do not scan `.digoo/evidence/**` raw packets unless the user asks for details.
2. Present the user-facing acceptance walkthrough from `upstream_digest` (`acceptance_criteria`, `user_journeys`, Stage 09 `PASS` verdict, and any `visual_check.issues` or `exceptions_summary` items) and confirm explicit human sign-off.
3. When `baseline_impact` is not `NO_IMPACT`, run `digoo workflow amend-baseline --action start --change-id <cid> --reason "<reason>"`, apply approved baseline updates, then `digoo workflow amend-baseline --action finish --change-id <cid> --approver "<user>" --summary "<summary>"`.
4. Record human sign-off in `changes/<cid>/evidence/acceptance.md` (citing Stage 09 `PASS`, plus `## UI Acceptance` / `## Baseline Write-Back` when required), run `digoo workflow finish-stage --step 10-acceptance --change-id <cid> --summary "<summary>" --reviewer-focus "<focus>"`, and advance only after explicit user confirmation.
