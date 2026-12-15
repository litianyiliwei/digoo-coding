---
name: implementation-orchestrator
description: Execute TDD implementation inside the declared Change slice, run verification/UI/static gates, and produce code review and footprint evidence.
---

# Stage 08: Implementation, TDD, Verification, and Code Review

## Role
Implement the approved Change strictly inside its declared `### Implementation Slice`, verify behavior/UI/static gates, and hand off clean code, tests, and footprint evidence to the independent Verifier (Stage 09).

## Recommended Methods & Built-in Principles
- `opensource-reference-research` (`.claude/skills/opensource-reference-research/SKILL.md`): consult real GitHub/Gitee idioms when helpful (never copy copyleft code or add unapproved deps); in `standard` profile, record URLs or `NONE + reason` in `code-review.md` (`## Open-Source Implementation References`).
- **Evidence-first verification (built-in, no external Superpowers plugin required)**: never claim PASS without fresh command exit codes from `verify-before-completion.py`; the hard test gate is passing automated tests tagged with every applicable `TEST-xxx` in `design/test-cases.csv` (plus mandatory red-first negative tests for auth/session/permission gates below).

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
- **Context Splitting (Only for Multi-Stack / Multi-Page Changes)**: For small single-stack or single-page Changes (especially in `lite` profile), implement directly in one focused pass without over-splitting into multiple subagents. For genuinely multi-stack or multi-page Changes, split Phase 2 into scoped batches or subagents—backend/contracts first (loading only `design.md` backend/API sections + `openapi.yaml` + backend `TEST-xxx`), then each client platform/page batch (loading only API signatures + that page's `figma-code/PAGE-00N.<ext>` + `ui-actions.csv` rows + frontend `TEST-xxx`). Keep the main session focused on `tasks.md` coordination and Phase 3–4 convergence.
7. Execute `tasks.md` strictly inside `Owned paths` ∪ `Integration paths` (`frozen_paths` require an approved BCR; never add unapproved dependencies).
8. **Backend & Data**:
   - Implement every declared contract in `api/openapi.yaml` (and `api-io-mapping.csv` / `io-catalog.csv` / `interface-catalog.csv` when present) with automated tests covering `design/test-cases.csv` (`TEST-xxx`).
   - **DB Migrations & Seed Data**: Any DB initialization/migration script must include idempotent required bootstrap/seed data (built-in roles, default admin with hashed/configurable credentials, core permissions/menus, baseline dictionaries)—never ship DDL-only schemas or plaintext production secrets.
9. **Frontend / UI** (when UI is involved):
   - Port `design/figma-code/PAGE-00N.<ext>` for **visual structure, tokens, and layout only** (never rewrite styles/layout/copy).
   - Wire **real reactive state, form bindings (`v-model`/controlled inputs), real API calls consuming return values, and observable UI `feedback`** (loading/success/empty/error/retry/rollback) for every row in `design/ui-actions.csv` and every rendered template control: page lifecycle hooks (`lifecycle`), dropdowns/selects (`options_source`), menus/tabs (`route` + `route_params`), tables/pagination/sort/batch, forms/switches, modals/drawers (open detail fetch **with existing-binding echo/pre-selection for pickers/editors—never reset an existing entity's bindings to `[]`**, internal controls, save+close+refresh **reading from the same mutated backing table/field**, cancel/close reset/guard), upload/export, and retry.
   - **Hard anti-patterns (enforced by `check-ui-wiring.py` and independent Code Review)**: no hardcoded static business arrays/tables, no discarded query API return values, no script-only unbound handlers, no empty `<select>` or `() => {}` / toast-only stubs, no dead `javascript:` links, **no `local-ui`/`local-only` row whose handler performs a mutating API call** (declare it as `api` with `operation_id`/`response_fields`, or move the call to its own `api` row; query-only option hydration stays allowed), **no empty `catch {}` / silent error swallowing**, and **no fallback default values (`|| ''`, `?? []`, `|| 0`) masking missing or mismatched backend response fields**. Use `design/layout-mock-routes.json` (`--mock-routes`) for deterministic layout fixtures instead of hardcoding data.
   - **Stateful/Auth Journey TDD & Anti-Mock Rules (enforced by `check-test-execution.py`)**:
     - **Red-first for auth/session/permission gates**: for requirements involving authentication, token scope/replacement, identity/tenant activation, or protected endpoints, write the failing negative test first (e.g., calling a protected endpoint with an unactivated/account-scoped token MUST fail with `IDENTITY_REQUIRED` / `401` / `403`), then implement the transition and token replacement.
     - **No request-layer mocking in journey/E2E tests**: tests marked `level=e2e` / `journey` / `session` in `design/test-cases.csv` MUST run against the real backend or network-boundary HTTP interception (MSW / Playwright route) and report via `playwright-json` or `junit`; mocking the request/API client module (`vi.mock` / `jest.mock` on `request`/`axios`/`api`) or satisfying `e2e`/`journey` rows via `vitest-json` unit tests is forbidden.
   - Before review, smoke-check key navigation, modals, table interactions, and live API rendering/mutation refresh in a headless browser (Playwright) when available.
10. Update `- [x]` checkboxes in `tasks.md`. Create/update `<module_path>/MODULE.md` when creating a new module or changing external contracts.

### Phase 3: Verify & Independent Review
11. Run `python scripts/verify-before-completion.py <change-id> [--test-dir <dir>] --static-identity <builder-id>` (auto-detects affected stacks; runs tests + `check-test-execution.py` + `check-ui-wiring.py` + `smoke` + static gates).
12. For UI Changes: run `python scripts/check-design-tokens.py --change <change-id> --tokens <token.css>` (and in `standard` profile or when layout checks are enabled, `python scripts/check-figma-layout.py --change <change-id> --base-url <url> [--mock-routes openspec/changes/<change-id>/design/layout-mock-routes.json]`).
13. Dispatch an **independent Reviewer** (subagent or human; `Reviewer/tool != Builder identity`, never Builder self-review, without inheriting Builder chat history) to author `openspec/changes/<change-id>/design/evidence/code-review.md` referencing `ui-wiring-check.json`, `test-execution-check.json`, and `smoke-check.json` (in `standard` profile, also include `## Static analysis`, `## UI fidelity`, and `## Open-Source Implementation References`). **Division of labor with Stage 09**: the Stage 08 Reviewer focuses on static semantic/contract review consuming Builder's machine JSON evidence and does **not** need to re-run the full test/static suite (independent black-box re-execution belongs to Stage 09 Verifier).
    - **Risk-Tiered Review & Delta Re-Review (avoid wasteful full-repo rereads)**:
      - **R1 (Initial review)**: prioritize deep line-by-line review on high-risk surfaces (auth/session/token filters, permission & tenant/enterprise scope guards, state mutations, API contract boundaries, DB migrations/seeds) and spot-check standard layout/CSS boilerplate rather than auditing static styling line by line.
      - **R2+ (Re-review after fixes)**: perform a **delta-only re-review**—verify only the previously flagged blocking findings, their regression tests, and the diff touched since the prior round; never re-audit untouched files from scratch.
    - Mandatory review checks inside `## Spec compliance, security, data consistency, failure paths`:
      - **Frontend Referenced Fields, Collection Shape & Read-After-Write Parity (逐项对照与读写闭环)**: when UI/API are involved, verify item-by-item that every field name, nesting, and collection shape (e.g., flat `parentId` array vs. nested `children` tree) referenced in frontend templates/stores/adapters matches the backend DTO/serializer, `api/openapi.yaml`, and `design/ui-actions.csv` (`response_fields`). Also verify: (a) **masked-field round-trip safety** (edit/re-enable mutations must key on primary ID + explicit target status, never on masked display fields such as `138****0001`), and (b) **read-after-write & modal echo closure** (when a mutation writes to a join/association table such as `org_member`/`role_permission`/`data_grant`, the read endpoint must return those persisted IDs, the picker modal must pre-check existing bindings on open rather than resetting to `[]`, and post-save refresh must re-render from that same backing source rather than filtering an unrelated column). Any mismatch is a **blocking** finding.
      - **Zero Empty `catch` & No Default-Value Masking (禁止空 catch / 默认值掩盖)**: verify there are no empty `catch {}` blocks, no silently swallowed API/IO failures, and no fallback defaults (`|| ''`, `?? []`, `|| 0`, silent `?.` fallbacks) hiding missing/renamed backend contract fields; failures must surface via declared `feedback` / error handlers.
      - **Session State, Privilege Scope & Token Lifecycle Walkthrough (会话状态、权限边界与令牌生命周期走查)**: when auth, token scope/replacement, identity/tenant switching, role assignment, or protected (`x-permission` / `x-auth-state`) endpoints are involved, walk through the AC journey end-to-end (unactivated-state rejection, token replacement/clearing, non-platform admin blocked from assigning platform-scoped roles, and full-set replacement on membership/permission updates so removals take effect) rather than checking only diffs and unit-test green status.
    Run `python scripts/check-code-review.py --change <change-id> --strict`.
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
