---
name: detailed-design
description: Author unified detailed design, implementation slice, OpenAPI/IO/interface catalogs, UI action bindings, test cases, and traceability.
---

# Stage 07: Detailed Design, Interface, and Test Design

## Role
Produce the single unified `design.md` (`templates/change-assets/design/design.md`), complete interface/API/UI/test contracts, update design-phase baseline evidence, and declare `### Implementation Slice` governing Stage 08.

## Required Methods & Guidance
- `opensource-reference-research` (`.claude/skills/opensource-reference-research/SKILL.md`): consult comparable open-source feature designs (in `standard` profile, record real `https://` URLs or `NONE + reason` in `design.md` `### Open-Source Reference Projects`).
- `existing-code-impact-analysis` (`.claude/skills/existing-code-impact-analysis/SKILL.md`) when modifying existing code.
- **Infer-first design**: upstream specs and UI are already frozen—default to adopting clear conventions with `ASSUMED: <basis>` and recording trade-offs in `design.md` only when genuine architecture/state-machine/third-party forks exist (no external `brainstorming` or `writing-plans` plugin needed; `design.md` + `tasks.md` + `test-cases.csv` is the authoritative plan).
- Consult `process/QUESTION-COVERAGE-CHECKLIST.md` (`07-*`) for contract, security, and failure-path blind spots.

## Execution Flow
1. **Entry**: Run `python scripts/workflow.py check-entry --step 07-detailed-design --change-id <change-id>` and `python scripts/agent-context.py --stage 07 --change <change-id>`.
2. **Unified `design.md`** (reference-style; point to CSV/YAML by ID instead of duplicating full tables):
   - **Baseline Reuse & Backport Rule**: Shared project-wide mechanisms (e.g., request token attachment / 401 refresh queue, unified response/error envelope, pagination/time/precision, global state & logout cleanup, route/permission guards, `TraceId`/audit/tenant/soft-delete/rate-limit/idempotency aspects) belong in the Stage 03 baseline (`api-conventions.md`, `frontend-conventions.md`, `logical-erd.md`). `design.md` MUST only reference them and state Change-specific parameters/usage/exceptions (e.g., permission codes, resource ownership, Change-specific business errors). **If Stage 07 discovers a missing or underspecified project-wide mechanism, do NOT bury it in `design.md`** — classify it as `BASELINE_CHANGE_REQUIRED` in `design/baseline-impact.md` (`## 5` & `## 6`) and backport/amend it into Stage 03 via `baseline-governance.py open-amendment` (with owner approval) before freezing Stage 07.
   - **`## Design Decisions`**: Fill `### Implementation Slice` (`Primary capability`, `Owner module`, `Related modules`, `Slice type/coverage`, `Code packages`, `Owned paths`, `Integration paths`, `Module card`; optional `Frozen approvals`, `Out of context`), `### Open-Source Reference Projects`, and `### Existing Code Change Impact` (or `N/A + reason`).
   - **`## Interface Design`**: Reference `api/openapi.yaml` (`x-api-scope: none` if no HTTP API) and conditional `design/interface-catalog.csv` (cross-boundary interfaces; optional in `lite`). Every 2xx JSON response in `api/openapi.yaml` **must** declare a concrete field-level schema (`properties` on every object/nested item; no bare `type: object` or untyped `items: { type: object }`), enforced by `scripts/check-openapi-schema.py`. Declare a **CRUD Completeness** check for every in-scope entity (Create / List / Detail / Update / Delete / State Transition — each mapped to an `operationId` or explicit `N/A + reason`) and **Read-After-Write Association Closure** (every persisted data object and join/binding table written by an API — such as `addMembers`/`bindPermissions`/`setGrant` — must have a matching read API/IO returning the persisted records/association IDs from the **same** backing table so UIs never guess bindings from an unrelated column; enforced in `design/io-catalog.csv` by `check-api-io-mapping.py --strict`, with explicit `write-only: <reason>` or `read-in: <source>` in `notes` for intentional write-only sinks).
   - **`## Frontend Detailed Design`** (or `N/A + reason`):
     - Complete `route` and `dom_selector` in `design/figma-layout.csv` (when present; optional in `lite`).
     - Author `design/ui-actions.csv` mapping every **page lifecycle hook** (`element_type=lifecycle`: `onMounted`/`onLoad`/`onShow`/`routeChange`/`onPullDownRefresh`/`onReachBottom`/`onBeforeRouteLeave`/`onBeforeUnmount` with concrete `event`, action, and mandatory `feedback`) and every **interactive control** (buttons/icons/links, dropdowns/selects with mandatory `options_source`, menus with `route`+`route_params`+visibility, tabs, table row/pagination/sort/batch, forms/switches, modals/drawers including `open` detail fetch + internal controls + `ok`/`submit` save/close/refresh + `cancel`/`close` reset/guard, upload/export, retry) to `api` (`operationId` in `openapi.yaml` + **`response_fields`** listing the exact OpenAPI 2xx response field paths consumed/rendered, or `NONE` for void mutations, cross-checked against `openapi.yaml`), `navigate`, `local-ui` (reason in `notes`), or user-confirmed `local-only` (`approver` + `confirmed_at`). Reference `element_id` in `### Event Handling` without duplicating the CSV.
     - Keep Stage 06 visual layout/copy intact (`UI-DERIVED (routine)` allowed without approver for loading/empty/error/toast/skeleton; non-routine `UI-DERIVED`/`UI-DEVIATION` require approver). Plan `design/layout-mock-routes.json` for API-driven pages when layout verification is enabled.
   - **`## Backend Detailed Design`** (or `N/A + reason`):
     - Author `api/openapi.yaml` (field-level 2xx response schemas mandatory) and in `standard` profile: `design/api-io-mapping.csv` and `design/io-catalog.csv`. Plan required idempotent DB seed/bootstrap data alongside schema migrations.
     - Mandatory contract tables in `design.md` (`### Domain Types and Methods` & `### Interface Inventory`): **Field Inventory** (canonical field name, type, nullability, constraints, DB/API mapping), **ID Vocabulary** (entity → DB column → API field → UI prop, forbidding ad-hoc aliases like mixing `farm_id`/`farmId`/`id`), and **CRUD Completeness** (Create/List/Detail/Update/Delete/State transitions covered or `N/A + reason`).
   - **`## Test Design`**:
     - Author `design/test-cases.csv` covering every AC/PAGE/operationId/IO/Interface across all affected stacks with concrete `TEST-xxx` IDs (reconciled by `check-test-execution.py` in Stage 08/09) and `manual_reason` for manual rows. For write/binding mutations, assert post-write read/list visibility from the same backing table (not merely HTTP 2xx on the write call).
     - Include `### Static Analysis` referencing `docs/architecture/quality-gates.json` (or `N/A + reason`) and conditional `design/static-waivers.json`.
