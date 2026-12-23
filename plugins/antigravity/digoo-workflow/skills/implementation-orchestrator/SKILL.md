---
name: implementation-orchestrator
description: Execute TDD implementation inside the declared Change slice, run verification/UI/static gates, and produce code review and footprint evidence.
---

# Stage 08: Implementation, TDD, and Builder Verification

> **CLI prerequisite**: Requires the `digoo` CLI (`digoo version`). If `digoo` is not installed (`command not found`), stop and instruct the user to run `uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"`. Never bypass workflow gates by writing ad-hoc scripts.

## Role
Implement the approved Change cleanly inside its declared `### Implementation Slice`, verify all automated behavioral, applicable UI, and static gates as Builder, and hand off clean code, tests, and footprint evidence to Stage 09 (where unified independent code review and verification run).

## Principles & On-Demand References
- **Evidence-first verification**: never claim PASS without fresh exit codes from `digoo verify-before-completion`; automated tests must tag every applicable `TEST-xxx` in `design/test-cases.csv`.
- **On-demand stack guides** (load **only** the file(s) listed by `digoo stage08-init` for active stacks):
  - `references/stack-java.md` (Java backend DTO/wiring/seed rules)
  - `references/stack-vue.md` (Web/Vue form parity & UI wiring rules)
  - `references/stack-uniapp.md` (uni-app scaffold, target build & proxy smoke rules)
- **Open-source idioms**: reuse Stage 07 references; load `opensource-reference-research` only if hitting a new library/idiom question.
- **No Builder code review**: independent code review and independent black-box verification are unified in Stage 09 (`independent-verifier`).

## Execution Flow

### Phase 1: Entry & Setup (Single Entry)
- Run `digoo stage08-init <change-id>` (executes `check-entry`, `baseline-governance`, `implementation-snapshot`, `code-context`, and prints a compact `<1.5 KB` Work Card with `UI mode` + active stack references; no separate `digoo agent-context --stage 08` call needed).
- Materialize starter static-analysis configs only with explicit authorization if `quality-gates.json` exists and configs are absent.

### Phase 2: Implement & Test (Milestone Batching / Stack Scoped)
- Implement small single-stack Changes in one pass; for **milestone-sized** (multi-stack / multi-page / >10 tasks) Changes, execute `tasks.md` in focused vertical batches (e.g., Batch 1: schema + seed + backend APIs + unit/API tests → Batch 2: frontend views + wiring + component tests → Batch 3: cross-stack smoke/E2E) using `digoo code-context <change-id> --stack <root>` and converge in Phase 3.
- Stay inside `Owned paths` ∪ `Integration paths`. If implementation legitimately needs a small non-frozen, non-shared utility/type tweak outside `Owned paths`, declare it in `design/footprint-delta.json` (`path`, `reason`, `"status": "pending_review"`) for Stage 09 Reviewer/Verifier approval rather than duplicating code (`frozen_paths` still strictly require an approved BCR).
- **Backend & Data**: implement `api/openapi.yaml` using strongly-typed Request/Response DTOs bound to real persisted/computed domain data (verified by `digoo check backend-wiring`; legitimate domain default literals may carry an explicit inline `// @wiring-constant: <reason>` or `# @wiring-constant: <reason>` waiver), include idempotent DB seed data in init/migration scripts, and cover Edit → Reload Round-Trip persistence in tests.
- **Shared-Contract Deserialization & Real-Shape Fixtures**: separate **Tolerant Reader** boundaries (persisted JSON/BLOB, MQ/events, config files: ignore unknown fields, supply schema-declared defaults/nullables for optional evolved fields, avoid raw non-nullable primitives on optional keys, while branching/failing explicitly on missing discriminators or required skeleton fields) from **Fail-Fast** boundaries (live internal API DTOs ↔ frontend: never mask contract drift with `|| ''` / `?? []`). Construct shared-data test fixtures from (1) live in-repo producer serialization round-trips, (2) sanitized frozen golden snapshots for legacy/historical shapes (citing source/version), or (3) formal schemas + samples for external producers — never unsourced hand-written minimal JSON. For shared list/detail read paths, cover both current-module writes and other-producer/legacy shapes (plus unknown/missing-field cases). When making a `COMPATIBLE_EXTEND` update to a shared `DO`/`DF`, update the baseline doc in the same PR.
- **Frontend / UI**:
  - **All frontend UI modes (`design-first`, `design-prototype-reuse`, `requirements-direct`, `mixed`)**: wire reactive state, form fields, page initialization lifecycles, API calls consuming return values, and observable `feedback` for every row in `design/ui-actions.csv` (verified HARD by `digoo check ui-wiring`).
  - **`design-prototype-reuse` pages**: **directly reuse/migrate the declared design prototype code** from Stage 06 (`design/figma-audit.md`) instead of rewriting UI from scratch; replace static/mock data with real API calls, routing, state, and error handling while preserving layout/styles/interactions.
  - **`design-first` pages (and visual platforms in `mixed`)**: implement faithful to the approved UI/prototype artifacts from Stage 06 (`design/ui-html/`, Figma/Pencil/MasterGo/prototype).
  - **`requirements-direct` pages (and direct platforms in `mixed`)**: build clean, consistent pages directly with the project component library (`conventions.md`).
