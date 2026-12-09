---
name: detailed-design
description: Author unified detailed design, implementation slice, OpenAPI/IO/interface catalogs, UI action bindings, test cases, and traceability.
---

# Stage 07: Detailed Design, Interface, and Test Design

## Role
Produce the single unified `design.md` (using `templates/change-assets/design/design.md`), complete interface/API/IO/UI/test contracts, update design-phase baseline evidence, and declare the `### Implementation Slice` that governs Stage 08.

## Required Methods & Guidance
- Load `.claude/skills/opensource-reference-research/SKILL.md` (`opensource-reference-research`) to search GitHub, Gitee, or similar platforms for open-source projects implementing comparable features (module design, data model, API/edge-case patterns, reuse vs. custom build, license).
- Load `.claude/skills/existing-code-impact-analysis/SKILL.md` (`existing-code-impact-analysis`) when modifying existing code, and use `brainstorming` + `writing-plans`.
- Consult `process/QUESTION-COVERAGE-CHECKLIST.md` (`07-*`) for technical, contract, security, open-source reference, and failure-path blind spots.

## Execution Flow
1. **Entry**: Run `python scripts/workflow.py check-entry --step 07-detailed-design --change-id <change-id>` and `python scripts/agent-context.py --stage 07 --change <change-id>`.
2. **Unified `design.md`** (copy skeleton from `templates/change-assets/design/design.md`; keep reference-style—point to CSV/YAML by ID instead of duplicating full tables):
   - **`## Design Decisions`**: Fill `### Implementation Slice` (`Primary capability`, `Owner module`, `Related modules`, `Slice type/coverage`, `Code packages`, `Owned paths`, `Integration paths`, `Module card`; optional `Frozen approvals`, `Out of context`), `### Open-Source Reference Projects` (via `opensource-reference-research`: real GitHub/Gitee `https://` repo URLs, access dates, license, feature/implementation lessons, adopt/reject rationale; or `NONE + reason`), and `### Existing Code Change Impact` (via `existing-code-impact-analysis` or `N/A + reason`).
   - **`## Interface Design`**: Reference `api/openapi.yaml` (`x-api-scope: none` when no HTTP API) and `design/interface-catalog.csv` (cross-boundary interfaces; avoid duplicating internal DB/cache calls already in `io-catalog.csv`).
   - **`## Frontend Detailed Design`** (or `N/A + reason`):
     - Finalize `route` and `dom_selector` in `design/figma-layout.csv` (keep geometry/text/font faithful to Stage 06).
     - Create `design/ui-actions.csv` mapping **every page lifecycle event and functional control** across all 8 categories to `navigate` (route + `route_params`), `api` (`operationId` in `openapi.yaml`), `local-ui` (pure presentation state or lifecycle guard/cleanup such as dropdown/submenu expand-collapse, local tab switch, dialog toggle, local sort/filter, unsaved-change leave guard, or timer cleanup — record reason in `notes`, no user approval needed), or user-confirmed `local-only` (business meaning without navigation/API, with `approver` + `confirmed_at`):
       1. **Page lifecycle events & UI feedback** (`lifecycle`): for every page, inventory applicable lifecycle hooks (`onMounted`/`onLoad` initial data/dict fetch, `onShow`/`onActivated` return refresh, `routeChange`/query-param watch, `onPullDownRefresh`/`onReachBottom`, `onBeforeRouteLeave` unsaved-changes guard, `onBeforeUnmount`/`onUnload` cleanup) with their concrete `event`, corresponding API (`operation_id`) / `navigate` / `local-ui` action, and **mandatory `feedback`** (loading/skeleton, success render/toast/navigation, empty state/CTA, error toast/inline error/retry/rollback, or guard confirmation).
       2. **Dropdown buttons / dropdown menu items & selects/pickers/cascaders** (`dropdown`/`select`): **must declare `options_source`** (`api:<operationId>`, `dict:<dictCode>`, `static:<items>`, or `derived:<parent-field>`) in addition to each option/change action (`command`/`change`/`select`) and its `feedback`.
       3. **Menus & tabs** (`menu`/`tab`): every sidebar/top-nav/submenu item and tab must declare its `route` + `route_params` (or `api` / `local-ui`), active highlight, and role/permission visibility in `notes`.
       4. **Buttons, icons & links** (`button`/`icon`/`link`): every primary/secondary/icon button, breadcrumb, and link, with observable `feedback` (loading/disable, success toast/update/navigation, error toast/retry).
       5. **Table / list interactions** (`table`/`pagination`): row actions (view/edit/delete/row "More" dropdown), row click (`id` params), pagination (page/page-size change), column sort/filter, and multi-select + batch operations.
       6. **Search / filter / reset forms & switches** (`form`/`switch`): search/enter-submit (reset page to 1), reset (clear filters + re-fetch), form validation/submit, and status toggle switches (API + error rollback feedback).
       7. **Modals / drawers / confirm dialogs (all internal buttons & events)** (`modal`/`button`/`select`/`form`): treat every modal/drawer/dialog (whether inline or a standalone `PAGE`) as a full interaction scope — inventory its `open`/`opened` event (e.g., edit-mode detail API fetch + form hydration + loading/error feedback), **every internal button, form control, dropdown/select (with `options_source`), and link inside the modal/drawer**, confirm/save (`ok`/`submit`/`confirm` API call + button loading + close modal + refresh parent view + error feedback keeping modal open), cancel/close/mask-close (`cancel`/`close` form reset or unsaved-changes confirmation guard), and destructive-action confirmation (`popconfirm`/confirm dialog).
       8. **Upload / download / export / print & empty/error retry** (`upload`/`button`): upload API + validation/progress feedback, export with active filters, empty-state CTA, and error-state retry.
     - Reference real `element_id` values from `design/ui-actions.csv` in `### Event Handling` (covering both page lifecycle events and interactive controls with their APIs and `feedback`). Never redesign styles/layout/copy; routine states (loading/empty/error/toast/skeleton) may be filled with project tokens and recorded as `UI-DERIVED (routine)` without approver, while non-routine `UI-DERIVED` / `UI-DEVIATION` items still require an approver.
     - For API-driven pages, plan deterministic network-layer fixtures (`design/layout-mock-routes.json`) so Stage 08 verifies layout via `--mock-routes` without hardcoding static business data in page components.
   - **`## Backend Detailed Design`** (or `N/A + reason`):
     - When APIs exist, author `api/openapi.yaml`, `design/api-io-mapping.csv` (every `operationId` → ≥ 1 real IO), and `design/io-catalog.csv` (contracts, timeouts, retries, idempotency, errors).
   - **`## Test Design`**:
     - Author `design/test-cases.csv` (every AC/PAGE/operationId/IO/interface → ≥ 1 `TEST` ID across all affected stacks; failure injection & test doubles explicit). Note that Stage 08/09 `check-test-execution.py` reconciles automated `TEST-xxx` IDs directly against JUnit/Vitest/Playwright test names, and `manual` rows require a concrete `manual_reason`.
     - Include `### Static Analysis` referencing `docs/architecture/quality-gates.json` (or `N/A + reason`) and `design/static-waivers.json` (only when approved Change-scoped waivers are needed).
