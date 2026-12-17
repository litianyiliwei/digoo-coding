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
1. **Entry**: Ensure `workflow.py start-change --change-id <change-id>` ran; run `workflow.py check-entry --step 05-feature-requirements --change-id <change-id>` and `agent-context.py --stage 05 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`. Scaffold via `bash scripts/new-change-assets.sh <change-id>` if absent.
2. **Author Change Requirements** (from `templates/change-assets/*`):
   - `proposal.md` (with `## Target Platforms` matching the roadmap row verbatim), `specs/<capability>/spec.md`, `design/user-stories.md` (including `## Data Object Operations & Events` CRUD/source/destination/event matrix and `## Acceptance Walkthrough`), and initial `tasks.md`.
   - `design/baseline-impact.md` (compact card allowed in `lite` for routine `CHANGE_ONLY` + `COMPATIBLE`) and `design/baseline-binding.json` via `baseline-governance.py init-binding --change-id <change-id>`. Update `capabilities.csv`/`modules.csv` only under `strategy=module-packages`.
3. **Stage-End Gate**: Run `python scripts/check-stage.py --step 05 --change-id <change-id>` and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 05 --change <change-id>` (plus `--extract-ids` for matched baseline rows).
- **Outputs**: `proposal.md`, `specs/<capability>/spec.md`, `tasks.md`, `design/user-stories.md`, `design/baseline-impact.md`, `design/baseline-binding.json`, and conditional `capabilities.csv`/`modules.csv`/`proposal-roadmap.md` amendment.
- **Downstream Handoff**: Approved proposal, delta specs, US/ACs with target platforms, and baseline binding for Stage 06.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 05-feature-requirements --change-id <change-id>`), run `workflow.py request-review`, render handoff (`render-handoff.py`), fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval. Follow `AGENTS.md`.
