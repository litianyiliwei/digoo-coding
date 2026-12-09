---
name: implementation-orchestrator
description: Execute TDD implementation inside the declared Change slice, run verification/UI/static gates, and produce code review and footprint evidence.
---

# Stage 08: Implementation, TDD, Verification, and Code Review

## Role
Implement the approved Change strictly inside its declared `### Implementation Slice`, verify behavior/UI/static quality gates, and hand off clean, reviewable code and footprint evidence to the independent Verifier (Stage 09).

## Recommended Methods
- Load `.claude/skills/opensource-reference-research/SKILL.md` (`opensource-reference-research`) to consult open-source reference code/examples (from Stage 07 or fresh GitHub/Gitee lookups for concrete coding idioms, edge cases, library usage, and test patterns; never copy-paste copyleft code or introduce unapproved dependencies) and record them in `design/evidence/code-review.md` (`## Open-Source Implementation References`).
- `test-driven-development` (red → green → refactor) is recommended (advisory); the hard outcome gate is that every row in `design/test-cases.csv` has passing automated tests.
- `verification-before-completion`: never claim pass without fresh command exit codes.

## Execution Flow

### Phase 1: Entry & Setup
1. `python scripts/workflow.py check-entry --step 08-implementation-orchestrator --change-id <change-id>`
2. `python scripts/baseline-governance.py check-change --change-id <change-id> --phase design`
3. `python scripts/agent-context.py --stage 08 --change <change-id>`
4. `python scripts/implementation-snapshot.py <change-id>` (records entry `implementation-base.json`)
5. `python scripts/code-context.py <change-id>` (when `strategy != none`, use `design/context-manifest.json` `read_set` as the recommended starting point; reading additional files outside `read_set` requires no extra logging—write boundaries are enforced by the footprint gate). Read `tasks.md`, `design.md` structure, and the `read_set` path list first; for multi-platform or multi-capability Changes, avoid preloading all stacks' source files and `figma-code/` into the main session up front—load full contents on demand per active work slice.
6. If `docs/architecture/quality-gates.json` exists and starter rule-pack configs are not yet materialized, copy them with explicit authorization as defined in Stage 03.

### Phase 2: Implement & Test
- **Optional Context Splitting (Self-Managed, Non-Gating)**: For small or single-platform Changes, execute directly in one session. When a Change spans multiple platforms/stacks or multiple heavy capabilities, you may autonomously split Phase 2 into scoped batches or sub-agents—prefer splitting by **platform/stack** first (e.g., backend/contracts first, then each client platform loading only `openapi.yaml` plus its own `figma-code/`, `figma-layout.csv`, `ui-actions.csv`, and `Owned paths`), and further by **capability** if a single platform is still large. No extra approvals or sub-stage gates are required; keep the main session focused on task coordination, conflict resolution, and unified Phase 3–4 convergence.
7. Execute tasks in `openspec/changes/<change-id>/tasks.md` (TDD recommended), consulting real open-source implementations/examples (`opensource-reference-research`) for idiomatic code, edge-case handling, and tests while staying strictly inside `Owned paths` ∪ `Integration paths` (`frozen_paths` require an approved BCR) and never adding unapproved dependencies.
8. Implement every row in `api/openapi.yaml`, `design/api-io-mapping.csv`, `design/io-catalog.csv`, and `design/interface-catalog.csv` with corresponding automated tests from `design/test-cases.csv`.
   - **Database Initialization & Seed Data**: Whenever the Change introduces or updates database initialization / schema migration scripts, include idempotent **required bootstrap/seed data** so the system can run and be verified out of the box (e.g., built-in roles, default administrator account, core permissions/menus, baseline dictionaries/enums, and required initial configuration)—never ship DDL-only initialization scripts missing required seed data. Avoid plaintext production secrets (store password hashes, allow environment-variable override or first-login password change, and document default dev/bootstrap credentials clearly).
9. For UI Changes: port `design/figma-code/PAGE-00N.<ext>` for **visual structure, tokens, and layout only**, wiring real state, routes, APIs, and events from `design/ui-actions.csv` without rewriting styles, layout, or copy. **Never** retain hardcoded static business arrays/forms or discard API return values to satisfy `check-figma-layout.py`; use `design/layout-mock-routes.json` (`--mock-routes`) to inject deterministic API fixtures during layout verification.
   - **Frontend Lifecycle, Interactive Controls & Feedback Implementation**: Walk through `design/ui-actions.csv` and every frontend page/component/modal/drawer template to implement **every page lifecycle event, interactive control, modal/drawer internal button & event, and declared UI `feedback`** (`onMounted`/`onLoad`/`onShow`/`routeChange`/`onPullDownRefresh`/`onReachBottom`/`onBeforeRouteLeave`/`onBeforeUnmount`, `@open`/`@opened`/`@close`/`@closed`/`@cancel`/`@ok`/`onOpen`/`onClose`/`onCancel`/`onOk`, plus `@click`, `@tap`, `@change`, `@command`, `@select`, `@current-change`, `@size-change`, `@sort-change`, `@selection-change`, `@tab-click`, `@confirm`, `@submit`, `onClick`, `onChange`, `onSubmit`):
     - **Page lifecycle events & feedback (`lifecycle`)**: wire every `onMounted`/`onLoad` initial fetch, `onShow`/`onActivated` refresh, route/param watch, pull-down refresh/reach-bottom pagination, and `onBeforeRouteLeave`/`onBeforeUnmount` guard/cleanup to its declared API/action and implement its declared `feedback` (loading/skeleton, success render/toast/navigation, empty state/CTA, error toast/inline error/retry/rollback).
     - **Dropdown buttons / selects / cascaders**: fetch and populate real options from the declared `options_source` (`api:<opId>` consuming return values, `dict`, `static`, or cascading `derived` state — never empty `<select></select>` or hardcoded fake data) and wire every dropdown menu option/command and `@change` linkage.
     - **Menus & tabs**: wire every sidebar/top-nav/submenu item and tab to its real `route` + `route_params` / API / view state, active highlight, and role-based visibility.
     - **Tables, pagination, sorting, search/reset & switches**: implement row actions, row-click navigation, pagination (page/page-size change), column sorting, multi-select + batch bar, search (resetting page to 1), reset (clearing filters **and** re-fetching), and status switches (calling status API with rollback on failure).
     - **Modals / drawers / confirm dialogs (all internal buttons & events), upload / export & empty/error retry**: implement every modal/drawer's `open`/`opened` detail fetch + form hydration, every internal button/select/form control inside the modal/drawer, confirm/save (`ok`/`submit`/`confirm` API + loading + close + parent list refresh + error retention), cancel/close/mask-close (reset form state or unsaved-changes guard), destructive confirmation dialogs, file upload/validation, export/download carrying active filters, empty-state CTA, and error-state retry.
     - Never leave unbound controls, dead `javascript:` links, empty `() => {}` / `console.log`-only handlers, or placeholder toast/alert stubs; cover each control's `TEST-xxx` ID in automated frontend tests.
