# Changelog

## 4.12.0 — 2026-12-31

### Added

- **Guiding Business-Flow Context Propagation (`context.py`, `workflow.spec.json`, `skills/`)** — Propagated Stage 02 `.digoo/ir/domain.json` `flows[]` as non-blocking guiding context across downstream stages with zero new hard gates or warnings: surfaced compact `domain_flows` (`[{id, name}]`) in Stage 03 and Stage 07 `upstream_digest`, attached `scoped_domain_flow` (nodes, roles, `next` transitions) in `--journey-id` task packets (and `SCOPED_DOMAIN_FLOW (guide): ...` in text output) whenever a journey specifies `flow_ref`, and exposed optional `upstream_digest.user_journey_flows` in Stage 09 overview for soft walkthrough verification.
- **Guiding Conventions Across Spec & Role Skills (`workflow.spec.json`, `architect`/`designer`/`builder`/`independent-verifier` `SKILL.md`)** — Documented keeping business flows canonical in Stage 02 `domain.json` (Stage 03 references `FLOW-xxx`), optionally linking `user_journeys[].flow_ref` in Stage 07, using `scoped_domain_flow` in Stage 08, and performing a non-blocking guiding walkthrough in Stage 09 `journey_checks[]` noting any deviation for human review.
- **Tests** — Added `test_domain_flows_propagate_as_guiding_context_without_hard_constraint` in `tests/test_context_focus_optimizations.py` covering Stage 03/07 `domain_flows`, Stage 08/09 `scoped_domain_flow` & `user_journey_flows`, and zero-warning/zero-error omission of `flow_ref` (`165 passed`, `25` registered gates, `io_closure: OK`).

## 4.11.1 — 2026-12-31

### Fixed

- **Exclude Agent Workspace Directories from Footprint, `diff_sha256`, and Stage 09 Read-Only Guard (`footprint.py`, `guard.py`)** — Added `AGENT_META_DIRS` (`.claude`, `.cursor`, `.qoder`, `.codex`, `.workbuddy`, `.trae`, `.gemini`) and shared `is_non_code_meta_path()` so agent-managed logs/notes/config changes under those directories no longer cause false-positive `FOOTPRINT_OUT_OF_SLICE`, `BV_DIFF_HASH_DRIFT`, `VERIFICATION_RECEIPT_DRIFT`, or `stage09-source-readonly` blocks across Git and non-Git fallback modes.
- **Tests** — Added `test_agent_meta_dirs_excluded_from_footprint_diff_and_stage09_guard` in `tests/test_gates_and_analyzers.py` (`164 passed`, `25` registered gates, `io_closure: OK`).

## 4.11.0 — 2026-12-31

### Added

- **Cross-Cutting Conventions, Scope-Matched Constraints & Hard-Constraint Pinning (`ir_store.py`, `builtin_gates.py`, `guard.py`, `dag.py`, `context.py`, `handoff.py`)** — Added structured `cross_cutting[]` conventions in `baseline-manifest.json` with validation and Stage 07–09 scope-matched context injection; pinned frozen `HARD` constraints SHA-256 inside volatile `.digoo/ir/governance.json` (blocking tampering in `guard`, `check_entry`, and `ci-check` while keeping `open_questions`/`lessons` editable); expanded `scope_matches_change()` to cover `slice.integration` and glob/`/**` patterns without silent fallback.
- **Configurable `approval_policy` & Deterministic Review Packets (`workflow.spec.json`, `dag.py`, `handoff.py`, `cli/main.py`, `cli/init_cmd.py`, `mcp/server.py`)** — Added `approval_policy` (`standard` | `auto-low-risk`) to tracks and `init`/`workflow set-policy`; surfaced `next_session_boundary` and `auto_skipped` on `auto-low-risk` transitions (including Stage 08 -> 09 `fresh_required`); computed deterministic `content_sha256` independent of timestamps/durations; streamlined Stage 10 `session_boundary` to `continue` and exposed `--reviewer-focus` across `next-step`, `rules_*.md`, and all 8 role skills.
- **Stage 08 Preflight & Auto-Rendered `independent-verification.md` (`context.py`, `handoff.py`, `dag.py`)** — Added Stage 08 `preflight_checklist` (`slice_declared`, `quality_gates_or_waiver`, `openapi_present`, `prototype_refs_present`) and `quality_commands` digest; added `render_independent_verification_markdown()` auto-invoked during Stage 09 `finish-stage` when `independent-verification.md` is missing or previously auto-generated (leaving custom human reports untouched).
- **Plugin Subagents, Stale Registry Detection & Minor-Floor Version Pinning (`plugins/builder.py`, `cli/doctor.py`, `storage/paths.py`)** — Added Claude Code subagent templates (`digoo-builder.md`, `digoo-independent-verifier.md`) closing evidence prep and `finish-stage --reviewer-focus`; checked missing role skills in `status_plugins()` and stale `installed_plugins.json` entries in `digoo doctor`; tightened `default_version_spec()` to `>=<major>.<minor>.0,<major+1>.0.0` to block CLI downgrade skew while permitting forward upgrades.
- **Tests** — Added `tests/test_cross_cutting_and_scope.py`, `tests/test_step1_audit_fixes.py`, `tests/test_step2_decoupling_and_plugins.py`, `tests/test_step2_hardening.py`, `tests/test_step3_projection_and_slicing.py`, and `tests/test_step4_structural_slimming.py` (`163 passed`, `25` registered gates, `io_closure: OK`).

### Changed

