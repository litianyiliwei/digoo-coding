---
name: detailed-design
description: Author unified detailed design, implementation slice, OpenAPI/UI action contracts, and test cases.
---

# Stage 07: Detailed Design, Interface, and Test Design

> **CLI prerequisite**: Requires the `digoo` CLI (`digoo version`). If `digoo` is not installed (`command not found`), stop and instruct the user to run `uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"`. Never bypass workflow gates by writing ad-hoc scripts.

## Role
Produce the unified `design.md`, machine-verifiable interface/UI/test contracts (`api/openapi.yaml`, `design/ui-actions.csv`, `design/test-cases.csv`), design-phase baseline evidence, and `### Implementation Slice` governing Stage 08.

## Red Lines & Conditional References
- **Reuse Stage 03 mechanisms**: never redesign global auth/envelope/state/error mechanisms locally; backport missing cross-cutting rules via `BASELINE_CHANGE_REQUIRED`.
- **Infer-first**: upstream specs and UI are frozen—adopt clear conventions with `ASSUMED: <basis>` and focus on data model, contracts, authz, concurrency, and failure paths.
- **Conditional references**:
  - `existing-code-impact-analysis` skill: load **only** when modifying existing code or touching shared/multi-writer `DO-xxx`, cross-module `DF-xxx`, shared tables/JSON payloads, MQ bodies, or shared config keys.
  - `references/ui-actions-guide.md`: load for **every** frontend UI Change (`design-first`, `design-prototype-reuse`, `requirements-direct`, and `mixed`).
  - `opensource-reference-research` skill: consult when helpful (opt-in: if `### Open-Source Reference Projects` is written in `design.md`, it requires a real URL or `NONE + reason`).
  - Optional checklist: pass `--checklist` to `digoo agent-context --stage 07 --change <change-id>` (or open `digoo doc show QUESTION-COVERAGE-CHECKLIST`) only when full elicitation is needed.

## Execution Flow
1. **Entry**: Run `digoo workflow check-entry --step 07-detailed-design --change-id <change-id>` and `digoo agent-context --stage 07 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`.
2. **Author Design & Machine Contracts** (from `digoo template show change-assets/design/design-lite.md`, or `design.md` if expanding optional subsections):
   - `design.md` (`## Design Decisions` with `### Implementation Slice`, `## Interface Design`, `## Frontend Detailed Design`, `## Backend Detailed Design` with inline SQL DDL + idempotent seed + typed DTOs; under convention-over-configuration, OpenAPI fields matching inline SQL `snake_case` columns pass automatically so **Field Inventory** is required only for aliases, `DERIVED(...)`/`REQUEST_ONLY` fields, or when no inline SQL DDL covers the field, `## Test Design`).
   - **Per-UI-Mode Frontend Rules**:
     - `no-ui`: write `N/A + reason` under `## Frontend Detailed Design`; omit `ui-actions.csv`.
     - **All frontend UI modes (`design-first`, `design-prototype-reuse`, `requirements-direct`, `mixed`)**: declare every `PAGE-00N` route & viewport in `## Frontend Detailed Design` (`### Responsive and Viewport Rules`), author `### Event Handling`, and **map every interactive control + `element_type=lifecycle` row in `design/ui-actions.csv`** (HARD). Token tables and `design/figma-layout.csv` are **opt-in** (if `figma-layout.csv` is authored for Stage 09 advisory visual checks, fill `route`/`dom_selector`).
   - `api/openapi.yaml` (concrete 2xx response `properties`, or `x-api-scope: none`), `design/test-cases.csv` (covering every AC, every declared `PAGE-00N` across visual and direct pages, every `operationId`, plus Edit→Reload Round-Trip rows).
   - `design/baseline-impact.md` (`NO_IMPACT`/`REBASE_REQUIRED`), `design/baseline-binding.json` (design evidence when active constraints exist; `AUTO_NO_CONSTRAINTS` needs no manual edit), and refined `tasks.md` (batched for milestone-sized Changes).
   - Opt-in audit files (`api-io-mapping.csv`, `io-catalog.csv`, `interface-catalog.csv`, `traceability.csv` via `digoo gen traceability`) are validated strictly whenever present and skipped cleanly when absent.
3. **Stage-End Finalize**: Run `digoo workflow finish-stage --step 07-detailed-design --change-id <change-id> --summary "<summary>"` (runs `digoo check stage --step 07` → `digoo gen stage-evidence` → `request-review` → `digoo gen handoff`) and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `digoo agent-context --stage 07 --change <change-id>` (plus `--extract-ids` for matched baseline rows).
- **Outputs**: `design.md`, `design/test-cases.csv`, `design/baseline-impact.md`, `design/baseline-binding.json`, conditional `api/openapi.yaml`, `design/ui-actions.csv` (all frontend UI modes), `design/static-waivers.json`, and opt-in `design/figma-layout.csv`, `design/api-io-mapping.csv`, `design/io-catalog.csv`, `design/interface-catalog.csv`, `traceability.csv`.
- **Downstream Handoff**: Approved detailed design, contracts, implementation slice, and test matrix for Stage 08 (07→08 acquires the implementation lease).
- **Review & Boundaries**:
  - Finalize via `digoo workflow finish-stage --step 07-detailed-design --change-id <change-id> --summary "<summary>"`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval (`digoo workflow approve --step 07-detailed-design --change-id <change-id> --approver "<user>" --transition`). Follow `AGENTS.md`.
