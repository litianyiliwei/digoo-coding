---
name: implementation-orchestrator
description: Execute TDD implementation inside the declared Change slice, run verification/UI/static gates, and produce code review and footprint evidence.
---

# Stage 08: Implementation, TDD, Verification, and Code Review

## Role
Implement the approved Change strictly inside its declared `### Implementation Slice`, verify behavior/UI/static gates, and hand off clean code, tests, and footprint evidence to the independent Verifier (Stage 09).

## Principles & Conditional References
- **Evidence-first verification (built-in)**: never claim PASS without fresh exit codes from `verify-before-completion.py`; automated tests must tag every applicable `TEST-xxx` in `design/test-cases.csv`.
- **Open-source idioms**: reuse `design.md` `### Open-Source Reference Projects` from Stage 07 (load `opensource-reference-research` only if Stage 08 hits a new library/idiom question; in `standard` profile cite URLs or `NONE + reason` in `code-review.md`).
- **Phase 3 Independent Reviewer only**: load `.claude/skills/implementation-orchestrator/references/code-review-checklist.md` (Builder does not need to preload Reviewer instructions during Phase 2).

## Execution Flow

### Phase 1: Entry & Setup (Minimal Context)
- **Recommended shortcut**: Run `python scripts/stage08-init.py <change-id>` (executes steps 1–5 fail-closed and prints a compact Work Card), or run individually:
  1. `python scripts/workflow.py check-entry --step 08-implementation-orchestrator --change-id <change-id>`
  2. `python scripts/baseline-governance.py check-change --change-id <change-id> --phase design`
  3. `python scripts/agent-context.py --stage 08 --change <change-id>`
  4. `python scripts/implementation-snapshot.py <change-id>` (writes `design/evidence/implementation-base.json`)
  5. `python scripts/code-context.py <change-id>` (`strategy != none`: use `design/context-manifest.json` `read_set` as a path index; load files on demand per active slice)
- If `docs/architecture/quality-gates.json` exists and starter rule-pack configs are not yet materialized, copy them with explicit authorization.

### Phase 2: Implement & Test (Stack/Page Scoped)
- **Context Splitting**: Implement small single-stack/single-page Changes directly in one pass. For multi-stack or multi-page Changes, split Phase 2 into scoped batches/subagents (backend contracts first, then each client platform/page batch) and converge in Phase 3–4.
- Execute `tasks.md` strictly inside `Owned paths` ∪ `Integration paths` (`frozen_paths` require an approved BCR; never add unapproved dependencies).
- **Backend & Data**:
  - Implement every contract in `api/openapi.yaml` (and `api-io-mapping.csv` / `io-catalog.csv` / `interface-catalog.csv` when present) with automated tests covering `TEST-xxx`.
  - Include idempotent required bootstrap/seed data in DB init/migration scripts (built-in roles, default admin with hashed/configurable credentials, core permissions/menus, baseline dictionaries)—never DDL-only schemas or plaintext production secrets.
- **Frontend / UI** (when UI is involved):
  - Port `design/figma-code/PAGE-00N.<ext>` for visual structure, tokens, and layout only (never rewrite styles/layout/copy).
  - Wire real reactive state, form bindings, real API calls consuming return values, and observable UI `feedback` for every row in `design/ui-actions.csv`—including picker/editor existing-binding echo on modal open (never reset bindings to `[]`) and post-save refresh reading from the same mutated backing table.
  - **Hard anti-patterns (`check-ui-wiring.py` + Code Review)**: no hardcoded static business arrays/tables, no discarded query return values, no unbound handlers, no empty `<select>` or `() => {}`/toast-only stubs, no dead `javascript:` links, no mutating API call inside `local-ui`/`local-only` rows, **no empty `catch {}` / silent error swallowing**, and **no fallback defaults (`|| ''`, `?? []`, `|| 0`) masking missing/mismatched backend fields**. Use `design/layout-mock-routes.json` for deterministic layout fixtures.
- **Stateful/Auth Journey TDD & Anti-Mock Rules (`check-test-execution.py`)**:
  - **Red-first for auth/session/permission gates**: write the failing negative test first (e.g., unactivated/account-scoped token rejected with `IDENTITY_REQUIRED` / `401` / `403`), then implement token replacement/transitions.
  - **No request-layer mocking in `level=e2e`/`journey`/`session` tests**: run against real backend or network-boundary HTTP interception (MSW/Playwright route) reporting via `playwright-json` or `junit`; mocking `request`/`axios`/`api` modules or satisfying `e2e`/`journey` rows via `vitest-json` unit tests is forbidden.
  - Smoke-check key navigation, modals, table interactions, and live API refresh in headless Playwright when available.
- Update `- [x]` checkboxes in `tasks.md` and create/update `<module_path>/MODULE.md` when creating a module or changing external contracts.

### Phase 3: Verify & Independent Review
- Run `python scripts/verify-before-completion.py <change-id> [--test-dir <dir>] --static-identity <builder-id>` (auto-detects stacks; runs tests + `check-test-execution.py` + `check-ui-wiring.py` + `smoke` + static gates).
- For UI Changes: run `python scripts/check-design-tokens.py --change <change-id> --tokens <token.css>` (and `check-figma-layout.py --change <change-id> --base-url <url> [--mock-routes ...]` in `standard` profile or when enabled).
- Dispatch an **independent Reviewer** (separate context, `Reviewer/tool != Builder identity`) instructing it to load `.claude/skills/implementation-orchestrator/references/code-review-checklist.md` and author `design/evidence/code-review.md`, then run `python scripts/check-code-review.py --change <change-id> --strict`.
- Update implementation evidence in `design/baseline-binding.json` and run `python scripts/baseline-governance.py check-change --change-id <change-id> --phase implementation`.

### Phase 4: Freeze Footprint & Submit
- Run `python scripts/check-change-footprint.py <change-id>` **after the final file edit** (writes `design/evidence/implementation-diff.json`).
- In `standard` profile, run `python scripts/check-method-evidence.py --step 08-implementation-orchestrator --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json`.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 08 --change <change-id>` + `design/context-manifest.json` `read_set` (load per-stack/per-page on demand).
- **Outputs**: Source code/migrations (+ idempotent seed data), automated tests (`TEST-xxx`), updated `tasks.md`, conditional `<module_path>/MODULE.md`, independent `design/evidence/code-review.md`, and script-generated verification/footprint JSON evidence (`implementation-base.json`, `implementation-diff.json`, `test-execution-check.json`, conditional `ui-wiring-check.json`, `smoke-check.json`, `static-analysis.json`, `figma-layout-check.json`).
- **Downstream Handoff**: Verified code revision, diff fingerprint, and Builder evidence for independent verification (Stage 09).
- **Review & Boundaries**:
  - Generate `workflow/evidence/<change-id>/08-implementation-orchestrator.json` and run `python scripts/workflow.py request-review --step 08-implementation-orchestrator --change-id <change-id> --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json --summary "<summary>"`.
  - Present `templates/workflow/step-handoff-report.md` and end the turn. Advance (`approve` → `transition`) per `approval_policy` (`standard` waits for user approval; `risk-based` may transition after gates pass). Never run Stage 09 in the Builder session. Follow `AGENTS.md`.
