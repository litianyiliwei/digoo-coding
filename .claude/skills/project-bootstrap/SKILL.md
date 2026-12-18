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
3. **Unified Governance Initialization**: Stage 01 is identical across all UI strategies (UI strategy `ui_mode` is selected later in Stage 03 after requirements are clear). New projects use the single **unified governance** model (`governance_profile: "unified"` — behavioral-first, low-ceremony, with extra audit files opt-in).
4. **Author Outputs** (ask explicit user approval before modifying any existing `AGENTS.md` or repo config):
   - `AGENTS.md`: project-owned sections only; never edit inside `<!-- toolkit:begin -->` … `<!-- toolkit:end -->`.
   - `workflow-state.json`: initialized via `scripts/workflow.py` (never hand-edited).
   - `docs/project/toolchain-report.md` (from `templates/project-baseline/toolchain-report.md`): real versions/exit codes/blockers; `N/A + reason` for unused stacks.
   - `docs/architecture/baseline-status.md` (opt-in initial `DRAFT` register from `templates/project-baseline/baseline-status.md`).
5. **Stage-End Finalize**: Run `python scripts/workflow.py finish-stage --step 01-project-bootstrap --summary "<summary>"` (runs `check-stage.py --step 01` → `gen-stage-evidence.py` → `request-review` → `render-handoff.py`; pass `--require-superpowers` to `check-stage.py` if mandated) and fix any reported issues until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: User-provided project goal, repository location, and existing layout/config/`AGENTS.md`.
- **Outputs**: `AGENTS.md` (project-owned sections), `workflow-state.json`, `docs/project/toolchain-report.md` (opt-in: `docs/architecture/baseline-status.md`).
- **Downstream Handoff**: Initialized `workflow-state.json`, repo conventions, and toolchain report for Stage 02.
- **Review & Boundaries**:
  - Finalize via `workflow.py finish-stage --step 01-project-bootstrap --summary "<summary>"` (or manual `check-stage` → `gen-stage-evidence` → `request-review` → `render-handoff`), fill `## Reviewer Focus`, and end the turn. Advance via `workflow.py approve --step 01-project-bootstrap --approver "<user>" --transition` (or per `approval_policy`). Follow `AGENTS.md`.
