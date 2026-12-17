---
name: project-bootstrap
description: Initialize a project repository's workflow state, AGENTS.md project sections, toolchain report, and initial baseline status.
---

# Stage 01: Project Bootstrap and Toolchain Check

## Role
Inventory the repository and local toolchain, then initialize project-level governance files so Stage 02 can begin cleanly.

## Execution Flow
1. **Entry**: Run `python scripts/workflow.py check-entry --step 01-project-bootstrap` and `python scripts/agent-context.py --stage 01`.
2. **Inventory**: Inspect repo layout, git state, installed CLIs (`python`, `node`/`npm`/`pnpm`, `git`, `openspec`, headless browser, runtimes), optional external Superpowers availability, and existing `AGENTS.md`.
3. **Confirm Governance Profile** (`lite` vs `standard`):
   - Default for new projects is `lite` (consolidated Stage 02/03 baselines and lean ceremony while keeping all UI HTML-SSOT fidelity, wiring, testing, and unified Stage 09 independent review gates HARD).
   - Confirm with the user whether to keep `lite` (recommended) or switch to `standard` (full split baselines, full constraint registry, and full traceability/interface-catalog ceremony). Record any explicit choice via `python scripts/workflow.py set-governance-profile --profile <lite|standard> --reason "<reason>" --by "<user>"` (Stage 03 freezes the same profile into `docs/architecture/baseline-manifest.json`).
4. **Author Outputs** (ask explicit user approval before modifying any existing `AGENTS.md` or repo config):
   - `AGENTS.md`: project-owned sections only; never edit inside `<!-- toolkit:begin -->` … `<!-- toolkit:end -->`.
   - `workflow-state.json`: initialized via `scripts/workflow.py` (never hand-edited).
   - `docs/project/toolchain-report.md` (from `templates/project-baseline/toolchain-report.md`): real versions/exit codes/blockers; `N/A + reason` for unused stacks.
   - `docs/architecture/baseline-status.md` (from `templates/project-baseline/baseline-status.md`): initial `DRAFT` register.
5. **Stage-End Gate**: Run `python scripts/check-stage.py --step 01` (pass `--require-superpowers` only if mandated) and fix any reported issues until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: User-provided project goal, repository location, and existing layout/config/`AGENTS.md`.
- **Outputs**: `AGENTS.md` (project-owned sections), `workflow-state.json`, `docs/project/toolchain-report.md`, `docs/architecture/baseline-status.md`.
- **Downstream Handoff**: Initialized `workflow-state.json`, repo conventions, and toolchain report for Stage 02.
- **Review & Boundaries**:
  - Generate `workflow/evidence/project/01-project-bootstrap.json` (`gen-stage-evidence.py`), run `workflow.py request-review`, render handoff (`render-handoff.py`), and end the turn. Advance per `approval_policy`. Follow `AGENTS.md`.
