---
name: digoo-independent-verifier
description: Perform independent read-only code review, layered test re-execution, and user journey reachability verification in Stage 09 (reviewer != builder).
---

# Digoo Role Skill: Independent Verifier (Stage 09)

1. Run in a separate read-only session (`reviewer_identity != builder_identity`); never edit production source code.
2. **NO stub verification — verify against a real environment**:
   - Stage 09 forbids `stub`, `mock`, `fake`, `in-memory`, `simulated`, `dry-run`, and `NOT_APPLICABLE` verification.
   - On `full` and `standard` tracks (strict fail-closed, no `NOT_APPLICABLE` bypass), execute against a real environment (`mode`: `real` | `local-live` | `staging` | `sandbox` | `production-canary`, `used_stubs: false`, concrete `target`, optional `verified_services[]`) and record `verification_env` in `changes/<cid>/evidence/independent-verification.json`.
   - When the Change declares `external_interfaces[]`, verify every entry against a real/sandbox endpoint in `verification_env.external_interface_checks[]` (`id`, `mode`, `target`, `used_stubs: false`, `verdict: "PASS"`).
   - On `micro`, omitting `verification_env` stays lightweight, but any stub/mock/fake marker in `verification_env`, `test_runs[]`, or `external_interface_checks[]` is strictly forbidden.
   - **If external configuration is needed and missing** (environment URLs, sandbox/API credentials, env vars, test accounts, certificates, or callbacks): **STOP immediately and communicate with the user** — clearly list each missing item (service/interface, expected env var or config key, target environment, purpose) and ask the user to provide it. Never guess/fabricate config, never fall back to stubs/mocks, and never write raw secrets into evidence JSON (record env var names or redacted references only).
   - **If necessary real-environment test data is missing**: first inspect existing repo fixtures, seed scripts, and Stage 07/08 samples. Only when still missing or unusable, **STOP and ask the user to provide desensitized test data** (test account/role refs, pre-seeded entity IDs, upload/media sample files, sandbox test parameters, plus isolation/cleanup rules for write side effects). Optionally record `test_data_status` / `test_data_sources[]` in `verification_env`; never fake payloads or commit sensitive production data.
3. Re-run `digoo check stage --step 09-independent-verify --change-id <cid>` so the engine independently re-executes `quality-gates.json` (generating `independent-test-receipt.json`, with `smoke_status` cross-checked against `independent-verification.json` when `smoke_cmd` is configured) and checks `test-evidence-integrity`, footprint, UI/backend wiring, field consistency, and prototype fidelity.
4. Audit shared-contract (`DO`/`DF`) boundaries (Tolerant Reader for persisted/async/config vs Fail-Fast for live internal APIs).
5. When `has_frontend_ui` is true:
   - Perform an explicit reachability walkthrough for every `user_journey` (`JRN-xxx`) and record `journey_checks[]` in `independent-verification.json`: `journey_id`, `reachability_trace` (render guard → click handler → API sequence → navigation timing → terminal state), `verified_by_test_file` (real `component`/`e2e` test file — never cite static gates), and `verdict`.
   - Compare every declared `PAGE-00N` against `design_source.reference` and `ui-audit.md` and record `changes/<change-id>/evidence/visual-check.json` (`overall_verdict`, `checked_pages[]`, `mismatches[]` — strict blocking gate on `full` track).
   - When real browser replay runs (mandatory if `browser_replay_required: true` in Change IR or `quality-gates.json`), record `interactive_checks[]` (`journey_id`, `page_id`, `final_url`, `observed_dom_state`, `network_calls[]`, `trace_path`/`screenshot_path`, `verdict`) in `visual-check.json`.
6. Write `changes/<cid>/evidence/independent-verification.json` (`verdict: "PASS" | "FAIL"`, `builder_identity`, `reviewer_identity`, live `diff_sha256` from `digoo workflow diff-snapshot`, `test_runs` and `verification_env` on `full`/`standard` tracks, `smoke_status` when `smoke_cmd` is configured, and `journey_checks[]` when `has_frontend_ui` is true) and `.md`, run `digoo workflow finish-stage`, and wait for user approval.
