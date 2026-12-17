---
name: implementation-orchestrator
description: Execute TDD implementation inside the declared Change slice, run verification/UI/static gates, and produce code review and footprint evidence.
---

# Stage 08: Implementation, TDD, and Builder Verification

## Role
Implement the approved Change cleanly inside its declared `### Implementation Slice`, verify all automated behavioral, HTML-SSOT UI fidelity, and static gates as Builder, and hand off clean code, tests, and footprint evidence to Stage 09 (where unified independent code review and verification run in all modes).

## Principles & On-Demand References
- **Evidence-first verification**: never claim PASS without fresh exit codes from `verify-before-completion.py`; automated tests must tag every applicable `TEST-xxx` in `design/test-cases.csv`.
- **On-demand stack guides** (load **only** the file(s) listed by `stage08-init.py` for active stacks):
  - `references/stack-java.md` (Java backend DTO/wiring/seed rules)
  - `references/stack-vue.md` (Web/Vue form parity & UI wiring rules)
  - `references/stack-uniapp.md` (uni-app scaffold, target build & proxy smoke rules)
- **Open-source idioms**: reuse Stage 07 references; load `opensource-reference-research` only if hitting a new library/idiom question.
- **No Builder code review**: independent code review and independent black-box verification are merged into Stage 09 (`independent-verifier`) across all modes (`lite` and `standard`).

## Execution Flow

### Phase 1: Entry & Setup (Single Entry)
- Run `python scripts/stage08-init.py <change-id>` (executes `check-entry`, `baseline-governance`, `implementation-snapshot`, `code-context`, and prints a compact `<1.5 KB` Work Card + active stack references; no separate `agent-context.py --stage 08` call needed).
- Materialize starter static-analysis configs only with explicit authorization if `quality-gates.json` exists and configs are absent.

### Phase 2: Implement & Test (Stack/Page Scoped)
- Implement small single-stack Changes in one pass; split multi-stack/multi-page Changes into scoped batches (`code-context.py <change-id> --stack <root>`) and converge in Phase 3.
- Stay inside `Owned paths` ∪ `Integration paths`. If implementation legitimately needs a small non-frozen, non-shared utility/type tweak outside `Owned paths`, declare it in `design/footprint-delta.json` (`path`, `reason`, `"status": "pending_review"`) for Stage 09 Reviewer/Verifier approval rather than duplicating code (`frozen_paths` still strictly require an approved BCR).
- **Backend & Data**: implement `api/openapi.yaml` using strongly-typed Request/Response DTOs bound to real persisted/computed domain data (verified by `check-backend-wiring.py`), include idempotent DB seed data in init/migration scripts, and cover Edit → Reload Round-Trip persistence in tests.
- **Frontend / UI (HTML SSOT fidelity)**: build real components faithfully matching `design/ui-html/` and `design/ui-html/tokens.css` (preserve `data-node-id` attributes so `[data-node-id="..."]` resolves automatically; never compare Figma vs HTML); wire reactive state, form fields, page initialization lifecycles, API calls consuming return values, and observable `feedback` for every row in `design/ui-actions.csv` (verified by `check-ui-wiring.py`).
- **Stateful/Auth TDD & Anti-Mock**: write failing negative tests first for auth/session/permission gates; run `level=e2e`/`journey`/`session` tests against real backend or network-boundary interception (`playwright-json`/`junit`), never mocked `vitest-json` request stubs.
- Update `- [x]` checkboxes in `tasks.md` and update `<module_path>/MODULE.md` only when creating a module or changing external contracts.

### Phase 3: Builder Verification & Freeze Footprint
- Run `python scripts/verify-before-completion.py <change-id> --static-identity <builder-id>` (runs affected-stack tests + `check-test-execution.py` + `check-ui-wiring.py` + `check-backend-wiring.py` + `check-field-consistency.py` [DB ↔ Backend ↔ OpenAPI ↔ Frontend] + `smoke` + static gates). Fix any gate failure using the script's exact remediation output.
- For UI Changes (mandatory in both `lite` and `standard` against `design/ui-html/` HTML SSOT): run `python scripts/check-design-tokens.py --change <change-id> --tokens <token.css>` and `python scripts/check-figma-layout.py --change <change-id> --base-url <url> [--mock-routes openspec/changes/<change-id>/design/layout-mock-routes.json]` → `design/evidence/figma-layout-check.json` (`PASS`).
- Update implementation evidence in `design/baseline-binding.json`, run `python scripts/check-change-footprint.py <change-id>` after the final edit (writes `implementation-diff.json`), and run `python scripts/check-stage.py --step 08 --change-id <change-id>` until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `stage08-init.py` Work Card + per-stack `code-context.py --stack <root>` slices.
- **Outputs**: Source code/migrations (+ idempotent seed data), automated tests (`TEST-xxx`), updated `tasks.md`, and machine verification/footprint JSONs (`implementation-base.json`, `implementation-diff.json`, `test-execution-check.json`, conditional `ui-wiring-check.json`, `figma-layout-check.json` for UI Changes, `backend-wiring-check.json`, `field-consistency-check.json`, `smoke-check.json`, `static-analysis.json`).
- **Downstream Handoff**: Verified code revision, diff fingerprint, and Builder evidence for unified Stage 09 Independent Code Review & Verification.
- **Review & Boundaries**:
  - Generate evidence (`python scripts/gen-stage-evidence.py --step 08-implementation-orchestrator --change-id <change-id>`), run `workflow.py request-review`, render handoff (`render-handoff.py`), fill `## Reviewer Focus`, and end the turn. Advance per `approval_policy`; never run Stage 09 in the Builder session. Follow `AGENTS.md`.
