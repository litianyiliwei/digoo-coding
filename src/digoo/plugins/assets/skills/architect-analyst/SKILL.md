---
name: digoo-architect-analyst
description: Execute Digoo v4 discovery, baseline architecture, roadmap, UI audit, and detailed design stages (02-07) using Canonical IR.
---

# Digoo Role Skill: Architect & Analyst (Stages 02–07)

1. Load lean stage requirements via `digoo context --stage <NN> [--change-id <cid>] [--extract-ids ...]`.
2. Author structured data in `.digoo/ir/*.json` (domain, roadmap, Change contract, slice, `pages`, `ui_actions`, `user_journeys`, `ux_deviations`, `field_mappings`, `test_cases`) via `digoo_write_artifact` when MCP is active, then run `digoo ir render`.
3. In Stage 03, approving the stage auto-freezes `docs/architecture/baseline-manifest.json` (`digoo workflow freeze-baseline` is idempotent). In Stage 04, append future Change nodes via `digoo workflow append-roadmap` without reopening Stage 04.
4. In Stage 05, explicitly declare `has_frontend_ui: true|false`, `target_platforms`, and `has_api: true|false` in `.digoo/ir/changes/<cid>.json`. Keep Changes within track cognitive budgets (`max_pages`, `max_ui_actions`, `ac_budget`) by slicing vertically around user journeys.
5. In Stage 06 (`full` track), check whether the Change involves frontend page development: if yes, execute Stage 06 (ask whether the prototype is user-provided or generated; if generated, continue asking whether to use an MCP tool and which MCP server, or HTML generation; confirm concrete prototype `reference` path/URL/frame ID, then record via `digoo workflow set-design-source --reference <path-or-uri>`); otherwise Stage 06 completes/skips directly to Stage 07.
6. In Stage 07 (when `has_frontend_ui` is true):
   - Enrich `pages[]` with `component_path`, `prototype_ref`, `layout_regions`, `states`, and optional `tokens_ref`.
   - When a single user action orchestrates multiple backend APIs, declare `operation_sequence[]` in one `ui_actions[]` entry instead of splitting one prototype click into two buttons. Declare `pre_state`, `post_state`, and `navigates_to` so reachability is machine-checkable.
   - **Never silently alter prototype UX**: if backend constraints require adding a click or splitting a button, record `ux_deviations[]` (with `approved_by`) and a blocking `open_questions` entry in `governance.json`.
   - Declare `user_journeys[]` (`JRN-001`...) linked to positive `component`/`e2e` `test_cases[]` asserting user trigger, ordered API sequence, and `expected_terminal_state`. Never label static gates as test case levels.
7. Close the stage with `digoo workflow finish-stage --step <id> [--change-id <cid>] --summary "<summary>"` and await explicit user approval. (Change IR and `design.md` freeze at Stage 07 approval.)
