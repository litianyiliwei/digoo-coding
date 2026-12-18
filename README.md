# Project · AI R&D Workflow Toolkit

> Language: English (main) | [简体中文](README-zh.md)

This repository is the source repository of the AI R&D workflow toolkit built for **OpenSpec + Superpowers + Figma MCP**. It splits product development into 10 gated stages, each backed by an independently loadable Skill, Prompt, templates, and deterministic check scripts. Business projects live in separate repositories that vendor a released version of this toolkit; this repository contains no project outputs, workflow state, or business code.

## Current Repository State

The toolkit repository is validated with:

```bash
bash scripts/ci-check.sh               # Full CI checks (package, regressions, manifest, layout)
python scripts/check-layout.py --mode toolkit  # Stricter toolkit-only layout check
```

Project workflow commands (`scripts/workflow.py`, `scripts/next-step.py`, `openspec list`) and the workflow state (`workflow-state.json`) live in each business project repository, not here. The v2 state tracks one project lane plus one lane per active Change; to continue a project's process there, tell the agent “next step / continue / keep going”; it loads the `workflow-orchestrator` Skill and derives each runnable lane's next stage from the project's `workflow-state.json` and artifacts.

## Stage Overview

All key outputs below are produced inside a business project repository; the paths are relative to that repository.

| Stage | Skill | Prompt | Key Outputs |
|---|---|---|---|
| 01 Project bootstrap & toolchain check | `project-bootstrap` | `prompts/01-project-bootstrap.md` | `AGENTS.md`, `workflow-state.json`, `docs/architecture/baseline-status.md`, `docs/project/toolchain-report.md` |
| 02 Requirements analysis | `requirements-analysis` | `prompts/02-requirements-analysis.md` | `docs/product/` requirements, workflow node tables, data objects, RD matrix, business rules, glossary, acceptance policy, reference research with same-category products and user-confirmed deviations |
| 03 Project architecture baseline | `project-architecture-baseline` | `prompts/03-project-architecture-baseline.md` | `docs/architecture/` baseline, ADRs, baseline manifest (`ui_mode`: `design-first` / `requirements-direct` / `mixed` / `no-ui`, unified governance) and constraint registry (frozen), `code-layout.json` (module strategy) |
| 04 Proposal planning & roadmap | `proposal-planning` | `prompts/04-proposal-planning.md` | `docs/product/proposal-roadmap.md` (milestone-aligned proposals + optional per-Change `UI Mode`), `docs/product/capabilities.csv`, `docs/product/modules.csv` |
| 05 Feature requirements | `feature-requirements` | `prompts/05-feature-requirements.md` | `openspec/changes/<change-id>/` proposal, specs, design, tasks, user stories (up to 30 ACs/Change), baseline impact and binding |
| 06 UI/prototype design & requirements consistency review (conditional) | `figma-design-review` | `prompts/06-figma-design-review.md` | Required only for visual-design scope (`design-first` or `mixed` visual platforms); skipped with `--mode requirements-direct` or `--mode no-ui` otherwise; outputs lightweight `design/figma-audit.md` (`PAGE-###` index + Requirements Coverage), `design/evidence/ui-review.md` (6-dimension Requirements-UI Consistency Check for user review), design artifacts from the design Skill, and optional `figma-layout.csv` |
| 07 Detailed design | `detailed-design` | `prompts/07-detailed-design.md` | Five sections of `openspec/changes/<change-id>/design.md`, `.../design/test-cases.csv`, `.../design/ui-actions.csv` (button/dropdown/select/icon navigation or API mapping), OpenAPI, API→IO mapping, `.../traceability.csv` |
| 08 Implementation & code review | `implementation-orchestrator` | `prompts/08-implementation-orchestrator.md` | Source code, tests, `.../design/evidence/code-review.md`, `figma-layout-check.json` |
| 09 Independent verification | `independent-verifier` | `prompts/09-independent-verification.md` | `.../design/evidence/independent-verification-report.md` and `.json` |
| 10 Acceptance audit & archive | `acceptance-audit` | `prompts/10-acceptance-audit.md` | `.../design/evidence/acceptance.md`, acceptance records, OpenSpec archive, baseline write-back |

The stage DAG has a single authoritative definition in `process/WORKFLOW-STAGES.json`; each stage's input/output/handoff contract lives in `process/STEP-ARTIFACT-CONTRACTS.md` and `.json`.

The module model is optional and strategy-driven: `docs/architecture/code-layout.json` selects `module-packages` (new projects default), `footprint`, or `none`. Under `module-packages`, Stage 03 records the layout, Stage 04 creates the capability/module registries, Stage 07's `### Implementation Slice` is the 07→08 hard gate (`check-design-sections.py --slice-only`), and Stage 08's footprint is the 08→09 hard gate (`check-change-footprint.py --verify`); Stage 10 writes the registries back. With `strategy=none` both gates skip with an explicit marker.

## Directory Structure

| Path | Purpose |
|---|---|
| `.claude/skills/` | 11 project workflow Skills (10 stages plus `workflow-orchestrator`) and local method Skills (`competitor-research`, `opensource-reference-research`, `existing-code-impact-analysis`, `baseline-impact-classification`); OpenSpec helper Skills are generated by the OpenSpec CLI inside project repositories |
| `prompts/` | Stage Prompts, one per Skill; `prompts/00-next-step.md` is the entry point |
| `scripts/` | Check and utility scripts for structure, traceability, OpenAPI, tests, baseline governance, and the workflow state machine |
| `templates/` | Templates for project baselines, Change auxiliary artifacts, workflow evidence, and handoff reports |
| `process/` | Process specifications (`PROCESS-MAP.md`, `TEMPLATE-POLICY.md`, `BASELINE-FEATURE-INTERACTION.md`, stage contracts, template matrix) and toolkit design documents |
| `VERSION`, `process/TOOLKIT-MANIFEST.json` | Release version and the generated registry of the vendored set (paths, hashes, install targets) |
| `AGENTS.md` | Toolkit development conventions (repository layout, checks, release process, agent boundaries) |