10. Update `- [x]` checkboxes in `tasks.md`. Create/update `<module_path>/MODULE.md` when creating a new module or changing a module's external contract; for minor internal edits, update at your discretion.

### Phase 3: Verify & Evidence
> Execution order and intermediate re-runs (such as running `run-quality-gates.py` during debugging) are AI-owned; final submission relies on fresh `verify-before-completion.py` results and running `check-change-footprint.py` **after the last edit**.
11. Run the completion verification script (final pass):
    `python scripts/verify-before-completion.py <change-id> [--test-dir <dir>] --static-identity <builder-id>`
    (`--test-dir` is optional when `docs/architecture/quality-gates.json` exists; affected tech stacks are auto-detected from the Change diff). This runs each affected stack's tests + `check-test-execution.py` (`design/evidence/test-execution-check.json`) + `check-ui-wiring.py` (`design/evidence/ui-wiring-check.json`, for UI Changes) + `smoke` (`design/evidence/smoke-check.json`, when configured) + static gates (`design/evidence/static-analysis.json`, when adopted).
12. For UI Changes, run:
    - `python scripts/check-figma-layout.py --change <change-id> --base-url <url> [--mock-routes openspec/changes/<change-id>/design/layout-mock-routes.json]` → produces `design/evidence/figma-layout-check.json`
    - `python scripts/check-design-tokens.py --change <change-id> --tokens <token.css>`
13. Have an **independent Reviewer** (subagent or human; `Reviewer/tool != Builder identity`, no Builder self-review) write `openspec/changes/<change-id>/design/evidence/code-review.md` (using `templates/change-assets/evidence/code-review.md`, including `## Open-Source Implementation References` with real `https://` URLs consulted or `NONE + reason`, and referencing `ui-wiring-check.json`, `test-execution-check.json`, and `smoke-check.json` when applicable; reference JSON paths and explain only differing/`UI-DERIVED` PAGEs; never use screenshots) and run `python scripts/check-code-review.py --change <change-id> --strict`.
14. Update implementation evidence in `design/baseline-binding.json` and run `python scripts/baseline-governance.py check-change --change-id <change-id> --phase implementation`.

### Phase 4: Freeze Footprint & Submit (Footprint Must Run After Last Edit)
15. Run `python scripts/check-change-footprint.py <change-id>` **after your final file edit** (produces `design/evidence/implementation-diff.json` matching the final tree).
16. Run `python scripts/check-method-evidence.py --step 08-implementation-orchestrator --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json`.

## Input/Output/Handoff Contract
- **Inputs**: Run `python scripts/agent-context.py --stage 08 --change <change-id>` plus `design/context-manifest.json` `read_set`.
- **Outputs**: Source code/migrations/database initialization scripts (DDL + required idempotent seed data such as roles, default admin account, and baseline dictionaries)/tests, updated `tasks.md`, `<module_path>/MODULE.md` (when new module or external contract changes), `design/evidence/code-review.md`, `implementation-base.json`, `implementation-diff.json`, `design/context-manifest.json`, and conditional `figma-layout-check.json`, `ui-wiring-check.json`, `test-execution-check.json`, `smoke-check.json`, `layout-mock-routes.json`, `static-analysis.json`, `static-analysis-logs/`.
- **Downstream Handoff**: Verified code revision, diff fingerprint, and Builder evidence for independent verification (Stage 09).
- **Review & Boundaries**:
  - Generate `workflow/evidence/<change-id>/08-implementation-orchestrator.json` and run:
    `python scripts/workflow.py request-review --step 08-implementation-orchestrator --change-id <change-id> --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json --summary "<summary>"`
  - Present `templates/workflow/step-handoff-report.md` and end the turn. Under `standard` policy, advance (`approve` → `transition`) only after explicit user approval; under `risk-based` policy (`STATUS=RISK_BASED_FAST_TRACK`), `transition` may run after all gates pass. Never run Stage 09 in the Builder session. Follow `AGENTS.md`.
