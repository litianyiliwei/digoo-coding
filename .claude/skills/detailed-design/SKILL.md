---
name: detailed-design
description: Author unified detailed design, implementation slice, OpenAPI/IO/interface catalogs, UI action bindings, test cases, and traceability.
---

# Stage 07: Detailed Design, Interface, and Test Design

## Role
Produce the single unified `design.md` (`templates/change-assets/design/design.md`), complete interface/API/UI/test contracts, design-phase baseline evidence, and `### Implementation Slice` governing Stage 08.

## Required Methods & Conditional References
- `opensource-reference-research` (`.claude/skills/opensource-reference-research/SKILL.md`): consult comparable open-source feature designs (in `standard` profile, record real `https://` URLs or `NONE + reason` in `design.md` `### Open-Source Reference Projects`).
- `existing-code-impact-analysis` (`.claude/skills/existing-code-impact-analysis/SKILL.md`): load **only** when modifying existing code.
- `.claude/skills/detailed-design/references/ui-actions-guide.md`: load **only** for UI Changes (lifecycle hooks, control bindings, `options_source`, `response_fields`, and `UI-DERIVED` rules).
- **Infer-first design**: upstream specs and UI are frozen—adopt clear conventions with `ASSUMED: <basis>` and record trade-offs only for genuine architecture/state-machine/third-party forks.
- Review the `07-*` checklist printed by `agent-context.py --stage 07 --change <change-id>` (open `process/QUESTION-COVERAGE-CHECKLIST.md` only if full interview phrasing is needed).

## Execution Flow
1. **Entry**: Run `python scripts/workflow.py check-entry --step 07-detailed-design --change-id <change-id>` and `python scripts/agent-context.py --stage 07 --change <change-id>`.
2. **Unified `design.md`** (reference-style; cite CSV/YAML by ID instead of duplicating tables):
   - **Baseline Reuse & Backport Rule**: Reuse Stage 03 shared mechanisms (`api-conventions.md`, `frontend-conventions.md`, `logical-erd.md`) without redesigning them locally; state only Change-specific parameters/permissions/errors/exceptions. If a project-wide mechanism is missing from Stage 03, classify it as `BASELINE_CHANGE_REQUIRED` in `design/baseline-impact.md` (`## 5` & `## 6`) and backport it into Stage 03 via `baseline-governance.py open-amendment` before freezing Stage 07.
   - **`## Design Decisions`**: Fill `### Implementation Slice` (`Primary capability`, `Owner module`, `Related modules`, `Slice type/coverage`, `Code packages`, `Owned paths`, `Integration paths`, `Module card`), `### Open-Source Reference Projects`, and `### Existing Code Change Impact` (or `N/A + reason`).
   - **`## Interface Design`**:
     - Inherit every in-scope entity's CRUD, source/destination, and event requirements from `design/user-stories.md` (`## Data Object Operations & Events`).
     - Reference `api/openapi.yaml` (`x-api-scope: none` if no HTTP API) and conditional `design/interface-catalog.csv` (optional in `lite`). Every 2xx JSON response **must** declare concrete field-level `properties` (enforced by `scripts/check-openapi-schema.py`).
     - Declare **CRUD Completeness** (Create/List/Detail/Update/Delete/State Transitions mapped to `operationId` or `N/A + reason`) and **Read-After-Write Association Closure** (every persisted entity and join/binding table written by an API must have a matching read API/IO from the **same** backing table in `design/io-catalog.csv`, enforced by `check-api-io-mapping.py --strict`, or explicit `write-only:`/`read-in:` in `notes`).
   - **`## Frontend Detailed Design`** (or `N/A + reason`): Load `references/ui-actions-guide.md`, complete `design/figma-layout.csv` (`route`/`dom_selector`, plus optional `trigger_selector`/`dismiss_selector` for modals/drawers so runtime layout assertions verify modal DOM structure too; optional in `lite`), author `design/ui-actions.csv` (including `request_fields` for write API actions cross-checked against OpenAPI `requestBody`, and concrete candidate/disabled/empty-submit rules in `feedback` for modal/picker open rows), and reference `element_id` in `### Event Handling`.
   - **`## Backend Detailed Design`** (or `N/A + reason`): Author `api/openapi.yaml`, `design/api-io-mapping.csv` & `design/io-catalog.csv` (`standard` profile), idempotent DB seed/migration plan, and `design.md` **Field Inventory** (declare dedicated typed Request/Response DTO/VO types matching `api/openapi.yaml`—never raw `Map<String, Object>` business payloads and never direct DB entity `*DO`/`*PO`/`*Entity` exposure; every OpenAPI response field must map to a real DB column, persisted entity attribute, or explicit derived/computed source—if unpersisted, add the migration column or narrow `api/openapi.yaml`, never plan hardcoded placeholder literals), **ID Vocabulary** (DB ↔ API ↔ UI), and **CRUD Completeness**.
   - **`## Test Design`**: Author `design/test-cases.csv` covering every AC/PAGE/operationId/IO/Interface across affected stacks (`TEST-xxx`, `manual_reason` for manual rows, and mandatory **Edit → Reload Round-Trip** field-persistence assertions for every CRUD resource with both `GET` and `POST`/`PUT`/`PATCH`, enforced by `check-test-cases.py --strict`). Fill `### Static Analysis` (`docs/architecture/quality-gates.json` or `N/A + reason`) and conditional `design/static-waivers.json`.