A business project repository additionally contains `docs/product|architecture|adr|project`, `openspec/`, `design/`, `workflow/`, `workflow-state.json`, and the business code. The toolkit repository never stores those.

## Quick Start

If `python3` is unavailable on Windows, use `python` instead; the `.sh` scripts detect both automatically.

```bash
bash scripts/ci-check.sh               # Full CI checks (package, regressions, manifest, layout)
python scripts/check-layout.py --mode toolkit  # Stricter toolkit-only layout check
```

Stage gates (`check-entry --step <id>`, `workflow.py request-review`, `approve`, `transition`) run inside a business project repository: before entering a stage run `check-entry` (a non-zero exit code means execution is forbidden); after finishing a stage run the checks, record evidence, and run `request-review`; end the turn and wait for the user's explicit approval of the pending stage (any unambiguous wording counts), then run `approve` and `transition`.

## Core Rules

The rules below govern work inside a business project repository; the toolkit repository itself follows only the layout, check, and release rules in [AGENTS.md](AGENTS.md).

1. **Artifacts on disk**: every stage writes its outputs to the contract-specified paths, never to chat only; each stage ends with a handoff report based on `templates/workflow/step-handoff-report.md`.
2. **State discipline**: `workflow-state.json` records only stages whose gates have passed and approvals are complete; drafts are never marked complete.
3. **Template governance**: formal outputs follow `process/TEMPLATE-POLICY.md` and `process/OUTPUT-TEMPLATE-MATRIX.csv`. Unknown values are written as `PENDING` with an owner and blocking condition; non-applicable items are written as `N/A` with a reason; template fields are never removed.
4. **Baseline first**: before starting a feature Change, the frozen baseline must be read and `design/baseline-impact.md` and `design/baseline-binding.json` produced; frozen baselines are never edited directly during implementation.
5. **UI strategies & evidence**: Stage 01/02 are UI-strategy-agnostic; Stage 03 selects `ui_mode` (`design-first`, `requirements-direct`, `mixed`, or `no-ui`, with optional per-Change overrides in Stage 04/05/06). Design-file internal structure belongs to the design software/Skill; Stage 06 checks only the lightweight `PAGE-###` index, bidirectional `Requirements Coverage`, and mandatory **6-dimension Requirements-UI Consistency Check** surfaced in `render-handoff.py` for user review. Under unified governance, **behavioral UI gates** (`design/ui-actions.csv`, `check-ui-actions.py --strict`, `check-ui-wiring.py`, `test-cases.csv` page coverage, and Stage 10 `## UI acceptance`) remain mandatory for **every** frontend UI strategy (`design-first`, `requirements-direct`, `mixed`), whereas **visual pixel/token checks** (`check-figma-layout.py`, `check-design-tokens.py`, optional `figma-layout.csv`) run in **Stage 09 as non-blocking advisory checks** (`advisory_ui_checks`) and never block Stage 09/10 sign-off. Screenshots are never used as evidence anywhere in the process.
6. **OpenSpec**: the standard artifacts are `proposal.md`, `specs/<capability>/spec.md`, `design.md`, and `tasks.md`; `tasks.md` must use `- [ ]` / `- [x]`; archiving requires explicit human approval.
7. **Agent boundaries**: no automatic dependency installation, commits, CI changes, archiving, or releases, and no approving unresolved rules on behalf of business, design, or architecture owners.

## Further Reading

> Process documents are maintained bilingually, with a language switcher at the top of each document. English is the main language and uses the canonical filenames; Chinese translations use the same path with `-zh.md`. `scripts/README.md` is the English version and links to its Chinese counterpart.

- [AGENTS.md](AGENTS.md) — repository conventions and process entry points
- [process/PROCESS-MAP.md](process/PROCESS-MAP.md) — overview of stages and artifacts
- [process/STAGE-IO-OVERVIEW.md](process/STAGE-IO-OVERVIEW.md) — per-stage input/output overview (generated from the contracts)
- [process/P0-RUNTIME-GOVERNANCE.md](process/P0-RUNTIME-GOVERNANCE.md) — state machine, gates, handoff manifests, and independent verification
- [process/BASELINE-FEATURE-INTERACTION.md](process/BASELINE-FEATURE-INTERACTION.md) — two-way governance between project baselines and feature Changes
- [process/TEMPLATE-POLICY.md](process/TEMPLATE-POLICY.md) — output template governance
- [process/STEP-ARTIFACT-CONTRACTS.md](process/STEP-ARTIFACT-CONTRACTS.md) — stage handoff contracts (authoritative list)
- [process/TOOLKIT-UPGRADE.md](process/TOOLKIT-UPGRADE.md) — adopting the toolkit into a project repository and upgrading it
- [process/TOOLKIT-CHANGELOG.md](process/TOOLKIT-CHANGELOG.md) — release notes
- [process/QUESTION-COVERAGE-CHECKLIST.md](process/QUESTION-COVERAGE-CHECKLIST.md) — recommended per-stage elicitation checklist for 02/03/05/07 (optional evidence block; not a hard gate)
- [scripts/README.md](scripts/README.md) — check script reference

> Note: This README is the English main document. [README-zh.md](README-zh.md) is the Simplified Chinese version; both are maintained together, and the Chinese file follows this file when they diverge.

## License

Copyright (c) 2026 litianyiliwei. This project is licensed under the [MIT License](LICENSE).