- **Unified Context Projection, Smaller Scoped Slices & High-Attention Ordering (`context.py`, `openapi.py`)** — Preserved `kind`, `param`, `options_enum`, `dom_marker`, `non_ui_params`, query `*`/`type`, and `SCOPED_UX_DEVIATIONS` in `format_stage_context_text()`; moved `GOVERNANCE`/`CROSS_CUTTING`/`IR_SLICE` ahead of `INPUTS`/`OUTPUTS`/`GATES`/`GUIDANCE`; collapsed redundant `PREFLIGHT` prose when `PREFLIGHT_WARNING` is present and compacted `GATES` to a single line; prevented pure `--op-id` scope from pulling referencing frontend pages' controls (`REFERENCED_BY_PAGES` only), narrowed `--journey-id` `api_query_params`/`scoped_test_cases`/`journey_progress`, deduplicated `slice`/`ux_deviations`, stripped redundant flat `*_fields` from scoped OpenAPI text, enriched Stage 07–10 digests (`baseline_stacks`, `baseline_external_review`, full 64-char `diff_sha256`, `external_interfaces`/`external_materials`, self-contained Stage 10 walkthrough), and added `description`/`example`/`readOnly`/array `items_constraints` plus single-pass `doc` reuse in `openapi.py`.
- **Folded Diagnostics & `finish-stage` Error Parity (`domain/errors.py`, `gates/registry.py`, `dag.py`, `cli/main.py`, `mcp/server.py`)** — Added `StageGateFailureError` so CLI and MCP `finish-stage` emit folded gate diagnostics directly on failure without requiring a follow-up `check stage` run; deduplicated identical `fix_hint` strings within a gate; changed `priority_fixes` to round-robin across failing gates by `(gate_id, code)` with occurrence counts; aligned CLI `finish-stage` success output with MCP compact payload.
- **De-Anchored `constraint_bindings` & Spec Hygiene (`ir_store.py`, `context.py`, `workflow.spec.json`, `skills/`)** — Accepted `PLANNED` (alongside `SATISFIED`/`N/A`) for Stage 07 `constraint_bindings` and framed Stage 09 bindings as `[CLAIM]` items to verify; added `AGENTS.md` to Stage 03 `standard` inputs; switched Stage 04 roadmap AC budget guidance to per-track limits (`full<=30, standard<=20, micro<=8`); focused Stage 05 Change IR description on requirements-phase fields; marked Stage 07 `ui-audit.md` input as `priority: "view"`; unified Stage 06 reconciliation wording on grouped numbered checklist confirmation.

### Security & Fixed

- **Non-Destructive `_DIR_TARGETS` `.mcp.json` Merge (`plugins/builder.py`)** — Switched `qoder`/`codex`/`workbuddy`/`trae` `.mcp.json` install/uninstall from full-file overwrite/unlink to JSON key-level merge/removal of `mcpServers.digoo`.
- **Pre-Write `digoo guard` Patch Simulation (`guard.py`, `cli/main.py`)** — Added `extract_hook_content()` to reconstruct proposed `.digoo/ir/governance.json` content across `Write`/`Edit`/`MultiEdit`/`replace_file_content`/`multi_replace_file_content` hook payloads so frozen `HARD` constraint edits are blocked pre-write outside MCP.
- **Stage 06/08/09 Context & Verification Bug Fixes (`context.py`, `verify.py`, `footprint.py`, `exceptions_store.py`, `init_cmd.py`)** — Exposed `design_source` and prototype HTML file pointers in Stage 06 context; fixed cross-Change `open_questions` leakage into Stages 02/03; fixed `exceptions.pending_review` counting `REJECTED` entries; aligned `visual-advisory` effective advisory flag on `standard`/`micro` tracks in `context.py`; fixed `constraint_bindings` dropping rules or hiding unbound frozen `HARD` constraints; added token-boundary `matches_tc_id()` so `TC-1` never matches `TC-10`; enforced `REJECTED` footprint delta blocking, `git -z` non-ASCII paths, canonical exception status checks, and `builder_identity` cross-verification; added `.digoo/evidence/**` to `AGENTS.md` templates.

## 4.10.0 — 2026-12-31

### Changed

- **Context-Focus Slimming & 8 Focused Role Skills (`rules_zh.md`, `rules_en.md`, `skills/`, `workflow.spec.json`, `plugins/builder.py`, `cli/init_cmd.py`, `README.md`)** — Trimmed always-loaded bilingual global rules by ~76% (`rules_zh.md`: 5,752 -> 1,373 chars; `rules_en.md`: 9,657 -> 2,317 chars) to cross-stage invariants only; split monolithic `architect-analyst` (10,482 chars across Stages 02–07) into 4 cohesive stage-aligned skills (`analyst` for 02/05, `architect` for 03/04, `ui-reviewer` for 06, `designer` for 07) for 8 total focused role skills; added `InputSpec.priority` (`primary` | `view` | `on_demand`) and conditional `GuidanceSpec` (`when` / `tracks`) so non-applicable UI/API/track guidance is filtered out of `digoo context`.
- **Stage 07 `development_mode` Baseline Inheritance (`ir_store.py`, `context.py`, `handoff.py`)** — Allowed Stage 07 `development_mode` to inherit a confirmed Stage 03 baseline (`inherited_from_baseline: true` or matching/upgraded `existing` mode + `summary`) without repeating redundant Q&A, while still enforcing user Q&A on `existing -> greenfield` downgrades and strictly requiring Change-scoped `codebase_understanding` whenever `mode == "existing"`.
- **Expanded Vue/JSX Interactive Event Recognition (`ast_backend.py`, `wiring.py`)** — Extended `INTERACTIVE_TAG_RE` and `EMPTY_HANDLER_RE` to cover `input`, `blur`, `select`, `clear`, `keydown`, `keyup`, and `update:modelValue` / `update:model-value` handlers.

### Added

- **Full-Stack Context Slicing, OpenAPI Operation Slicer & Complete Text Rendering (`openapi.py`, `context.py`, `ir_store.py`, `cli/main.py`, `mcp/server.py`)** — Added `extract_all_operation_summaries()` and `slice_openapi_operation()` in `openapi.py`; added `--op-id` and `--ac-id` to `digoo context` / MCP `digoo_context` and upgraded `--journey-id` / `--page-id` into self-contained full-stack task packets (`scoped_journey`, `scoped_ui_actions`, `scoped_openapi_operations`, `scoped_field_mappings`, `scoped_acceptance_criteria`, `scoped_test_cases`, `slice`, demoting inlined monolithic inputs); fixed `format_stage_context_text()` to render full `IR_SLICE` items, actual `GOVERNANCE` entries, `INTERACTION_CHECKLIST`, `style`/`explode`, and `external` descriptions; extended `query_ir_by_ids` to index `external_interfaces`, page `controls[]`, `do_operations`, and `shared_contract_impacts`.
- **Session Boundaries, Upstream Cold-Start Digest, `codebase_understanding` Flow-Through & Stage 08 Journey Progress (`models.py`, `workflow_spec.py`, `dag.py`, `context.py`)** — Added `StageSpec.session_boundary` (`continue` | `fresh_recommended` | `fresh_required`) surfaced in `next-step`, `context`, `approve`, and `transition`; injected compact stage-projected `upstream_digest` (stripping Stage 05/06 historical Q&A noise in Stages 08/09, flowing `codebase_understanding` into Stages 08/09, and tracking Stage 08 `journey_progress` from receipts); added upfront `preflight_checklist[]`, extended `governance.lessons` to Stages 02–09 and `open_questions` to Stage 06, and added advisory >30KB input slicing hints for OpenAPI/IR/design files.
- **Stage 09 `prepare-verifier-evidence`, MCP `digoo_ir_scaffold` & `PRIORITY_FIXES` Grouping (`dag.py`, `cli/main.py`, `mcp/server.py`)** — Added `digoo workflow prepare-verifier-evidence` and MCP `digoo_prepare_verifier_evidence` (blocking self-review and pre-populating `builder_identity`, live `diff_sha256`, `test_runs`, `tc_results`, `external_interface_checks[]`, and `journey_checks[]` skeletons), exposed `digoo_ir_scaffold` via MCP, and upgraded `digoo check stage` CLI output with severity ordering, `INFO` collapsing, and top-3 `PRIORITY_FIXES`.
- **Tests** — Added `tests/test_context_focus_optimizations.py` and expanded analyzer tests (`126 passed`, `25` registered gates, `io_closure: OK`).

