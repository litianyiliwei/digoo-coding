---
name: detailed-design
description: Author unified detailed design, implementation slice, OpenAPI/UI action contracts, and test cases.
---

# Stage 07: Detailed Design, Interface, and Test Design

## Role
Produce the unified `design.md`, machine-verifiable interface/UI/test contracts (`api/openapi.yaml`, `design/ui-actions.csv`, `design/test-cases.csv`), design-phase baseline evidence, and `### Implementation Slice` governing Stage 08.

## Red Lines & Conditional References
- **Reuse Stage 03 mechanisms**: never redesign global auth/envelope/state/error mechanisms locally; backport missing cross-cutting rules via `BASELINE_CHANGE_REQUIRED`.
- **Infer-first**: upstream specs and UI are frozen—adopt clear conventions with `ASSUMED: <basis>` and focus on data model, contracts, authz, concurrency, and failure paths.
- **Conditional references**:
  - `existing-code-impact-analysis` (`.claude/skills/existing-code-impact-analysis/SKILL.md`): load **only** when modifying existing code.
  - `.claude/skills/detailed-design/references/ui-actions-guide.md`: load **only** for UI Changes.
  - `opensource-reference-research` (`.claude/skills/opensource-reference-research/SKILL.md`): consult when helpful (mandatory URL/`NONE + reason` only in `standard` profile).
  - Optional checklist: pass `--checklist` to `agent-context.py --stage 07 --change <change-id>` (or open `process/QUESTION-COVERAGE-CHECKLIST.md`) only when full elicitation is needed.

## Execution Flow
1. **Entry**: Run `workflow.py check-entry --step 07-detailed-design --change-id <change-id>` and `agent-context.py --stage 07 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`.
2. **Author Design & Machine Contracts** (from `templates/change-assets/design/design-lite.md` in `lite` or `design.md` in `standard`):
   - `design.md` (`## Design Decisions` with `### Implementation Slice`, `## Interface Design`, `## Frontend Detailed Design`, `## Backend Detailed Design` with typed DTOs / **Field Inventory** binding every OpenAPI field to a real `table.column` or `DERIVED(...)` source / idempotent migrations+seed, `## Test Design`).
   - `api/openapi.yaml` (concrete 2xx response `properties`, or `x-api-scope: none`), compact 12-column `design/ui-actions.csv` (covering **every** interactive control and mandatory page data initialization `element_type=lifecycle` without pre-naming `handler`), `design/figma-layout.csv` (fill real `route`; leave `dom_selector=AUTO` for HTML `data-node-id` elements so `check-figma-layout.py` resolves `[data-node-id="..."]` deterministically against `design/ui-html/` HTML SSOT), and `design/test-cases.csv` (covering every AC/PAGE/operationId + Edit→Reload Round-Trip rows).
   - `design/baseline-impact.md` (`NO_IMPACT`/`REBASE_REQUIRED`), `design/baseline-binding.json` (design evidence), and refined `tasks.md`.
   - In `standard` profile: also complete `api-io-mapping.csv`, `io-catalog.csv`, `interface-catalog.csv`, and generate `traceability.csv` via `python scripts/gen-traceability.py --change <change-id>`.
3. **Stage-End Gate**: Run `python scripts/check-stage.py --step 07 --change-id <change-id>` (auto-runs all applicable design/OpenAPI/UI-actions/test-case/baseline/footprint gates) and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 07 --change <change-id>` (plus `--extract-ids` for matched baseline rows).
- **Outputs**: `design.md`, `design/ui-actions.csv`, `design/figma-layout.csv` (UI Changes), `design/test-cases.csv`, `design/baseline-impact.md`, `design/baseline-binding.json`, conditional `api/openapi.yaml`, `design/static-waivers.json`, and (`standard` profile) `design/api-io-mapping.csv`, `design/io-catalog.csv`, `design/interface-catalog.csv`, `traceability.csv`.
- **Downstream Handoff**: Approved detailed design, contracts, implementation slice, and test matrix for Stage 08 (07→08 acquires the implementation lease).
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 07-detailed-design --change-id <change-id>`), run `workflow.py request-review`, render handoff (`render-handoff.py`), fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval. Follow `AGENTS.md`.
