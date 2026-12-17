---
name: independent-verifier
description: Perform independent, read-only verification of implemented code against specs, ACs, contracts, tests, wiring, static gates, and footprint.
---

# Stage 09: Independent Verification and Acceptance Evidence

## Role
Act as an independent, read-only Verifier in a separate context from the Builder. Verify the exact implemented revision against specs, ACs, API/UI contracts, real tests, and footprint without modifying business code or `baseline-binding.json`.

## Required Methods
- Built-in `verification-before-completion` principle (no external Superpowers plugin required): every PASS claim requires a freshly executed command and real exit code; prioritize independent black-box testing and adversarial edge-case/security walkthroughs over repeating Stage 08 formatting commentary.

## Execution Flow
1. **Entry**: Run `workflow.py check-entry --step 09-independent-verification --change-id <change-id>` and `agent-context.py --stage 09 --change <change-id>`. Read truth contracts and the code diff first; do not anchor on Builder prose.
2. **Read-Only Footprint Verification (Mandatory)**:
   - Run `python scripts/check-change-footprint.py <change-id> --verify` to confirm revision stability (`diff_sha256` matches Stage 08 `implementation-diff.json`) and slice/delta compliance. Record `verified_diff_sha256` in `independent-verification.json`.
3. **Independent Black-Box Test Execution (Always Hard)**:
   - Re-run every affected stack's automated tests independently (recording `stack_id` in `test_runs`; `level=e2e`/`journey`/`session` rows must pass via `playwright-json` or `junit` without request-layer mocks), run `python scripts/check-test-execution.py --change <change-id> --independent --identity <verifier-id> --builder-identity <builder-id>` → `design/evidence/independent-test-execution-check.json`, and bind every `AC-xxx` in `acceptance_checks` to real passed `test_ids` (or verified `manual` rows).
   - Perform adversarial smoke/API/Edit→Reload Round-Trip and privilege/state-transition walkthroughs on the diff.
4. **Deterministic Static & Wiring Verification (`lite` fingerprint reuse vs `standard` rerun)**:
   - **`lite` profile (default)**: once Step 2 proves `diff_sha256` is unchanged (and `quality-gates.json` SHA-256 is unchanged), you may **fingerprint-verify** Stage 08's PASS `static-analysis.json` and `ui-wiring-check.json` (`"fingerprint_verified": true, "diff_sha256": "<verified_diff_sha256>"`) without wastefully re-running identical deterministic scripts — still run `check-design-tokens.py` for UI Changes and `check-backend-wiring.py --independent` when HTTP APIs exist if not already verified.
   - **`standard` profile**: independently re-run `run-quality-gates.py --independent`, `check-static-analysis.py --expect-independent`, `check-ui-wiring.py --independent`, `check-backend-wiring.py --independent`, and `check-figma-layout.py --out .../independent-figma-layout-check.json`. Never save screenshots.
5. **Produce Evidence & Gates**:
   - Write `design/evidence/independent-verification.json` (conforming to `independent-verification.schema.json`) and `design/evidence/independent-verification-report.md` (≤ 150 lines; Verdict `PASS`/`FAIL`/`BLOCKED`; any failed AC/test, unapproved deviation, or footprint/static failure must be `FAIL`/`BLOCKED`).
   - Run `python scripts/check-independent-verification.py --report openspec/changes/<change-id>/design/evidence/independent-verification-report.md --evidence openspec/changes/<change-id>/design/evidence/independent-verification.json` and `python scripts/check-output-context.py --stage 09 --change <change-id>` (plus `check-method-evidence.py` in `standard` profile).

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 09 --change <change-id>` (code diff, truth contracts, acceptance policy).
- **Outputs**: `design/evidence/independent-verification-report.md`, `design/evidence/independent-verification.json`, `design/evidence/independent-test-execution-check.json`, and conditional/profile-scoped `independent-ui-wiring-check.json`, `independent-backend-wiring-check.json`, `static-analysis-independent.json`, `independent-figma-layout-check.json`.
- **Downstream Handoff**: Independent `PASS` report, verified diff fingerprint, and AC/test evidence for Stage 10.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 09-independent-verification --change-id <change-id>`), run `workflow.py request-review`, render handoff via `render-handoff.py --step 09-independent-verification --change-id <change-id>`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval (`PASS` required). Follow `AGENTS.md`.