## 4.9.0 — 2026-12-30

### Added

- **Stage 06 Prototype-vs-Requirements Consistency Gate (`prototype_consistency_review`)** — Added `.digoo/ir/domain.json`, `docs/product/requirements.md` (`full` track), and `external:prototype-consistency-confirmation` inputs plus reconciliation guidance to `06-ui-review` in `workflow.spec.json`; added `validate_prototype_consistency_review()` / `validate_change_prototype_consistency()` in `ir_store.py` requiring `status: "CONSISTENT"`, `summary`, `checked_against[]`, and `discrepancies[]` (`[]` when clean, or every discrepancy with unique `id`, `requirement_desc`, `prototype_desc`, item-by-item `question`/`user_answer`, `resolution` in `UPDATE_PROTOTYPE | UPDATE_REQUIREMENTS | UPDATE_BOTH` with no waive/defer bypass, existing direction-checked `modified_artifacts[]`, and `status: "RESOLVED"`).
- **Stage 06/07/CI Enforcement & Sync Checks (`builtin_gates.py`, `cli/main.py`)** — Enforced `prototype_consistency_review` as blocking in Stage 06 `ui-design-audit` when `has_frontend_ui=true`, re-validating Stage 05 Change IR and detecting stale `proposal.md` (including updated AC descriptions, `PROTO_CONSISTENCY_PROPOSAL_STALE`) whenever requirements were modified; enforced `prototype_consistency_review` as a safety-net check in Stage 07 `change-contract` and `digoo ci-check` on `full`-track UI Changes (after Stage 06 completion).
- **Preflight Warning, Rendering, IR Query & Assets (`context.py`, `handoff.py`, `ir_store.py`, `architect-analyst/SKILL.md`, `rules_zh.md`, `rules_en.md`)** — Surfaced Stage 06 `preflight_warning` listing unresolved discrepancy IDs until `CONSISTENT`, rendered `## Prototype-Requirements Consistency Review` in Stage 06 handoff reports and `### Prototype-Requirements Reconciliation Log` in `design.md`, enabled `digoo ir query` slicing by discrepancy ID, and synced `architect-analyst/SKILL.md` and bilingual rules.
- **Tests** — Added `tests/test_stage06_prototype_consistency.py` and updated `tests/conftest.py` (`118 passed`, `25` registered gates, `io_closure: OK`).

## 4.8.1 — 2026-12-30

### Fixed & Hardened

- **Close Empty `pages[].controls[]` Escape Hatch & Prevent Widget False Positives (`ir_store.py`, `wiring.py`, `openapi.py`, `context.py`)** — Enforced Stage 07 explicit query-param claiming (`IR_PAGE_QUERY_PARAM_UNDECLARED`) and unpacked coarse multi-control actions (`IR_UI_ACTION_COARSE`) as `ERROR` on `full` track (`WARN` on `standard`/`micro`); stopped downgrading missing unbound `UI_QUERY_PARAM_UNCONTROLLED` params to silent `INFO`/`PASS` when `controls[]` is empty (`ERROR` on `full`, `WARN` on `standard`/`micro`); added `size`/`sortOrder`/`sortDir` to `QUERY_ENVELOPE_PARAMS`; added `ui_actions[].fixed_params` (disallowed on filter/search actions) so non-filter summary widgets reusing list APIs avoid false positives and omit unrelated query params from `digoo context`.
- **Stage 09 Prototype HTML Control Extraction & CLI Severity Tags (`builtin_gates.py`, `cli/main.py`)** — Added pure-stdlib `_PrototypeControlExtractor` to detect interactive controls in local Stage 06 prototype HTML (including `<script>` template literals) so `full`-track `visual-advisory` rejects prose-only `PASS` and empty `controls: []` even when `pages[].controls[]` was omitted; printed `[ERROR]`/`[WARN]`/`[INFO]` severity prefixes in `digoo check stage` output.
- **Lean Spec/Skills & Tests** — Tightened Stage 07/09 guidance in `workflow.spec.json`, `architect-analyst/SKILL.md`, and `independent-verifier/SKILL.md` with net-negative prompt size delta (`-265` chars, `rules_*.md` unchanged); expanded `tests/test_ui_controls_and_context_slicing.py` (`114 passed`, `25` registered gates, `io_closure: OK`).

## 4.8.0 — 2026-12-30

### Added

- **Stage 03 & Stage 07 Development Mode Confirmation & Existing Codebase Understanding Gate (`development_mode`)** — Added `external:development-mode-confirmation` inputs, guidance, and strict `validate_development_mode()` enforcement in Stage 03 (`docs/architecture/baseline-manifest.json` via `architecture-baseline`) and Stage 07 (`.digoo/ir/changes/<change-id>.json` via `validate_change_ir(..., phase="design")`, covering `full`/`standard`/`micro`): requires explicitly asking the user whether development is `greenfield` or `existing` with confirmed Q&A (`questions_asked[]`); when `mode == "existing"`, requires `codebase_understanding` (`status: "COMPLETED"`, non-empty `reviewed_paths[]`, and `summary`) before designing (`ir_store.py`, `builtin_gates.py`, `workflow.spec.json`).
- **Preflight Warnings, Rendering, Scaffolding & Assets** — Surfaced `development_mode` preflight warnings in `context.py` (merging cleanly with deferred Stage 07 `external_interfaces_review` warnings), rendered `## Development Mode` / `### Existing Codebase Understanding` in `design.md` (`ir_store.py`) and Stage 03/07 handoff reports (`handoff.py`), added starter `development_mode` blocks to `scaffold_project_artifacts(stage="03")` and `scaffold_sample_change_ir()`, and updated `architect-analyst/SKILL.md`, `rules_zh.md`, and `rules_en.md`.
- **Tests** — Added `tests/test_development_mode.py` and updated shared fixtures in `tests/conftest.py` and `tests/test_stage_optimizations.py` (`112 passed`, `25` registered gates, `io_closure: OK`).

