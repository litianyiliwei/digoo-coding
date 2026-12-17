---
name: detailed-design
description: Author unified detailed design, implementation slice, OpenAPI/UI action contracts, and test cases.
---

# Stage 07: Detailed Design, Interface, and Test Design

## Role
Produce the unified `design.md`, machine-verifiable interface/UI/test contracts (`api/openapi.yaml`, `design/ui-actions.csv`, `design/test-cases.csv`), design-phase baseline evidence, and `### Implementation Slice` governing Stage 08.

## Required Methods & Conditional References
- `opensource-reference-research` (`.claude/skills/opensource-reference-research/SKILL.md`): consult comparable open-source feature designs when helpful (mandatory URL/`NONE + reason` in `design.md` only in `standard` profile).
- `existing-code-impact-analysis` (`.claude/skills/existing-code-impact-analysis/SKILL.md`): load **only** when modifying existing code.
- `.claude/skills/detailed-design/references/ui-actions-guide.md`: load **only** for UI Changes.
- **Infer-first design**: upstream specs and UI are frozen — adopt clear conventions with `ASSUMED: <basis>` and spend reasoning budget on data model, contracts, state machines, authz, concurrency, and failure paths rather than boilerplate tables.
- Review the `07-*` checklist summary from `agent-context.py --stage 07 --change <change-id>` (pass `--checklist` or open `process/QUESTION-COVERAGE-CHECKLIST.md` only when full elicitation is needed).

## Execution Flow
1. **Entry**: Run `workflow.py check-entry --step 07-detailed-design --change-id <change-id>` and `agent-context.py --stage 07 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`.
2. **Unified `design.md`** (reference-style; reuse Stage 03 mechanisms without local redesign; backport missing global mechanisms via `BASELINE_CHANGE_REQUIRED`):
   - In `lite` profile (default), write only the **substantive sections** (`## Design Decisions` with `### Implementation Slice`, `### Scope and Non-Goals`, `### Key Decisions and Trade-offs`, `### Existing Code Change Impact`; `## Interface Design` with `### Interface Inventory`; `## Frontend Detailed Design` with `### Design Tokens and Implementation Mapping`, `### Event Handling`, `### Responsive and Viewport Rules` using actual platform viewports e.g. `1440×900` or `375×812`; `## Backend Detailed Design` with `### Data Model and Migration`, `### Domain Types and Methods`; `## Test Design` with `### Test Strategy`). Pointer-only subsections and `### Open-Source Reference Projects` are optional in `lite` (required in `standard`).
   - **`## Interface Design`**: Inherit DO CRUD/source/destination/events from `design/user-stories.md`, author `api/openapi.yaml` (`x-api-scope: none` if no HTTP API; concrete field-level `properties` on every 2xx JSON response via `check-openapi-schema.py`), and declare **CRUD Completeness** + **Read-After-Write Association Closure**.
   - **`## Frontend Detailed Design`** (or `N/A + reason`): Load `references/ui-actions-guide.md`, author `design/ui-actions.csv` covering page lifecycle hooks, business API actions (`request_fields`/`response_fields` aligned to OpenAPI), navigation, dropdown `options_source`, and modal open/save/cancel refresh & binding echo. Complete `design/figma-layout.csv` only when present (`standard` profile).
   - **`## Backend Detailed Design`** (or `N/A + reason`): Plan idempotent DB migrations/seed data, typed Request/Response DTO/VO contracts (never raw `Map` or direct `*DO/*PO/*Entity` controller exposure), **Field Inventory** (binding every OpenAPI response field to real DB column/entity/computed source), and **ID Vocabulary**. Author `api-io-mapping.csv` / `io-catalog.csv` / `interface-catalog.csv` only in `standard` profile (or complex cross-system integrations).
   - **`## Test Design`**: Author `design/test-cases.csv` covering every AC/PAGE/operationId across affected stacks (compact columns accepted in `lite`), including Edit → Reload Round-Trip field-persistence rows for CRUD resources. Reference `docs/architecture/quality-gates.json` and conditional `design/static-waivers.json`.
3. **Baseline Evidence & Optional Traceability**:
   - Update `design/baseline-impact.md` (`NO_IMPACT`/`REBASE_REQUIRED`; compact `CHANGE_ONLY` card accepted in `lite`), write design evidence in `design/baseline-binding.json`, and refine `tasks.md`.
   - In `standard` profile (or when audit traceability is desired): auto-generate `traceability.csv` via `python scripts/gen-traceability.py --change <change-id>` instead of hand-writing it.
4. **Stage-End Gates**:
   - `bash scripts/check-design-assets.sh <change-id> --strict` (automatically honors `lite` vs `standard`)
   - `python scripts/check-baseline-impact.py <change-id> --strict` & `python scripts/baseline-governance.py check-change --change-id <change-id> --phase design`
   - `python scripts/check-change-footprint.py <change-id> --declaration-only`
   - In `standard` profile: `python scripts/check-method-evidence.py --step 07-detailed-design --evidence workflow/evidence/<change-id>/07-detailed-design.json`

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 07 --change <change-id>` (plus `--extract-ids` for matched baseline rows).
- **Outputs**: `design.md`, `design/ui-actions.csv`, `design/test-cases.csv`, `design/baseline-impact.md`, `design/baseline-binding.json`, conditional `api/openapi.yaml`, `design/static-waivers.json`, and (`standard` profile) `design/figma-layout.csv`, `design/api-io-mapping.csv`, `design/io-catalog.csv`, `design/interface-catalog.csv`, `traceability.csv`.
- **Downstream Handoff**: Approved detailed design, contracts, implementation slice, and test matrix for Stage 08 (07→08 acquires the implementation lease).
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 07-detailed-design --change-id <change-id>`), run `workflow.py request-review`, render handoff via `render-handoff.py --step 07-detailed-design --change-id <change-id>`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval. Follow `AGENTS.md`.
