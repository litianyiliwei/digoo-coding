# Digoo Workflow · AI R&D Workflow Toolkit (v3)

> Language: English (main) | [简体中文](README-zh.md)

This repository is the source repository of **Digoo Workflow (`digoo-workflow`)**, a pure-Python stdlib CLI and multi-agent thin-plugin toolkit built for **OpenSpec + Superpowers + HTML/Figma UI Design**. It splits product development into 10 gated stages backed by deterministic Python checks, packaged templates/contracts, and thin plugins for **7 AI coding agents**: **Antigravity**, **Claude Code**, **Cursor**, **Qoder**, **Codex**, **WorkBuddy**, and **Trae**.

Business projects do **not** vendor toolkit scripts or templates. Developers install the `digoo` CLI and agent plugins once, run `digoo init` in each project repository, and execute all checks via `digoo`.

## Installation & Quick Start (Business Projects)

### 1. Install the `digoo` CLI (Phase 1 — GitHub)

```bash
uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"
digoo version
```

### 2. Install Thin Plugins for Your AI Coding Agents

```bash
# Install for all 7 supported agents (English or Chinese):
digoo plugin install --all --lang en
# Or Chinese:
digoo plugin install --all --lang zh
# Or install for a single agent:
digoo plugin install --targets claude-code --lang en
```

Supported agents: `antigravity`, `claude-code`, `cursor`, `qoder`, `codex`, `workbuddy`, `trae`.

### 3. Initialize a Project Repository (or Migrate from v2)

```bash
# New project:
digoo init --project . --lang en

# Existing v2 vendored project:
digoo migrate-from-vendor --root .
```

### 4. Run in CI (Zero Vendoring)

```bash
uvx --from "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0" digoo ci-check
```

## Stage Overview

All key outputs below are produced inside a business project repository; paths are relative to that repository. Tell your agent "next step / continue" to invoke `workflow-orchestrator` and advance runnable lanes via `digoo next-step` and `digoo workflow`.

| Stage | Skill | Key Outputs |
|---|---|---|
| 01 Project bootstrap & toolchain check | `project-bootstrap` | `AGENTS.md`, `workflow-state.json`, `docs/architecture/baseline-status.md`, `docs/project/toolchain-report.md` |
| 02 Requirements analysis | `requirements-analysis` | `docs/product/` requirements, workflow node tables, data objects, RD matrix, business rules, glossary, acceptance policy, reference research |
| 03 Project architecture baseline | `project-architecture-baseline` | `docs/architecture/` baseline, ADRs, baseline manifest (`ui_mode`: `design-first` / `requirements-direct` / `mixed` / `no-ui`, unified governance), constraint registry (frozen), `code-layout.json` |
| 04 Proposal planning & roadmap | `proposal-planning` | `docs/product/proposal-roadmap.md` (milestone-aligned proposals + optional per-Change `UI Mode`), `docs/product/capabilities.csv`, `docs/product/modules.csv` |
| 05 Feature requirements | `feature-requirements` | `openspec/changes/<change-id>/` proposal, specs, design, tasks, user stories (up to 30 ACs/Change), baseline impact and binding |
| 06 UI/prototype design & requirements consistency review (conditional) | `figma-design-review` | Required only for visual-design scope (`design-first` or `mixed` visual platforms); skipped with `--mode requirements-direct` or `--mode no-ui` otherwise; outputs `design/figma-audit.md`, `design/evidence/ui-review.md` (6-dimension Requirements-UI Consistency Check), design artifacts, and optional `figma-layout.csv` |
| 07 Detailed design | `detailed-design` | Five sections of `openspec/changes/<change-id>/design.md`, `.../design/test-cases.csv`, `.../design/ui-actions.csv`, OpenAPI, `.../traceability.csv` |
| 08 Implementation & code review | `implementation-orchestrator` | Source code, tests, `.../design/evidence/code-review.md`, implementation diff & static/test evidence |
| 09 Independent verification | `independent-verifier` | `.../design/evidence/independent-verification-report.md` and `.json`, advisory UI checks |
| 10 Acceptance audit & archive | `acceptance-audit` | `.../design/evidence/acceptance.md`, acceptance records, OpenSpec archive, baseline write-back |