## 4.7.0 — 2026-12-30

### Security & Fixed

- **Protect `.digoo/evidence/` & Pin Approval Packet SHA (`guard.py`, `dag.py`, `handoff.py`)** — Added `.digoo/evidence` to `PROTECTED_STATE_PREFIXES`; `dag.approve()` pins `review_packet_sha256` inside protected `approvals_history` and `stage_approved` events, and `verify_handoff_manifest()` cross-checks that pin against live packet bytes.
- **Close `quality_gates_waiver` Self-Waiver & Enforce Baseline SHA Across All Change Stages (`workflow.spec.json`, `verify.py`, `dag.py`, `handoff.py`)** — Removed `volatile: true` from `docs/architecture/baseline-manifest.json`; required explicit approved waiver records in protected `.digoo/state/project.json` or `quality_gates_waiver_approved` events via `dag.approve_quality_gates_waiver()`; moved frozen baseline SHA verification to run at every Change stage entry while allowing legitimate `FROZEN` pin updates in `verify_artifact_hashes()`.
- **Enforce Stage 09 Anti-Substitution & Strict Test Report Filtering (`builtin_gates.py`, `verify.py`)** — Stopped allowing Stage 09 to skip `tc_results[]` verification when omitted on UI Changes with component/e2e tests; updated `_parse_test_report()` for JUnit XML, Vitest/Jest JSON, and Playwright JSON to strictly exclude `skipped`/`pending`/`todo`/`failed` tests and removed the `[:200]` passing-test title truncation.
- **Guard `ir render` Against Future/Frozen Overwrites (`ir_store.py`)** — Routed all 6 Markdown views (including `design.md` and `traceability.md`) through `guard.evaluate_write()` for both explicit and bulk renders (`respect_guard=True` by default).
- **Prevent Cross-Track Deadlocks & Cascade Project `reopen` (`dag.py`)** — Rejected `start_change()` when the project track lacks baseline stages required by the Change track; cascaded project-stage `reopen()` to reset affected Change lanes and emit `change_invalidated_by_project_reopen` events.
- **Harden Stage 10 Acceptance Audit & Roadmap Sync (`builtin_gates.py`, `dag.py`, `workflow.spec.json`)** — Enforced live `diff_sha256` match against Stage 09 `independent-verification.json`, checked no leftover `UNDER_AMENDMENT`/`REOPENED` baseline state and confirmed a completed amendment updated `manifest_sha256` when `baseline_impact != NO_IMPACT`, auto-backfilled `ACCEPTED` status in `roadmap.json` on Stage 10 approval, and clarified `micro` track ends at Stage 09.

### Changed

- **Waivers Require Explicit `APPROVED` Status (`wiring.py`, `exceptions_store.py`)** — Only `status == "APPROVED"` waivers with non-empty `approved_by` suppress static-analysis findings; removed hardcoded `APPROVED` promotion on legacy Change IR `static_waivers[]` and stopped skipping them in Stage 09 validation.
- **Tighten `WARN` Gate Passing Semantics (`models.py`, `registry.py`, `builtin_gates.py`, `ir_store.py`, `footprint.py`, `wiring.py`)** — `GateReport.passed` now allows `WARN` only when `advisory=True`; ran `visual-advisory` as advisory on non-`full` tracks (strict on `full`); upgraded `TOOLCHAIN_NO_VERSION`, `IR_DO_OWNER_MISSING`, and `IR_DOMAIN_UNREADABLE` to `ERROR`; downgraded pure guideline hints to `INFO`.
- **Non-Git Footprint, Entry Checks & Stage 09 Source Read-Only Guard (`footprint.py`, `cli/main.py`, `mcp/server.py`, `guard.py`)** — Reused `_non_git_source_files()` inside `check_change_footprint()` outside Git; wired `dag.check_entry()` into `digoo check stage` and `digoo_check_stage` (with `--preview` / `preview: true` opt-out); blocked writes to business source files while an active Change is in Stage 09 (tests and governed docs remain writable).
- **MCP/Plugin Version & Spec SHA Pinning (`plugins/builder.py`, `mcp/server.py`, `verify.py`, `handoff.py`)** — Switched generated MCP config to `sys.executable -m digoo mcp`; exposed `spec_version` and `spec_sha256` in MCP `initialize` `serverInfo`, receipts, and review packets.
- **Spec Slimming, IR Refinements & Micro Safety Floor (`workflow.spec.json`, `workflow_spec.py`, `ir_store.py`, `builtin_gates.py`)** — Removed legacy `footprint-delta.json` / `static-waivers.json` from Stage 08–10 spec contracts (read-only compat remains in `exceptions_store.py`); merged duplicate Stage 07 Change IR input; allowed `existing_materials`/`existing_stack` + `summary` without forced fake `questions_asked`; added `verification_strategy` (compat with `test_double`); required non-empty `acceptance_criteria[].description` and valid `roadmap.changes[].track`; required `test_runs` on `micro` Stage 09 when non-doc code files changed.

### CI & Tests

- Expanded `.github/workflows/ci.yml` to a Python `3.10`–`3.13` matrix with plugin build and MCP `spec_sha256` smoke checks.
- Added `tests/test_p0_audit_regressions.py`, `tests/test_p1_batch2_hardening.py`, and `tests/test_batch3_consistency_and_ci.py` (`108 passed`, `25` registered gates, `io_closure: OK`).

## 4.6.3 — 2026-12-29

### Added

