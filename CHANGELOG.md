# Changelog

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