3. **Traceability & Baseline Evidence**:
   - Build `openspec/changes/<change-id>/traceability.csv` (optional in `lite`).
   - Update `design/baseline-impact.md` (`NO_IMPACT`/`REBASE_REQUIRED`), write design evidence in `design/baseline-binding.json`, and refine `tasks.md` into small verifiable `- [ ]` tasks.
4. **Stage-End Gates**:
   - `bash scripts/check-design-assets.sh <change-id>` and `python scripts/check-design-sections.py --change <change-id>`
   - UI: `python scripts/check-ui-actions.py --change <change-id> --strict`
   - API (when applicable): `python scripts/check-openapi-schema.py openspec/changes/<change-id>/api/openapi.yaml` and `bash scripts/validate-openapi.sh openspec/changes/<change-id>/api/openapi.yaml` (plus `check-api-io-mapping.py`, `check-interface-catalog.py`, `check-api-traceability.py`, `check-traceability.py` in `standard` profile)
   - Tests, Baseline & Slice: `python scripts/check-test-cases.py --change <change-id>`, `python scripts/check-baseline-impact.py <change-id> --strict`, `python scripts/baseline-governance.py check-change --change-id <change-id> --phase design`, `python scripts/check-change-footprint.py <change-id> --declaration-only`, `python scripts/check-method-evidence.py --step 07-detailed-design --evidence workflow/evidence/<change-id>/07-detailed-design.json` (skipped in `lite`).

## Input/Output/Handoff Contract
- **Inputs**: Run `python scripts/agent-context.py --stage 07 --change <change-id>` for the lean read set.
- **Outputs**: `design.md`, `design/ui-actions.csv`, `design/test-cases.csv`, `design/baseline-impact.md`, `design/baseline-binding.json`, conditional `api/openapi.yaml`, `design/static-waivers.json`, and (`standard` profile) `design/figma-layout.csv`, `design/api-io-mapping.csv`, `design/io-catalog.csv`, `design/interface-catalog.csv`, `traceability.csv`.
- **Downstream Handoff**: Approved detailed design, contracts, implementation slice declaration, and test matrix for Stage 08 (07→08 acquires the implementation lease).
- **Review & Boundaries**:
  - Generate `workflow/evidence/<change-id>/07-detailed-design.json` and run `python scripts/workflow.py request-review --step 07-detailed-design --change-id <change-id> --evidence workflow/evidence/<change-id>/07-detailed-design.json --summary "<summary>"`.
  - Present `templates/workflow/step-handoff-report.md` and end the turn. Advance (`approve` → `transition`) only after explicit user approval. Follow `AGENTS.md`.