- **OpenAPI Parameter Serialization & Enum Validation (`openapi.py`, `wiring.py`)** — Merged path-item and operation `parameters` (with `$ref` resolution and operation override) in `validate_openapi_contract()`; enforced explicit `style` and boolean `explode` on query array parameters (`OPENAPI_ARRAY_PARAM_STYLE_MISSING`), valid query `style` values (`OPENAPI_PARAM_STYLE_INVALID`), typed array parameter `items` (`OPENAPI_UNTYPED_PARAMETER`), and non-empty duplicate-free `enum` lists across parameters, `requestBody`, and `2xx` responses (`OPENAPI_INVALID_ENUM`); exposed `query` fields in operation metadata and included non-pagination business query filter parameters in `FieldConsistencyAnalyzer` (excluding common transport keys like `page`/`pageSize`/`sort`/`order`).
- **Stage 07–09 Contract Spec, Skills, Rules & Tests** — Updated `workflow.spec.json`, `architect-analyst/SKILL.md`, `builder/SKILL.md`, `independent-verifier/SKILL.md`, `rules_zh.md`, and `rules_en.md` to freeze closed-set `enum` values and query array `style`/`explode` in Stage 07, keep a single source of truth with OpenAPI and return HTTP 400 Fail-Fast for unknown query keys/invalid enum values in Stage 08, and verify encoding parity and 400 rejections over real HTTP in Stage 09; added regression tests in `tests/test_openapi_parameters.py` (`68 passed`, `25` registered gates, `io_closure: OK`).

## 4.6.2 — 2026-12-29

### Changed

- **Stage 06 Prototype HTML as Authoritative Stage 08/09 Input (`workflow.spec.json`, `context.py`)** — Declared optional `changes/<change-id>/design/prototype.html` (single-file) and `changes/<change-id>/design/prototype/` (multi-file directory: `index.html`, `styles.css`, `PAGE-00N-*.html`) as Stage 06 contract artifacts and Stage 08/09 inputs on `full` track so `guard.py` freezes prototype files after Stage 06 approval; updated `build_stage_context()` in `context.py` to support directory `is_dir()` checks, include `component_path` in `pages[]`, inject `design_source.reference` and unique local `pages[].prototype_ref` paths directly into Stage 08/09 `inputs[]`, and hide nonexistent default placeholders.
- **Skills, Rules & Tests** — Updated `architect-analyst/SKILL.md`, `builder/SKILL.md`, `independent-verifier/SKILL.md`, `rules_zh.md`, and `rules_en.md` to establish Stage 06 prototype HTML (preferring one HTML file per page + shared `styles.css` + `index.html` for multi-page or >500-line prototypes) as the authoritative UI source of truth for Stages 08 & 09; added multi-file input & guard-freeze tests in `tests/test_ui_fidelity.py` (`63 passed`, `25` registered gates, `io_closure: OK`).

## 4.6.1 — 2026-12-29

### Added

- **Stage 09 Real-Environment Test Data Guidance & Checks (`external:real-env-test-data`, `test_data_status`, `test_data_sources[]`)** — Added optional `external:real-env-test-data` input to Stage 09 in `workflow.spec.json`; extended `validate_verification_env()` in `verify.py` to block fail-closed (`IV_TEST_DATA_PENDING`) when `verification_env.test_data_status` is `MISSING`/`PENDING`/`WAITING_USER`/`PENDING_USER`/`UNAVAILABLE` and validate optional `test_data_sources[]` entries (rejecting placeholders and stub/mock markers); rendered `Test Data` in Stage 09/10 handoff reports (`handoff.py`); expanded Stage 09 `preflight_warning` (`context.py`), `independent-verifier/SKILL.md`, `rules_zh.md`, `rules_en.md`, and `tests/test_stage09_real_env_verification.py` (`62 passed`, `25` registered gates, `io_closure: OK`).

## 4.6.0 — 2026-12-29

### Added

- **Stage 09 Real-Environment Verification Gate (`verification_env`)** — Added `validate_verification_env()` in `verify.py` (enforced by `independent-verification` and `ci-check`): forbids `stub`/`mock`/`fake`/`in-memory`/`simulated`/`dry-run`/`not_applicable` verification across all tracks (`IV_STUB_VERIFICATION_FORBIDDEN`), requires concrete `verification_env` (`mode`: `real|local-live|staging|sandbox|production-canary`, `used_stubs: false`, concrete `target`, optional `verified_services[]`) plus `external_interface_checks[]` covering every declared `external_interfaces[]` entry on `full`/`standard` tracks (no `NOT_APPLICABLE` bypass), blocks on missing external config (`IV_EXTERNAL_CONFIG_PENDING`), injects Stage 09 preflight warnings in `context.py`, and renders `## Real-Environment Verification` in Stage 09/10 handoff reports (`handoff.py`).
- **Project Baseline IR Scaffolding (`digoo ir scaffold`)** — Added `scaffold_project_artifacts(root, stage=...)` in `ir_store.py` and `digoo ir scaffold --stage <02|03|04|all>` in `cli/main.py` to non-destructively create starter `.digoo/ir/domain.json`, `docs/architecture/baseline-manifest.json`, and `.digoo/ir/roadmap.json` templates without altering `digoo init`.
- **Tests** — Added `tests/test_stage09_real_env_verification.py` and `tests/test_stage_optimizations.py` (`62 passed`, `25` registered gates, `io_closure: OK`).

### Fixed

- **Gate Execution Ordering (`registry.py`)** — Execute `serial_jobs` (e.g. `quality-tests`) before `parallel_jobs` so `test-execution-receipt.json` / `independent-test-receipt.json` are generated fresh before `test-evidence-integrity` reads them.
- **Micro Track Lightweight Flow (`ir_store.py`, `context.py`)** — `scaffold_sample_change_ir(..., track="micro")` omits Stage 05 `requirements_discovery` / `competitor_research` stubs so Stage 07 design validation passes cleanly; aligned Stage 07 `external_interfaces_review` preflight warning condition with the hard gate (`has_ch_ext or b_ext_status == "DEFERRED_TO_STAGE_07"`).
- **Stage 08–10 Hardening & Cross-Lane Integrity (`dag.py`, `builtin_gates.py`, `workflow.spec.json`)** — Added cross-lane `baseline-manifest.json` SHA-256 drift detection in `check_entry()`; tracked `footprint-delta.json` as an optional Stage 09 artifact (consumed optionally by Stage 10) so it freezes upon Stage 09 completion; added `safe_resolve_under()` path-confinement and JS/TS-only substance heuristics for `tc_results[].test_file` and Stage 09 `journey_checks[].verified_by_test_file` (avoiding false rejections on native non-JS/TS UI tests); made `acceptance-audit` fail closed (`ACCEPTANCE_IV_MISSING`) when `independent-verification.json` is absent; replaced silent JSON parse swallows in `builtin_gates.py` and `ir_store.py` with explicit diagnostics (`TE_EV_PARSE`, `TE_IR_PARSE`, `BV_IR_PARSE`, `IV_BV_PARSE`, `IV_IR_PARSE`, `VISUAL_IR_PARSE`, `ACCEPTANCE_IR_PARSE`, `IR_DOMAIN_UNREADABLE`).
- **PR CI Parity (`cli/main.py`)** — Refactored `digoo ci-check` to reuse in-process `run_single_gate` checks (`independent-verification`, `test-evidence-integrity`, `ui-wiring`, `visual-advisory`, `backend-wiring`, `field-consistency-code`), eliminating drift against Stage 09 verification.
- **Table-Scoped SQL Column Check (`wiring.py`)** — Scoped `table.column` checks in `FieldConsistencyAnalyzer` to matching `CREATE`/`ALTER TABLE` blocks (falling back to full SQL text when DDL for the table is absent), preventing cross-table false passes.