- **Stateful/Auth TDD & Anti-Mock**: write failing negative tests first for auth/session/permission gates; run `level=e2e`/`journey`/`session` tests against real backend or network-boundary interception (`playwright-json`/`junit`), never mocked `vitest-json` request stubs.
- Update `- [x]` checkboxes in `tasks.md` and update `<module_path>/MODULE.md` only when creating a module or changing external contracts.

### Phase 3: Builder Verification & Freeze Footprint
- Run `digoo verify-before-completion <change-id> --static-identity <builder-id>` (runs affected-stack tests + `digoo check test-execution` + **HARD `digoo check ui-wiring`** [for all frontend UI modes] + `digoo check backend-wiring` + `digoo check field-consistency` [DB ↔ Backend ↔ OpenAPI ↔ Frontend] + `smoke` + static gates). Fix any gate failure using the script's exact remediation output. (Visual pixel/token checks — `digoo check figma-layout` and `digoo check design-tokens` — are **not** Stage 08 hard gates; they run optionally as non-blocking advisory checks in Stage 09 for `design-first` / `mixed`, and are skipped for `design-prototype-reuse`.)
- Update implementation evidence in `design/baseline-binding.json` (when active constraints exist), run `digoo check change-footprint <change-id>` after the final edit (writes `implementation-diff.json`), and finalize via `digoo workflow finish-stage --step 08-implementation-orchestrator --change-id <change-id> --summary "<summary>"` until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `digoo stage08-init` Work Card + per-stack `digoo code-context --stack <root>` slices.
- **Outputs**: Source code/migrations (+ idempotent seed data), automated tests (`TEST-xxx`), updated `tasks.md`, and machine verification/footprint JSONs (`implementation-base.json`, `implementation-diff.json`, `test-execution-check.json`, conditional `ui-wiring-check.json` for frontend UI Changes, `backend-wiring-check.json`, `field-consistency-check.json`, `smoke-check.json`, `static-analysis.json`).
- **Downstream Handoff**: Verified code revision, diff fingerprint, and Builder evidence for unified Stage 09 Independent Code Review & Verification.
- **Review & Boundaries**:
  - Finalize via `digoo workflow finish-stage --step 08-implementation-orchestrator --change-id <change-id> --summary "<summary>"`, fill `## Reviewer Focus`, and end the turn. Advance via `digoo workflow approve --step 08-implementation-orchestrator --change-id <change-id> --approver "<user>" --transition` (or per `approval_policy`); never run Stage 09 in the Builder session. Follow `AGENTS.md`.
