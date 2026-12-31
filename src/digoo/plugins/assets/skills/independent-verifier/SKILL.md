---
name: digoo-independent-verifier
description: Perform independent read-only code review, real-environment verification, layered test re-execution, and reachability/visual checks in Stage 09 (reviewer != builder).
---

# Digoo Role Skill: Independent Verifier (Stage 09)

1. Execute in a **fresh independent read-only session** (`reviewer_identity != builder_identity`); never edit business source files. Start with `digoo context --stage 09 --change-id <cid>` (`upstream_digest` gives `builder_identity`, Stage 08 `diff_sha256`, `slice`, `codebase_understanding`, and pending exceptions) and scope deep checks via `--page-id`, `--journey-id`, or `--op-id`.
2. **Real-environment verification (NO stubs/mocks)**:
   - Stage 09 forbids `stub`, `mock`, `fake`, `in-memory`, `simulated`, `dry-run`, and `NOT_APPLICABLE`. On `full`/`standard`, record `verification_env` (`mode`: `real|local-live|staging|sandbox|production-canary`, `used_stubs: false`, concrete `target`, plus `external_interface_checks[]` covering all declared `external_interfaces[]`). On `micro`, omitting `verification_env` stays lightweight, but stub markers are still forbidden.
   - If required external config (URLs, sandbox creds/env vars, test accounts, callbacks) or real-environment test data (after checking existing fixtures/seeds) is missing: **STOP immediately**, list the missing items clearly, and ask the user for desensitized data/config. Never fabricate values, fall back to stubs, or write raw secrets into evidence JSON.
3. **Independent test re-run & contract audit**:
   - Run `digoo check stage --step 09-independent-verify --change-id <cid>` to generate protected `independent-test-receipt.json` and check wiring, footprint, field consistency, and anti-substitution receipts.
   - Audit shared-contract boundaries (`Tolerant Reader` vs `Fail-Fast`), OpenAPI query array serialization parity (`style`/`explode`), and HTTP 400 rejection of unknown query keys and invalid enums over real HTTP.
   - Review and sign off (`APPROVED`/`REJECTED`) any `REQUESTED` entries in `changes/<cid>/evidence/exceptions.json` (builder cannot self-approve).
4. **Frontend reachability & prototype fidelity (`has_frontend_ui: true`)**:
   - Trace every `user_journey` (`JRN-xxx`) in `journey_checks[]` (`reachability_trace` + real `component`/`e2e` `verified_by_test_file`, never static gates). When a journey links `flow_ref` (see `upstream_digest.user_journey_flows` / `--journey-id`'s `scoped_domain_flow`), perform a non-blocking guiding walkthrough of the covered nodes, roles, and `next` transitions and note any deviation in the verification summary for human review.
   - Compare every `PAGE-00N` (including non-primary/error states) against Stage 06 prototype HTML (`--page-id <PAGE-00N>`) and record `changes/<cid>/evidence/visual-check.json` (strict blocking gate on `full` track) with `checked_pages[].controls[]` or Playwright `dom_snapshot_path` (no prose-only PASS), plus `interactive_checks[]` when `browser_replay_required: true`.
5. **Prepare evidence & stop**:
   - Run `digoo workflow prepare-verifier-evidence --change-id <cid> --reviewer <id>` to auto-populate `builder_identity`, live `diff_sha256`, `test_runs`, `tc_results`, and `journey_checks`/`external_interface_checks` skeletons, complete `verification_env` (and optional custom notes; `independent-verification.md` is auto-rendered during `finish-stage` if omitted), run `digoo workflow finish-stage --step 09-independent-verify --change-id <cid> --summary "<summary>" --reviewer-focus "<focus>"`, and wait for explicit user approval.