### Changed

- **Workflow Spec, Rules & Skills** — Updated `workflow.spec.json` (`05-feature-spec` guidance clarifying `full` track, `09-independent-verify` real-env guidance and `footprint-delta.json` freeze, `10-acceptance` optional input), `rules_zh.md`, `rules_en.md`, and `independent-verifier/SKILL.md`.

## 4.5.0 — 2026-12-25

### Added

- **Stage 02 & Stage 05 Requirements Discovery Gate (`requirements_discovery`)** — Added `validate_requirements_discovery()` in `ir_store.py` requiring `status: "CONFIRMED"`, non-empty `summary`, and at least one real `questions_asked[]` Q&A pair (rejecting `TODO`/`TBD`/`PENDING` placeholders) in `.digoo/ir/domain.json` (Stage 02) and `.digoo/ir/changes/<change-id>.json` (Stage 05 `phase="requirements"`, keeping `micro` Stage 07 compatible). Supports `existing_materials[]` to review existing PRDs, domain docs, meeting notes, tickets, or legacy docs first before asking only about gaps, ambiguities, and conflicts.
- **Stage 02 & Stage 05 Similar-Product / Competitor Research Gate (`competitor_research`)** — Added `validate_competitor_research()` supporting `COMPLETED` (non-empty `summary` and `products[]` with `name`, verified `reference`, and `takeaways[]`, plus optional `strengths`/`gaps`/`feature_matrix[]`) and `NOT_APPLICABLE` (requiring explicit non-empty `reason` for internal/technical-only work).
- **Stage 03 Tech Stack Selection Alignment (`tech_stack_selection`)** — Added `validate_tech_stack_selection()` wired into the `architecture-baseline` gate (`docs/architecture/baseline-manifest.json`), requiring `status: "CONFIRMED"`, `summary`, `choices[]` (`layer`, `selection`, `rationale`), and `questions_asked[]`, with optional `existing_stack[]` (inspect repo manifests and `toolchain-report.md` first) and `alternatives_considered[]`.
- **Stage 03 / Stage 07 External Interface Materials Confirmation (`external_interfaces_review`)** — Added `validate_external_interfaces_review()` and `load_baseline_manifest()`: Stage 03 requires `CONFIRMED` (`summary`, `materials[]`, `questions_asked[]`), `NONE` (`reason`), or `DEFERRED_TO_STAGE_07` (`reason`). When Stage 03 defers confirmation or a Change declares `external_interfaces[]`, Stage 07 strictly requires `CONFIRMED` or `NONE` (blocking further deferral).
- **Preflight Warnings, Markdown Views & Handoff Transparency** — Added `preflight_warning` injections in `context.py` for Stages 02, 03, 05, and 07 (when deferred or external interfaces exist); rendered `## Requirements Discovery`, `## Competitor Research`, and `## External Interfaces` materials tables in `requirements.md`, `proposal.md`, and `design.md`; updated `handoff.py` to summarize discovery/research, tech stack choices, and external interface reviews in Stage 02/03/05/07 handoff reports; scaffolded starter `requirements_discovery` and `competitor_research` skeletons in `scaffold_sample_change_ir()`.
- **Tests** — Added `tests/test_requirements_discovery_and_research.py` and updated `tests/conftest.py`, `tests/test_stage_hardening.py`, `tests/test_state_and_dag.py`, and `tests/test_governance_and_p0_gates.py` (`51 passed`, `25` registered gates, `io_closure: OK`).

### Changed

- **Workflow Spec, Skills & Bilingual Rules** — Updated `workflow.spec.json` (`02-requirements`, `03-architecture`, `05-feature-spec`, `07-detailed-design` external inputs and guidance), `architect-analyst/SKILL.md`, `rules_zh.md`, and `rules_en.md` to enforce checking existing materials/stacks/interface docs first, communicating undecided items with the user, and benchmarking similar products.

## 4.4.0 — 2026-12-25

### Added