The stage DAG is defined in `src/digoo_workflow/assets/process/WORKFLOW-STAGES.json`; stage contracts live in `src/digoo_workflow/assets/process/STEP-ARTIFACT-CONTRACTS.json` and can be inspected from any project via `digoo doc show <NAME>` and `digoo template show <PATH>`.

## Toolkit Repository Layout & Verification

| Path | Purpose |
|---|---|
| `pyproject.toml` | Zero-dependency Python 3.10+ package definition exposing the `digoo` CLI |
| `src/digoo_workflow/` | CLI entrypoint, stage-boundary guard (`guard.py`), plugin builder/installer, v2 migration (`migrate.py`), 61 runtime scripts (`scripts/`), and packaged assets (`assets/process/`, `assets/templates/`) |
| `tests/` | v3 unit/integration test suite + 48 migrated regression tests under `tests/legacy/` |
| `plugins/`, `.claude-plugin/`, `.codex-plugin/` | Generated thin-plugin distributions for all 7 supported AI coding agents |
| `process/` | Release notes (`TOOLKIT-CHANGELOG.md`), adoption/upgrade guide (`TOOLKIT-UPGRADE*.md`), examples, and active `proposals/` |
| `VERSION`, `AGENTS.md` | Release version and toolkit development conventions |

Validate this toolkit repository with all four verification commands:

```bash
PYTHONPATH=src python -m pytest -q
PYTHONPATH=src python -m digoo_workflow check package
PYTHONPATH=src python -m digoo_workflow plugin build --check
PYTHONPATH=src python -m digoo_workflow check layout --mode toolkit
```

## Core Rules (Business Projects)

1. **Artifacts on disk**: every stage writes its outputs to the contract-specified paths, never to chat only; each stage ends with a handoff report (`digoo template show workflow/step-handoff-report.md`).
2. **State discipline**: `workflow-state.json` records only stages whose gates have passed and approvals are complete; drafts are never marked complete.
3. **Template governance**: formal outputs follow `digoo doc show TEMPLATE-POLICY` and `OUTPUT-TEMPLATE-MATRIX.csv`. Unknown values use `PENDING` with an owner and blocking condition; non-applicable items use `N/A` with a reason; template fields are never removed.
4. **Baseline first**: before starting a feature Change, read the frozen baseline and produce `design/baseline-impact.md` and `design/baseline-binding.json`; frozen baselines are never edited directly during implementation.
5. **UI strategies & evidence**: Stage 03 selects `ui_mode` (`design-first`, `requirements-direct`, `mixed`, or `no-ui`, with optional per-Change overrides). Under unified governance, behavioral UI gates (`ui-actions.csv`, `check-ui-actions`, `check-ui-wiring`, `test-cases.csv` page coverage, Stage 10 `## UI acceptance`) remain mandatory for every frontend UI strategy, whereas visual pixel/token checks run in Stage 09 as non-blocking advisory checks (`advisory_ui_checks`). Screenshots are never used as evidence.
6. **OpenSpec**: standard artifacts are `proposal.md`, `specs/<capability>/spec.md`, `design.md`, and `tasks.md` (`- [ ]` / `- [x]`); archiving requires explicit human approval.
7. **Agent boundaries**: no automatic dependency installation, commits, CI changes, archiving, or releases, and no approving unresolved rules on behalf of business, design, or architecture owners.

## Further Reading

- [AGENTS.md](AGENTS.md) — toolkit repository conventions and checks
- [process/TOOLKIT-UPGRADE.md](process/TOOLKIT-UPGRADE.md) — v3 adoption, plugin installation, CI integration, and v2 migration guide
- [process/TOOLKIT-CHANGELOG.md](process/TOOLKIT-CHANGELOG.md) — release notes
- Packaged process docs (inspectable via `digoo doc list` / `digoo doc show <NAME>`): `PROCESS-MAP`, `STAGE-IO-OVERVIEW`, `P0-RUNTIME-GOVERNANCE`, `BASELINE-FEATURE-INTERACTION`, `TEMPLATE-POLICY`, `STEP-ARTIFACT-CONTRACTS`, `QUESTION-COVERAGE-CHECKLIST`

> Note: This README is the English main document. [README-zh.md](README-zh.md) is the Simplified Chinese version; both are maintained together, and the Chinese file follows this file when they diverge.

## License

Copyright (c) 2026 litianyiliwei. This project is licensed under the [MIT License](LICENSE).