3. **Traceability & Baseline Evidence**:
   - Build `openspec/changes/<change-id>/traceability.csv` (single traceability aggregate; use `scripts/gen-traceability.py` if available or verify closure).
   - Update `design/baseline-impact.md` (design review conclusion `NO_IMPACT`/`REBASE_REQUIRED`) and write design evidence per constraint in `design/baseline-binding.json`.
   - Refine `tasks.md` with small, verifiable `- [ ]` tasks aligned to the slice.
4. **Stage-End Gates**:
   - `bash scripts/check-design-assets.sh <change-id>`
   - `python scripts/check-design-sections.py --change <change-id>`
   - UI (when applicable): `python scripts/check-ui-actions.py --change <change-id> --strict`
   - API/Interface (when applicable): `bash scripts/validate-openapi.sh openspec/changes/<change-id>/api/openapi.yaml`, `python scripts/check-api-io-mapping.py openspec/changes/<change-id>/api/openapi.yaml openspec/changes/<change-id>/design/api-io-mapping.csv openspec/changes/<change-id>/design/io-catalog.csv`, `python scripts/check-interface-catalog.py --change <change-id> --strict`
   - Tests & Traceability: `python scripts/check-test-cases.py --change <change-id>`, `python scripts/check-traceability.py --file openspec/changes/<change-id>/traceability.csv --strict`, `python scripts/check-api-traceability.py --change <change-id> --strict`
   - Baseline & Slice: `python scripts/check-baseline-impact.py <change-id> --strict`, `python scripts/baseline-governance.py check-change --change-id <change-id> --phase design`, `python scripts/check-change-footprint.py <change-id> --declaration-only`
   - Method evidence: `python scripts/check-method-evidence.py --step 07-detailed-design --evidence workflow/evidence/<change-id>/07-detailed-design.json`

## Input/Output/Handoff Contract
- **Inputs**: Run `python scripts/agent-context.py --stage 07 --change <change-id>` for the lean read set.
- **Outputs**: `design.md`, `design/figma-layout.csv` (completed), `design/ui-actions.csv`, `design/baseline-impact.md`, `design/baseline-binding.json`, `design/test-cases.csv`, `traceability.csv`, and conditional `api/openapi.yaml`, `design/api-io-mapping.csv`, `design/io-catalog.csv`, `design/interface-catalog.csv`, `design/static-waivers.json`.
- **Downstream Handoff**: Approved detailed design, contracts, implementation slice declaration, and test matrix for Stage 08 (07→08 transition acquires the implementation lease).
- **Review & Boundaries**:
  - Generate `workflow/evidence/<change-id>/07-detailed-design.json` and run:
    `python scripts/workflow.py request-review --step 07-detailed-design --change-id <change-id> --evidence workflow/evidence/<change-id>/07-detailed-design.json --summary "<summary>"`
  - Present `templates/workflow/step-handoff-report.md` and end the turn. Advance (`approve` → `transition`) only after explicit user approval. Follow `AGENTS.md`.