- **Prototype Fidelity Closure (Stages 06 → 07 → 08 → 09)** — Required concrete `design_source.reference` (existing local path or external URI) via `digoo workflow set-design-source`; threaded `design_source`, `pages[]` (`prototype_ref`, `layout_regions`, `states`, `tokens_ref`), and `ui-audit.md` into Stages 07–09 context bundles and `design.md` `## UI Structure & Prototype Mapping`; made Stage 09 `visual-advisory` a strict blocking gate on `full` track requiring `visual-check.json` covering every `PAGE-00N` with zero unresolved drift (advisory on `standard`/`micro`).
- **User Journeys, Multi-API Orchestration & UX Deviation Governance** — Extended Change IR with `pages[].component_path`, `ui_actions[]` (`label`, `operation_sequence[]`, `pre_state`, `post_state`, `navigates_to`), first-class `user_journeys[]` (`JRN-xxx`), and `ux_deviations[]` (`UXD-xxx`); added Stage 07 `journey-reachability` gate detecting unreachable precondition states (`IR_ACTION_UNREACHABLE_STATE`), page disconnects/nav conflicts, orchestration gaps, click budget overruns, unapproved UX splits (`IR_UX_DEVIATION_UNAPPROVED`), and journeys lacking positive `component`/`e2e` tests (`IR_JOURNEY_NO_POSITIVE_UI_TEST`); rendered `## User Journeys`, `## UX Deviations`, and `## User Journeys Traceability` in `design.md` and `traceability.md`.
- **Layered Test Execution & Tamper-Proof Engine Receipts** — Extended `quality-gates.json` / `verify.py` to execute `component_test_cmd`, `e2e_cmd`, and `smoke_cmd` (`smoke_mode: health-only | journey`), parse Vitest JSON / Playwright JSON (including `attachments[]`) / JUnit XML with zero added dependencies, enforce frontend behavior test commands on `full`/`standard` UI Changes (`QG_FRONTEND_BEHAVIOR_CMD_MISSING`), and emit `diff_sha256`-pinned receipts (`test-execution-receipt.json` in Stage 08, `independent-test-receipt.json` in Stage 09).
- **Anti-Substitution Gate & Stage 09 Journey Walkthrough** — Added `test-evidence-integrity` gate (Stages 08 & 09) blocking static/unit substitution for `component`/`e2e` (`TC_STATIC_SUBSTITUTION_FORBIDDEN`), hollow utils tests masquerading as component tests (`TC_COMPONENT_TEST_HOLLOW`), hollow E2E tests (`TC_E2E_TEST_HOLLOW`), receipt mismatches/drift, and missing `smoke_evidence` for critical journeys; bound `quality-tests` to Stage 09 and required `journey_checks[]` (`reachability_trace`, real `verified_by_test_file`, `PASS`) for frontend UI Changes.
- **Component-Scoped UI Wiring & Unreachable-After-Nav Detection** — Upgraded `UIWiringAnalyzer` with `component_path` + 1-hop import scoping, template event binding check (`UI_HANDLER_UNBOUND_IN_TEMPLATE`), ordered `operation_sequence[]` call-site verification (`UI_ORCHESTRATION_STEP_MISSING`, `UI_ORCHESTRATION_ORDER_MISMATCH`), and `v-if` + immediate `router.push`/navigation dead-control detection (`UI_UNREACHABLE_AFTER_NAV`).
- **Pluggable AST Backend (`[ast]` optional extra)** — Added `src/digoo/analyzers/ast_backend.py` supporting optional `tree-sitter` + `tree-sitter-javascript` / `tree-sitter-typescript` CST parsing with deterministic pure-stdlib fallback (string/template-literal aware call scanning), updated `pyproject.toml` `[ast]` extra, and surfaced AST backend & grammar status in `digoo doctor`.
- **Browser Replay Evidence & Handoff Transparency** — Extended `visual-check.json` with `interactive_checks[]` validation (`browser_replay_required: true`, checking ordered `network_calls[]`, `observed_dom_state`, `trace_path`/`screenshot_path` existence, and `verdict`); added cognitive bandwidth budgets (`max_pages`, `max_ui_actions`, `max_changed_files` + `FOOTPRINT_SCOPE_BLOAT`); upgraded `handoff.py` to auto-render `## UX Deviations`, `## User Journeys`, `## Test Level Breakdown` (with 0-test warning), and `## Browser Replay Verification`.
- **Tests** — Added `tests/test_ui_fidelity.py`, `tests/test_journey_and_behavior_gates.py`, and `tests/test_p2_ast_and_replay.py` (`45 passed`, `25` registered gates, `io_closure: OK`).

### Changed

- **Rules, Skills & CLI** — Updated `architect-analyst`, `builder`, `independent-verifier`, and `acceptor` skills plus bilingual rules (`rules_zh.md`, `rules_en.md`) to mandate vertical journey-sliced delivery, single-click orchestration over silent UX splitting, real `component`/`e2e` tests, Stage 09 independent test re-runs, and `interactive_checks[]`; updated `digoo ci-check` to enforce track page/action budgets.

## 4.3.0 — 2026-12-25

### Changed

- **Removed UI Mode Concept (`ui_policy.py`)** — Dropped `src/digoo/engine/ui_policy.py` and `UICapabilities`; Stage 06 and UI gates now resolve directly from Stage 05 `has_frontend_ui` / `target_platforms` declarations in Change IR.
- **Stage 05/07 Contract Freezing & Mutability Fix** — Marked Stage 05 `proposal.md` as `mutable_by_design: true` to survive Stage 07 re-renders, and froze Stage 07 Change IR, `design.md`, and `traceability.md` (removed `mutable_by_design: true`) so Builder cannot alter contracts during Stages 08–09. Stage 07 `api/openapi.json` is now `required: true` when `has_api` is true.
- **Stage 07/09 Gate Alignment** — Split `validate_ui_actions()` to verify `page_id` and OpenAPI `operationId` cross-references without duplicating `change-contract` errors; bound `field-consistency-code` (`when: has_api`) to Stage 09; removed `--skip-tests` from `finish-stage` and made `check stage --skip-tests` emit `WARN` (`QUALITY_TESTS_SKIPPED`) instead of `PASS`.
- **IR Views & Static Analyzers** — Rendered `## Flows` in `docs/product/requirements.md` and per-AC links in `traceability.md`; wired `static_waivers[]` and slice-scoped narrowing into `wiring.py`; upgraded `_parse_minimal_yaml()` in `openapi.py` to support block lists (`- item` and `- key: value`), quoted colons, and inline comments.
- **Rules, Skills & CI** — Clarified Stage 06 applies to the `full` track in bilingual rules/skills; strengthened `digoo ci-check` to validate `governance.json`, Change IR, self-review cross-checks, `diff_sha256`, and optional `--base-ref` footprint checks.

### Added

- **Explicit `has_api` Contract** — Added `change_has_api()` and fail-closed validation (`IR_CHANGE_API_UNDECLARED`, `IR_OPENAPI_MISSING`, `IR_CHANGE_API_MISMATCH`, `OPENAPI_MISSING`) preventing silent skips of backend/OpenAPI gates.
- **Tamper-Proof Stage 08 → 09 Diff Pinning** — Added `digoo workflow diff-snapshot` and MCP `digoo_diff_snapshot`, recorded `base_commit` on Change lanes to catch committed branch/worktree diffs via `base_ref`, required `diff_sha256` on code changes (`BV_DIFF_HASH_MISSING`), verified live `diff_sha256` in Stage 09 (`IV_DIFF_HASH_DRIFT`), and required `test_runs` on `full`/`standard` tracks (`IV_TEST_RUNS_MISSING`).
- **Baseline Freeze & `UNDER_AMENDMENT` Write-Back Lifecycle** — Stage 03 approval auto-freezes the baseline (`freeze_baseline()` is idempotent); added `digoo workflow amend-baseline --action start|finish` with full IR/architecture re-validation before re-freezing.
- **Controlled Roadmap Append & Deferred Transition** — Added `digoo workflow append-roadmap` (cycle/duplicate-checked atomic append without reopening Stage 04) and `digoo workflow transition` for stages approved with `--no-transition` (`next-step` reports `AWAITING_TRANSITION`).
- **Opt-In Low-Risk Policy** — Default `approval_policy` remains `"standard"` (human approval on every stage); optional `"auto-low-risk"` auto-approves only `risk_level: "low"`, non-independent stages.
- **Tests** — Added `tests/test_stage_hardening.py` covering all contract, freezing, pinning, baseline, YAML, waiver, and CI fixes (`34 passed`).

