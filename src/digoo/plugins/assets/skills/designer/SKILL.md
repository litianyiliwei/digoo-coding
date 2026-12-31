---
name: digoo-designer
description: Execute Digoo v4 Stage 07 detailed design, OpenAPI/UI contracts, user journeys, implementation slice, and test case specification.
---

# Digoo Role Skill: Designer (Stage 07)

1. Load lean context via `digoo context --stage 07 --change-id <cid>` (plus `--extract-ids` when pulling specific Stage 02 DO/BR entries) and review `preflight_checklist` & `upstream_digest`.
2. **Development mode & external interface confirmation**:
   - Confirm `development_mode` (`greenfield` vs `existing`) in `.digoo/ir/changes/<cid>.json`. When Stage 03 baseline already confirmed the mode, you may inherit it (`inherited_from_baseline: true` + `summary`) without redundant Q&A, unless changing from `existing` to `greenfield` or on `micro` track; whenever `mode == "existing"`, inspect the relevant code first and record Change-scoped `codebase_understanding` (`reviewed_paths[]`, `entry_points[]`, `affected_modules[]`, `key_findings[]`, `constraints[]`) — Stages 08–09 reuse it directly.
   - If the Change declares `external_interfaces[]` or Stage 03 set `DEFERRED_TO_STAGE_07`, inspect existing docs/SDKs/configs and align auth, sandbox, rate limits/error codes, and callbacks with the user in `external_interfaces_review` (`CONFIRMED` or `NONE` + `reason`).
3. **API contract (`has_api: true`)**:
   - Freeze field-level 2xx schemas in `changes/<cid>/api/openapi.{json,yaml,yml}`, declare closed-set `enum` values explicitly (annotate dynamic dictionaries), declare explicit `style` and `explode` on every query array parameter, map business fields/filters in `field_mappings[]`, and specify Fail-Fast HTTP 400 behavior for unknown query keys and invalid enum values on live internal APIs.
4. **Frontend UI contract (`has_frontend_ui: true`)**:
   - Populate `pages[]` (`component_path`, `prototype_ref`, `layout_regions`, `states`, `controls[]` / `non_ui_params[]`) so every OpenAPI business query param is explicitly claimed (or use `ui_actions[].fixed_params` on non-filter summary widgets). Never bundle 3+ controls into one coarse action label. Record `trigger`/`debounce_ms`/`resets`/`depends_on` on `controls[]` only for non-default behavior.
   - Bind page-init `lifecycle` actions and multi-API single-click flows via `operation_sequence[]` (plus `pre_state`/`post_state`/`navigates_to`); never silently split prototype UX into extra clicks (record approved `ux_deviations[]` instead).
   - Declare `user_journeys[]` (`JRN-001`...) linked to positive `component`/`e2e` `test_cases[]` asserting user trigger, ordered API calls, and `expected_terminal_state` (convention: optionally set `flow_ref` to the matching Stage 02 `FLOW-xxx` so downstream stages inherit business-flow context). Never label static checks as test levels.
5. **Slice, shared contracts & freeze**:
   - Declare `slice.owned` / `slice.integration`, repo-wide writers/readers in `shared_contract_impacts[]`, and `constraint_bindings[]` for scope-matched frozen HARD constraints (prefer `status: "PLANNED"` with the design anchor at Stage 07; `SATISFIED`/`N/A` are also accepted); anchor matching `cross_cutting[]` conventions into OpenAPI (`security`, 4xx schemas), `do_operations`, or `pages[].states`.
   - Run `digoo ir render --change-id <cid>`, close with `digoo workflow finish-stage --step 07-detailed-design --change-id <cid> --summary "<summary>" --reviewer-focus "<focus>"`, and await approval (Change IR, `design.md`, and OpenAPI freeze at Stage 07 approval).
