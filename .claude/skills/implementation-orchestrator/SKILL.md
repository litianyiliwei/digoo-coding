---
name: implementation-orchestrator
description: Execute TDD implementation inside the declared Change slice, run verification/UI/static gates, and produce code review and footprint evidence.
---

# Stage 08: Implementation, TDD, Verification, and Code Review

## Role
Implement the approved Change strictly inside its declared `### Implementation Slice`, verify behavior/UI/static gates, and hand off clean code, tests, and footprint evidence to the independent Verifier (Stage 09).

## Recommended Methods
- `test-driven-development` (red → green → refactor) is advisory; the hard gate is passing automated tests tagged with every applicable `TEST-xxx` in `design/test-cases.csv`.
- `verification-before-completion`: never claim PASS without fresh command exit codes.
- `opensource-reference-research` (`.claude/skills/opensource-reference-research/SKILL.md`): consult real GitHub/Gitee idioms when helpful (never copy copyleft code or add unapproved deps); in `standard` profile, record URLs or `NONE + reason` in `code-review.md` (`## Open-Source Implementation References`).

## Execution Flow

### Phase 1: Entry & Setup (Minimal Context)
- **Recommended shortcut**: Run `python scripts/stage08-init.py <change-id>` to run steps 1–5 in one fail-closed call and print a compact Stage 08 Work Card (or run steps 1–5 individually):
1. `python scripts/workflow.py check-entry --step 08-implementation-orchestrator --change-id <change-id>`
2. `python scripts/baseline-governance.py check-change --change-id <change-id> --phase design`
3. `python scripts/agent-context.py --stage 08 --change <change-id>`
4. `python scripts/implementation-snapshot.py <change-id>` (writes `design/evidence/implementation-base.json`)
5. `python scripts/code-context.py <change-id>` (when `strategy != none`, use `design/context-manifest.json` `read_set` as a path index, or `code-context.py <change-id> --stack <root>` per stack; load full files on demand per active work slice).
6. If `docs/architecture/quality-gates.json` exists and starter rule-pack configs are not yet materialized, copy them with explicit authorization.

### Phase 2: Implement & Test (Stack/Page Scoped)
- **Context Splitting (Recommended for Multi-Stack / Multi-Page Changes)**: Split Phase 2 into scoped batches or subagents—backend/contracts first (loading only `design.md` backend/API sections + `openapi.yaml` + backend `TEST-xxx`), then each client platform/page batch (loading only API signatures + that page's `figma-code/PAGE-00N.<ext>` + `ui-actions.csv` rows + frontend `TEST-xxx`). Keep the main session focused on `tasks.md` coordination and Phase 3–4 convergence.
7. Execute `tasks.md` strictly inside `Owned paths` ∪ `Integration paths` (`frozen_paths` require an approved BCR; never add unapproved dependencies).
8. **Backend & Data**:
   - Implement every declared contract in `api/openapi.yaml` (and `api-io-mapping.csv` / `io-catalog.csv` / `interface-catalog.csv` when present) with automated tests covering `design/test-cases.csv` (`TEST-xxx`).
   - **DB Migrations & Seed Data**: Any DB initialization/migration script must include idempotent required bootstrap/seed data (built-in roles, default admin with hashed/configurable credentials, core permissions/menus, baseline dictionaries)—never ship DDL-only schemas or plaintext production secrets.
9. **Frontend / UI** (when UI is involved):
   - Port `design/figma-code/PAGE-00N.<ext>` for **visual structure, tokens, and layout only** (never rewrite styles/layout/copy).
   - Wire **real reactive state, form bindings (`v-model`/controlled inputs), real API calls consuming return values, and observable UI `feedback`** (loading/success/empty/error/retry/rollback) for every row in `design/ui-actions.csv` and every rendered template control: page lifecycle hooks (`lifecycle`), dropdowns/selects (`options_source`), menus/tabs (`route` + `route_params`), tables/pagination/sort/batch, forms/switches, modals/drawers (open detail fetch, internal controls, save+close+refresh, cancel/close reset/guard), upload/export, and retry.
   - **Hard anti-patterns (enforced by `check-ui-wiring.py`)**: no hardcoded static business arrays/tables, no discarded query API return values, no script-only unbound handlers, no empty `<select>` or `() => {}` / toast-only stubs, no dead `javascript:` links. Use `design/layout-mock-routes.json` (`--mock-routes`) for deterministic layout fixtures instead of hardcoding data.
   - Before review, smoke-check key navigation, modals, table interactions, and live API rendering/mutation refresh in a headless browser (Playwright) when available.
10. Update `- [x]` checkboxes in `tasks.md`. Create/update `<module_path>/MODULE.md` when creating a new module or changing external contracts.

### Phase 3: Verify & Independent Review
11. Run `python scripts/verify-before-completion.py <change-id> [--test-dir <dir>] --static-identity <builder-id>` (auto-detects affected stacks; runs tests + `check-test-execution.py` + `check-ui-wiring.py` + `smoke` + static gates).
12. For UI Changes: run `python scripts/check-design-tokens.py --change <change-id> --tokens <token.css>` (and in `standard` profile or when layout checks are enabled, `python scripts/check-figma-layout.py --change <change-id> --base-url <url> [--mock-routes openspec/changes/<change-id>/design/layout-mock-routes.json]`).
13. Dispatch an **independent Reviewer** (subagent or human; `Reviewer/tool != Builder identity`, never Builder self-review, without inheriting Builder chat history) to author `openspec/changes/<change-id>/design/evidence/code-review.md` referencing `ui-wiring-check.json`, `test-execution-check.json`, and `smoke-check.json` (in `standard` profile, also include `## Static analysis`, `## UI fidelity`, and `## Open-Source Implementation References`). Run `python scripts/check-code-review.py --change <change-id> --strict`.
14. Update implementation evidence in `design/baseline-binding.json` and run `python scripts/baseline-governance.py check-change --change-id <change-id> --phase implementation`.

### Phase 4: Freeze Footprint & Submit
15. Run `python scripts/check-change-footprint.py <change-id>` **after the final file edit** (writes `design/evidence/implementation-diff.json`).
16. In `standard` profile, run `python scripts/check-method-evidence.py --step 08-implementation-orchestrator --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json`.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 08 --change <change-id>` + `design/context-manifest.json` `read_set` (load per-stack/per-page on demand).
- **Outputs**: Source code/migrations (+ idempotent seed data), automated tests (`TEST-xxx`), updated `tasks.md`, conditional `<module_path>/MODULE.md`, independent `design/evidence/code-review.md`, and script-generated verification/footprint JSON evidence (`implementation-base.json`, `implementation-diff.json`, `test-execution-check.json`, conditional `ui-wiring-check.json`, `smoke-check.json`, `static-analysis.json`, `figma-layout-check.json`).
- **Downstream Handoff**: Verified code revision, diff fingerprint, and Builder evidence for independent verification (Stage 09).
- **Review & Boundaries**:
  - Generate `workflow/evidence/<change-id>/08-implementation-orchestrator.json` and run `python scripts/workflow.py request-review --step 08-implementation-orchestrator --change-id <change-id> --evidence workflow/evidence/<change-id>/08-implementation-orchestrator.json --summary "<summary>"`.
  - Present `templates/workflow/step-handoff-report.md` and end the turn. Advance (`approve` → `transition`) per `approval_policy` (`standard` waits for user approval; `risk-based` may transition after gates pass). Never run Stage 09 in the Builder session. Follow `AGENTS.md`.