3. **Traceability & Baseline Evidence**: Build `traceability.csv` (optional in `lite`), update `design/baseline-impact.md` (`NO_IMPACT`/`REBASE_REQUIRED`), write design evidence in `design/baseline-binding.json`, and refine `tasks.md`.
4. **Stage-End Gates**:
   - `bash scripts/check-design-assets.sh <change-id>` & `python scripts/check-design-sections.py --change <change-id>`
   - UI: `python scripts/check-ui-actions.py --change <change-id> --strict`
   - API (when applicable): `python scripts/check-openapi-schema.py openspec/changes/<change-id>/api/openapi.yaml` & `bash scripts/validate-openapi.sh openspec/changes/<change-id>/api/openapi.yaml` (plus `check-api-io-mapping.py`, `check-interface-catalog.py`, `check-api-traceability.py`, `check-traceability.py` in `standard` profile)
   - Tests, Baseline & Slice: `python scripts/check-test-cases.py --change <change-id>`, `python scripts/check-baseline-impact.py <change-id> --strict`, `python scripts/baseline-governance.py check-change --change-id <change-id> --phase design`, `python scripts/check-change-footprint.py <change-id> --declaration-only`, `python scripts/check-method-evidence.py --step 07-detailed-design --evidence workflow/evidence/<change-id>/07-detailed-design.json` (skipped in `lite`).

## Input/Output/Handoff Contract
- **Inputs**: Run `python scripts/agent-context.py --stage 07 --change <change-id>` for the lean read set.
- **Outputs**: `design.md`, `design/ui-actions.csv`, `design/test-cases.csv`, `design/baseline-impact.md`, `design/baseline-binding.json`, conditional `api/openapi.yaml`, `design/static-waivers.json`, and (`standard` profile) `design/figma-layout.csv`, `design/api-io-mapping.csv`, `design/io-catalog.csv`, `design/interface-catalog.csv`, `traceability.csv`.
- **Downstream Handoff**: Approved detailed design, contracts, implementation slice, and test matrix for Stage 08 (07→08 acquires the implementation lease).
- **Review & Boundaries**:
  - Generate `workflow/evidence/<change-id>/07-detailed-design.json` and run `python scripts/workflow.py request-review --step 07-detailed-design --change-id <change-id> --evidence workflow/evidence/<change-id>/07-detailed-design.json --summary "<summary>"`.
  - Present `templates/workflow/step-handoff-report.md` and end the turn. Advance (`approve` → `transition`) only after explicit user approval. Follow `AGENTS.md`.
