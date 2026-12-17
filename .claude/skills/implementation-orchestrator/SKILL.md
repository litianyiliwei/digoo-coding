---
name: implementation-orchestrator
description: Execute TDD implementation inside the declared Change slice, run verification/UI/static gates, and produce code review and footprint evidence.
---

# Stage 08: Implementation, TDD, Verification, and Code Review

## Role
Implement the approved Change cleanly inside its declared `### Implementation Slice`, verify all behavioral/static gates, and hand off clean code, tests, and footprint evidence to Stage 09.

## Principles & On-Demand References
- **Evidence-first verification**: never claim PASS without fresh exit codes from `verify-before-completion.py`; automated tests must tag every applicable `TEST-xxx` in `design/test-cases.csv`.
- **On-demand stack guides** (load **only** the file(s) listed by `stage08-init.py` for active stacks):
  - `references/stack-java.md` (Java backend DTO/wiring/seed rules)
  - `references/stack-vue.md` (Web/Vue form parity & UI wiring rules)
  - `references/stack-uniapp.md` (uni-app scaffold, target build & proxy smoke rules)
- **Open-source idioms**: reuse Stage 07 references; load `opensource-reference-research` only if hitting a new library/idiom question (cite URLs or `NONE + reason` in `code-review.md` only in `standard` profile).
- **Phase 3 Independent Reviewer only**: load `references/code-review-checklist.md` in a clean Reviewer session (Builder does not preload it in Phase 2).

## Execution Flow

### Phase 1: Entry & Setup (Minimal Context)
- Run `python scripts/stage08-init.py <change-id>` (executes `check-entry`, `baseline-governance`, `implementation-snapshot`, `code-context`, and prints a compact `<1.5 KB` Work Card + active stack references).
- Materialize starter static-analysis configs only with explicit authorization if `quality-gates.json` exists and configs are absent.

### Phase 2: Implement & Test (Stack/Page Scoped)
- Implement small single-stack Changes in one pass; split multi-stack/multi-page Changes into scoped batches (`code-context.py <change-id> --stack <root>`) and converge in Phase 3.
- Stay inside `Owned paths` ∪ `Integration paths`. If implementation legitimately needs a small non-frozen, non-shared utility/type tweak outside `Owned paths`, declare it in `design/footprint-delta.json` (`path`, `reason`, `reviewer`, `approved_at`) for Phase 3 Reviewer approval rather than duplicating code (`frozen_paths` still strictly require an approved BCR).
- **Backend & Data**: implement `api/openapi.yaml` using strongly-typed Request/Response DTOs bound to real persisted/computed domain data (verified by `check-backend-wiring.py`), include idempotent DB seed data in init/migration scripts, and cover Edit → Reload Round-Trip persistence in tests.
- **Frontend / UI**: build real components matching `design/ui-html/` (or `design/figma-code/` when present) and `tokens.css`; wire reactive state, form fields, API calls consuming return values, and observable `feedback` for every row in `design/ui-actions.csv` (verified by `check-ui-wiring.py`).
- **Stateful/Auth TDD & Anti-Mock**: write failing negative tests first for auth/session/permission gates; run `level=e2e`/`journey`/`session` tests against real backend or network-boundary interception (`playwright-json`/`junit`), never mocked `vitest-json` request stubs.
- Update `- [x]` checkboxes in `tasks.md` and update `<module_path>/MODULE.md` only when creating a module or changing external contracts.

### Phase 3: Verify & Independent Review
- Run `python scripts/verify-before-completion.py <change-id> --static-identity <builder-id>` (runs affected-stack tests + `check-test-execution.py` + `check-ui-wiring.py` + `check-backend-wiring.py` + `smoke` + static gates). Fix any gate failure using the script's exact remediation output.
- For UI Changes: run `python scripts/check-design-tokens.py --change <change-id> --tokens <token.css>` (plus `check-figma-layout.py` in `standard` profile or when enabled).
- Dispatch an **independent Reviewer** (separate context, `Reviewer/tool != Builder identity`) loading `references/code-review-checklist.md` to author `design/evidence/code-review.md` (and approve any `design/footprint-delta.json`), then run `python scripts/check-code-review.py --change <change-id> --strict`.
- Update implementation evidence in `design/baseline-binding.json` and run `python scripts/baseline-governance.py check-change --change-id <change-id> --phase implementation`.

### Phase 4: Freeze Footprint & Submit
- Run `python scripts/check-change-footprint.py <change-id>` after the final edit (writes `implementation-diff.json`).
- In `standard` profile, run `python scripts/check-method-evidence.py --step 08-implementation-orchestrator --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json`.

## Input/Output/Handoff Contract
- **Inputs**: `stage08-init.py` Work Card + `agent-context.py --stage 08 --change <change-id>` + per-stack `code-context.py --stack <root>` slices.
- **Outputs**: Source code/migrations (+ idempotent seed data), automated tests (`TEST-xxx`), updated `tasks.md`, independent `design/evidence/code-review.md`, and machine verification/footprint JSONs (`implementation-base.json`, `implementation-diff.json`, `test-execution-check.json`, conditional `ui-wiring-check.json`, `backend-wiring-check.json`, `smoke-check.json`, `static-analysis.json`; `figma-layout-check.json` optional in `lite`).
- **Downstream Handoff**: Verified code revision, diff fingerprint, and Builder evidence for Stage 09.
- **Review & Boundaries**:
  - Generate evidence (`python scripts/gen-stage-evidence.py --step 08-implementation-orchestrator --change-id <change-id>`) and run `python scripts/workflow.py request-review --step 08-implementation-orchestrator --change-id <change-id> --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json --summary "<summary>"`.
  - Render the handoff report via `python scripts/render-handoff.py --step 08-implementation-orchestrator --change-id <change-id>`, fill `## Reviewer Focus`, and end the turn. Advance per `approval_policy`; never run Stage 09 in the Builder session. Follow `AGENTS.md`.