## 4.2.0 — 2026-12-24

### Changed

- **Auto-Derived Binary UI Routing (`design-first` | `no-ui`, zero manual UI-mode selection)** — Removed `requirements-direct`, `mixed`, `design-prototype-reuse`, `ui_platform_modes`, `digoo workflow set-ui-mode`, `start-change --ui-mode`, and Stage 03 `ui_mode == UNCONFIRMED` manual prompts/blockers.
- **Requirement-Driven Routing & Hard Validation** — Stage 05 (`validate_change_ir(phase="requirements")`) now enforces explicit frontend-page declaration via `has_frontend_ui` (boolean) and/or `target_platforms` (fail-closed on `IR_CHANGE_UI_UNDECLARED`, `IR_CHANGE_UI_MISMATCH`, `IR_CHANGE_UI_MODE_UNSUPPORTED`):
  - Changes involving frontend page development automatically route to `design-first` (entering Stage 06 with two-step `set-design-source` inquiry, hard behavioral UI gates, and Stage 09 advisory visual checks).
  - Backend/API/CLI/worker/SDK-only Changes automatically route to `no-ui` (auto-skipping Stage 06 at `05→07` and all UI gates).
- **IR, State, Migrator, Rules & Rendering Sync** — Updated `ui_policy.py`, `ir_store.py` (starter Change IR leaves `has_frontend_ui: null, target_platforms: []`; `roadmap.md` and `proposal.md` render auto-derived UI mode), `state_store.py`, `doctor.py`, `migrate.py`, `workflow.spec.json`, `architect-analyst` skill, bilingual rules (`rules_en.md`, `rules_zh.md`), `README.md`, and regression tests (`25 passed`).

## 4.1.0 — 2026-12-24

### Added

- **Stage 06 Two-Step Prototype Source Inquiry (`design-first` UI scope)** — For `design-first` and `mixed` Changes with `design-first` platforms (`ui_caps.has_visual_fidelity_checks`), Stage 06 now enforces confirming:
  1. Prototype source (`mode`: `user-provided` | `generated`).
  2. When `generated`, generator choice (`generator`: `mcp` with required `mcp_server`, or `html`).
- **New CLI Command**: `digoo workflow set-design-source --change-id <cid> --mode <user-provided|generated> [--generator <mcp|html> [--mcp-server <name>]] [--reference <ref>]`, persisting `design_source` in `.digoo/ir/changes/<change-id>.json` and emitting a `design_source_set` event.
- **Preflight Warning & Hard Gate**: `digoo context --stage 06` emits step-aware `preflight_warning` prompts until confirmed; `ui-design-audit` fails closed on missing/incomplete `design_source` (`DESIGN_SOURCE_MISSING`, `IR_DESIGN_SOURCE_MODE`, `IR_DESIGN_SOURCE_GENERATOR`, `IR_DESIGN_SOURCE_MCP`).
- **IR Validation & Rendering**: `validate_change_ir` validates optional `design_source` blocks and `digoo ir render` displays `**Design Source**` in `design.md`.
- **SSOT, Skill & Rules Sync**: Updated `workflow.spec.json` Stage 06 guidance, `architect-analyst` role skill, and bilingual rules (`rules_zh.md`, `rules_en.md`).

## 4.0.0 — 2026-12-24

Initial clean-slate **Digoo v4** release published on branch `v4` (Route B: standalone pure-Digoo engine with zero OpenSpec CLI dependency).

### Highlights

- **Single Declarative SSOT (`src/digoo/spec/data/workflow.spec.json`)** — Unified 10-stage workflow spec with 3 adaptive tracks (`full` / `standard` / `micro`), typed `InputSpec` / `ArtifactSpec` (`kind`, `when`, `tracks`, `alt_paths`, `external`/`init` sources), and track-aware `digoo spec validate` (`io_closure: "OK"`).
- **Canonical Structured IR (`.digoo/ir/*.json`)** — `domain.json` (flows, DOs, BRs, roles, optional `glossary` & `acceptance_policy`), `roadmap.json` (acyclic DAG), `governance.json` (starting from Stage 02: `open_questions`, `decisions`, `assumptions`, `lessons`, `constraints`, `code_layout`), and `changes/<id>.json` (`do_operations`, `shared_contract_impacts`, `external_interfaces`, `static_waivers`, `constraint_bindings`, `slice`, `ui_actions`, `field_mappings`, `test_cases`). `digoo ir render` derives Markdown views including `traceability.md`.
- **In-Process Concurrent Gate Registry (23 gates)** — Zero `runpy`, zero `sys.path.insert`, zero internal `subprocess` fanout, zero business-repo `scripts/` bypass. Includes Stage 08→09 `builder_identity` & `diff_sha256` pinning, `smoke_status` check, `footprint-delta.json` reviewer approval, non-blocking Stage 09 `visual-advisory`, and Stage 10 `## UI Acceptance` / `## Baseline Write-Back` cross-checks.
- **Pure-Stdlib MCP Server (`digoo mcp`) & Universal Write Guard** — JSON-RPC 2.0 stdio MCP (JSONL + `Content-Length`) with 8 typed tools including `digoo_write_artifact` and 4 live hook adapters (`claude-code`, `cursor`, `antigravity`, `generic`).
- **On-Demand 7-Agent Thin Plugins** — Zero duplicated plugin files committed in Git; synthesized on demand via `digoo plugin install --all [--lang en|zh]` with dynamic `{{version}}` injection and `.mcp.json` / hook configs.
- **5 Native UI Modes** — `design-first`, `design-prototype-reuse`, `requirements-direct`, `mixed`, `no-ui` with explicit Stage 03 confirmation.
- **Safe v3→v4 Migrator (`digoo migrate-from-v3`)** — Non-destructive backup-first migration from legacy `workflow-state.json` (Schema 2.0) or `workflow/state/*` (Schema 3.0) plus `code-layout.json` seeding.
- **CLI Additions** — `digoo doctor`, `digoo worktree`, `digoo spec overview|validate`, `digoo ir validate|query|render`.
