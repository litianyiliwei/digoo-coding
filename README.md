# Digoo v4 · Clean-Slate AI R&D Workflow Governance Engine

Digoo v4 is a ground-up, **standalone** zero-dependency Python 3.10+ redesign of the Digoo AI R&D workflow toolkit. It uses `changes/<change-id>/` and `api/openapi.json` (also accepting `.yaml`/`.yml`) and is built around 7 first-principles engineering decisions:

1. **Single Declarative SSOT (`src/digoo/spec/data/workflow.spec.json`)** — Stages, adaptive tracks, typed `InputSpec` / `ArtifactSpec` (`required` / `volatile` / `mutable_by_design` / `kind` / `when` / `tracks`), external inputs, and declarative gate bindings live in one file, enforced by track-aware `digoo spec validate` (`io_closure: "OK"`).
2. **Canonical Structured IR + Rendered Markdown Views (`.digoo/ir/*.json`)** — Machines validate & slice typed JSON IR (`domain.json` with optional `glossary`/`acceptance_policy`, `roadmap.json`, `governance.json` starting from Stage 02 for `open_questions`/`decisions`/`assumptions`/`lessons`/`constraints`/`code_layout`, and `changes/<id>.json`); `digoo ir render` deterministically derives `requirements.md`, `roadmap.md`, `governance.md`, `proposal.md`, `design.md`, and `traceability.md`.
3. **Pure Library Kernel + In-Process Concurrent Gate Registry** — Zero `runpy`, zero `sys.path.insert`, zero internal `subprocess` fanout, zero module-level global `ROOT`, and zero untrusted fallback to business-repo `scripts/`.
   - Includes **Stage 08 → 09 tamper-proof pinning** (`builder_identity`, `diff_sha256`, `test_runs`, `footprint-delta.json` / `static-waivers.json` reviewer approval, optional `smoke_status`), **Stage 09 `visual-advisory` (strict blocking on `full` track, advisory on `standard`/`micro`)**, and **Stage 10 `## UI Acceptance` / `## Baseline Write-Back` cross-checks**.
   - `governance.json` unifies frozen constraints, `code_layout` roots, ADR `decisions`, `open_questions`, `assumptions`, and `lessons` (auto-injected into `digoo context`).
4. **Pure-Stdlib MCP Server (`digoo mcp`) + Universal Stage Guard** — Exposes typed JSON-RPC 2.0 stdio tools including `digoo_write_artifact` (runs stage-boundary checks before writing a byte), giving every MCP-capable agent identical hard guardrails alongside multi-agent hook adapters (`claude-code`, `cursor`, `antigravity`, `generic`).
5. **Native Per-Lane Split-State + Append-Only Event Log (Schema 4.0)** — `.digoo/state/project.json`, `.digoo/state/changes/<id>.json`, and `.digoo/events/<scope>.jsonl` with atomic dirty-only writes for conflict-free parallel Changes and `digoo worktree`.
6. **Adaptive Workflow Tracks & Stage 06 Frontend UI Check** — Choose `full` (10 stages), `standard` (5 change stages), or `micro` (3 change stages) with no UI-mode concept: Stage 05 requirements explicitly declare whether a Change involves frontend page development (`has_frontend_ui: true|false` and `target_platforms`); Stage 06 executes (prototype-source inquiry + UI consistency audit) when frontend pages are involved, and otherwise completes/skips directly to Stage 07.
7. **On-Demand 7-Agent Thin Plugins (Zero Git Duplication)** — 8 focused stage-aligned role skills + lean single-source bilingual rules (`{{version}}` dynamically injected from `VERSION`). Plugins are synthesized on demand by `digoo plugin install --all [--lang en|zh]` with `.mcp.json` and hook configs.

## Quick Start

```bash
# Run directly from source (no build/install required):
PYTHONPATH=src python -m digoo version
PYTHONPATH=src python -m digoo spec validate
PYTHONPATH=src python -m digoo doctor

# Initialize a project (full | standard | micro):
digoo init --project . --track full --lang zh

# Or safely migrate an existing Digoo v3 project (non-destructive backup + --dry-run):
digoo migrate-from-v3 --root . --dry-run

# Install user-scope thin plugins (+ MCP config) for all 7 agents:
digoo plugin install --all --lang zh

# Start pure-stdlib stdio MCP server:
digoo mcp --root .
```

## Verification

```bash
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python -m digoo spec validate
```
