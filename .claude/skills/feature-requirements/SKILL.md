---
name: feature-requirements
description: Author Change-scoped proposal, delta specs, user stories/ACs, initial tasks, and baseline impact/binding.
---

# Stage 05: Proposal-Level Requirements Analysis

## Role
Define externally observable behavior, user stories, acceptance criteria, and baseline impact for a single Change. **Never** create `design.md` here (Stage 07 is its single writer).

## Red Lines & On-Demand References
- **Baseline impact**: load `.claude/skills/baseline-impact-classification/SKILL.md` (`baseline-impact-classification`); never edit frozen baseline files directly.
- **Spec as behavior SSOT**: write normative behavior (`ADDED`/`MODIFIED`/`REMOVED`/`RENAMED` + `#### Scenario:`) in `specs/<capability>/spec.md`; keep `design/user-stories.md` reference-style (citing exact `- Scenario:` titles rather than duplicating spec prose).
- **Infer-first**: adopt unambiguous upstream behavior with `ASSUMED: <basis>`; ask only for genuine ambiguity or baseline conflicts. Pass `--checklist` to `agent-context.py --stage 05 --change <change-id>` (or open `process/QUESTION-COVERAGE-CHECKLIST.md`) only when full elicitation is needed.

## Execution Flow
1. **Entry**: Ensure `workflow.py start-change --change-id <change-id>` ran; run `workflow.py check-entry --step 05-feature-requirements --change-id <change-id>` and `agent-context.py --stage 05 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`. Scaffold via `bash scripts/new-change-assets.sh <change-id>` if absent (auto-honors `ui_mode`).
2. **Author Change Requirements** (from `templates/change-assets/*`):
   - `proposal.md` (with `## Target Platforms` matching the roadmap row verbatim, and optional `- UI mode:` override if differing from Stage 03), `specs/<capability>/spec.md`, `design/user-stories.md` (compact AC index table or `### AC-xxx` subsections citing spec `Scenario` titles; `- Slice position:` is optional; default AC budget ≤ 30; `## Data Object Operations & Events` accepts `-` in untouched cells; includes `## Acceptance Walkthrough`), and initial `tasks.md` (group milestone tasks into executable Stage 08 batches such as schema/backend → frontend → integration).
   - `design/baseline-impact.md` (compact `CHANGE_ONLY` + `COMPATIBLE` card allowed for routine Changes) and `design/baseline-binding.json` via `baseline-governance.py init-binding --change-id <change-id>` (auto-approved with `AUTO_NO_CONSTRAINTS` when zero active project constraints exist; frozen snapshot drift still enforced). Update `capabilities.csv`/`modules.csv` only under `strategy=module-packages`.
3. **Stage-End Finalize**: Run `python scripts/workflow.py finish-stage --step 05-feature-requirements --change-id <change-id> --summary "<summary>"` (runs `check-stage.py --step 05` → `gen-stage-evidence.py` → `request-review` → `render-handoff.py`) and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 05 --change <change-id>` (plus `--extract-ids` for matched baseline rows).
- **Outputs**: `proposal.md`, `specs/<capability>/spec.md`, `tasks.md`, `design/user-stories.md`, `design/baseline-impact.md`, `design/baseline-binding.json`, and opt-in `capabilities.csv`/`modules.csv`/`proposal-roadmap.md` amendment.
- **Downstream Handoff**: Approved proposal, delta specs, US/ACs with target platforms, and baseline binding (05→07 transition auto-skips Stage 06 when `ui_mode` requires no visual design).
- **Review & Boundaries**:
  - Finalize via `workflow.py finish-stage --step 05-feature-requirements --change-id <change-id> --summary "<summary>"`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval (`workflow.py approve --step 05-feature-requirements --change-id <change-id> --approver "<user>" --transition`). Follow `AGENTS.md`.
