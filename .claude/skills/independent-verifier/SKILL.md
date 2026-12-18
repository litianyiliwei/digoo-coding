---
name: independent-verifier
description: Perform independent, read-only verification of implemented code against specs, ACs, contracts, tests, wiring, static gates, and footprint.
---

# Stage 09: Unified Independent Code Review and Verification

## Role
Act as the **unified independent Reviewer & Verifier** in a separate read-only session from the Stage 08 Builder. Perform both deep code review (`design/evidence/code-review.md`) and independent black-box verification of the exact implemented revision against specs, ACs, API/UI contracts, real tests, and footprint without modifying business code or `baseline-binding.json`.

## Hard Red Lines
- **Strict independence & read-only**: Never run Stage 09 in the Builder session (`Reviewer/Verifier != Builder` identity); never modify business code, tests, or `baseline-binding.json`.
- **Built-in `verification-before-completion`**: Every PASS claim requires a freshly executed command and real exit code; never anchor on Builder prose or save screenshots. Any failed AC/test, blocking review finding, unapproved deviation, or footprint/static failure must yield Verdict `FAIL` or `BLOCKED`.
- **Advisory visual UI checks (non-blocking)**: `check-figma-layout.py` and `check-design-tokens.py` run optionally in Stage 09 as **advisory (non-blocking)** reference checks (`advisory_ui_checks` in `independent-verification.json` & `## UI Visual Reference Checks` in the report); visual diffs NEVER block Stage 09 `PASS` and are surfaced to Stage 10 human acceptance for final sign-off.

## Execution Flow
1. **Entry**: Run `workflow.py check-entry --step 09-independent-verification --change-id <change-id>` and `agent-context.py --stage 09 --change <change-id>`. Load `references/code-review-checklist.md`.
2. **Independent Code Review + Footprint Verification**:
   - Inspect the code diff (`implementation-diff.json`) against `references/code-review-checklist.md` (field/shape parity, read-after-write & modal echo, zero empty `catch`, typed DTOs, no hardcoded backend literals, session/token/privilege-scope walkthrough, and any pending `design/footprint-delta.json` approval) and author `design/evidence/code-review.md`.
   - Confirm unchanged `diff_sha256` via `python scripts/check-change-footprint.py <change-id> --verify`.
3. **Independent Black-Box Verification**:
   - Independently execute affected-stack tests (`e2e`/`journey`/`session` via `playwright-json` or `junit`, never mocked request stubs), run `check-test-execution.py --change <change-id> --independent --identity <verifier-id> --builder-identity <builder-id>`, and perform adversarial smoke/API/Edit→Reload/authz walkthroughs.
   - **Visual UI checks (Stage 09 Advisory / Non-Blocking)**: when visual artifacts exist (`design/figma-layout.csv` and/or CSS token sources), optionally run `check-stage.py --step 09 --change-id <change-id> [--tokens <token.css>] [--base-url <url>]` (or invoke `check-figma-layout.py --out .../independent-figma-layout-check.json` / `check-design-tokens.py` directly). Results are captured in `advisory_ui_checks` for human review in Stage 10 and **never block Stage 09 `PASS`**.
   - **Behavioral UI & Deterministic Checks (HARD)**: `ui_wiring_check` is **HARD for all frontend UI modes** (`design-first`, `requirements-direct`, `mixed`). Once `diff_sha256` & `quality-gates.json` hashes are verified unchanged, `gen-verification-bundle.py` may reuse Stage 08 PASS `static-analysis.json`, `ui-wiring-check.json`, and `field-consistency-check.json` via `fingerprint_verified: true` (or you may re-run any of them with `--independent`).
4. **Auto-Generate Verification Bundle & Stage-End Gate**:
   - Run `python scripts/gen-verification-bundle.py <change-id> --verifier <verifier-id> --builder <builder-id>` to auto-aggregate `design/evidence/independent-verification.json` and auto-render `design/evidence/independent-verification-report.md` (eliminating manual JSON/table copying).
   - Finalize via `python scripts/workflow.py finish-stage --step 09-independent-verification --change-id <change-id> --summary "<summary>"` (runs `check-stage.py --step 09` → `gen-stage-evidence.py` → `request-review` → `render-handoff.py`) and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 09 --change <change-id>` (code diff, truth contracts, `references/code-review-checklist.md`).
- **Outputs**: `design/evidence/code-review.md`, `design/evidence/independent-verification-report.md`, `design/evidence/independent-verification.json`, `design/evidence/independent-test-execution-check.json`, and conditional/advisory independent wiring/static/layout JSONs.
- **Downstream Handoff**: Independent `PASS` code review + verification report, verified diff fingerprint, and AC/test evidence for Stage 10.
- **Review & Boundaries**:
  - Finalize via `workflow.py finish-stage --step 09-independent-verification --change-id <change-id> --summary "<summary>"`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval (`workflow.py approve --step 09-independent-verification --change-id <change-id> --approver "<user>" --transition`; `PASS` required). Follow `AGENTS.md`.
