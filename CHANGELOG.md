# Changelog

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
