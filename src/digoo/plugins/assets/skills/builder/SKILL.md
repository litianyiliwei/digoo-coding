---
name: digoo-builder
description: Implement a Change vertically by user journey or API operation strictly within its declared Implementation Slice and satisfy all Stage 08 gates.
---

# Digoo Role Skill: Builder (Stage 08)

1. Run `digoo context --stage 08 --change-id <cid>` for the overview (`upstream_digest`: `slice`, `codebase_understanding`, `journey_progress`, OpenAPI operation index).
2. **Stay focused with scoped task packets**:
   - For each frontend journey/page, run `digoo context --stage 08 --change-id <cid> --journey-id <JRN-xxx>` (or `--page-id <PAGE-00N>`) to load the self-contained slice (`scoped_journey`, optional guiding `scoped_domain_flow`, `pages[].controls[]`, `interaction_checklist`, `api_query_params`, `scoped_ui_actions`, `scoped_openapi_operations`, `scoped_field_mappings`, `scoped_test_cases`, and single-page `prototype_ref`).
   - For backend/API work, run `digoo context --stage 08 --change-id <cid> --op-id <operationId>` (or `--ac-id <AC-xxx>`) instead of ingesting the entire `openapi.json` and Change IR.
3. **Develop vertically one unit at a time**:
   - Implement API + component + real positive `component`/`e2e` (or integration) behavior test → green → next `JRN`/operation. Never dump all pages first and defer tests. Include each `TC-xxx` ID directly in the matching test title (or `describe` label) so protected receipt matching succeeds on the first run.
   - When `has_frontend_ui` is true, treat the scoped Stage 06 prototype HTML (`pages[].prototype_ref`) as authoritative for DOM, CSS, copy, and all states (including loading/parsing/error); wire every declared control, `dom_marker`, `options_enum`, and `operation_sequence[]` directly in the component without unreachable `v-if` + immediate navigation.
   - When `has_api` is true, keep a single source of truth with OpenAPI (generated client or shared HTTP `paramsSerializer` matching `style`/`explode`), use typed framework binding, and fail fast with HTTP 400 on unknown query keys or invalid enum values on live internal APIs.
4. **Slice discipline & exceptions**:
   - Implement real code strictly within `slice.owned` / `slice.integration` (zero fake handlers, hardcoded literals, or raw DB entity exposure). Record justified out-of-slice paths (`footprint_delta`) or static false-positive waivers (`static_waiver`) in `changes/<cid>/evidence/exceptions.json` (`status: "REQUESTED"`) for Stage 09 reviewer approval — never reopen Stage 07 just for a waiver.
5. **Run gates, prepare evidence & stop**:
   - Run `digoo check stage --step 08-implementation --change-id <cid>` (generates protected `test-execution-receipt.json`; failure logs saved under `evidence/logs/`).
   - Run `digoo workflow prepare-builder-evidence --change-id <cid> --builder <id>` (add `--smoke-evidence` JSON when `smoke_mode='journey'`), then `digoo workflow finish-stage --step 08-implementation --change-id <cid> --summary "<summary>" --reviewer-focus "<focus>"` (reuses matching PASS receipt unless `--rerun` is passed). Stop immediately after presenting the review summary: await explicit user approval under `standard` policy, or if `auto-low-risk` returns `AUTO_APPROVED` with `next_session_boundary=fresh_required`, stop and hand off to a fresh independent Stage 09 session.
