---
name: feature-requirements
description: Author Change-scoped proposal, delta specs, user stories/ACs, initial tasks, and baseline impact/binding.
---

# Stage 05: Proposal-Level Requirements Analysis

> **CLI prerequisite**: Requires the `digoo` CLI (`digoo version`). If `digoo` is not installed (`command not found`), stop and instruct the user to run `uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"`. Never bypass workflow gates by writing ad-hoc scripts.

## Role
Define externally observable behavior, user stories, acceptance criteria, and baseline impact for a single Change. **Never** create `design.md` here (Stage 07 is its single writer).

## Red Lines & On-Demand References
- **Baseline impact**: load the `baseline-impact-classification` skill; never edit frozen baseline files directly.
- **Spec as behavior SSOT**: write normative behavior (`ADDED`/`MODIFIED`/`REMOVED`/`RENAMED` + `#### Scenario:`) in `specs/<capability>/spec.md`; keep `design/user-stories.md` reference-style (citing exact `- Scenario:` titles rather than duplicating spec prose).
- **Infer-first**: adopt unambiguous upstream behavior with `ASSUMED: <basis>`; ask only for genuine ambiguity or baseline conflicts. Pass `--checklist` to `digoo agent-context --stage 05 --change <change-id>` (or open `digoo doc show QUESTION-COVERAGE-CHECKLIST`) only when full elicitation is needed.

## Execution Flow
1. **Entry**: Ensure `digoo workflow start-change --change-id <change-id>` ran; run `digoo workflow check-entry --step 05-feature-requirements --change-id <change-id>` and `digoo agent-context --stage 05 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`. Scaffold via `digoo new-change-assets <change-id>` if absent (auto-honors `ui_mode`).
2. **Author Change Requirements** (from `digoo template list` / `digoo template show change-assets/<file>`):
   - `proposal.md` (with `## Target Platforms` matching the roadmap row verbatim, and optional `- UI mode:` override if differing from Stage 03), `specs/<capability>/spec.md`, `design/user-stories.md` (compact AC index table or `### AC-xxx` subsections citing spec `Scenario` titles; `- Slice position:` is optional; default AC budget ≤ 30; `## Data Object Operations & Events` accepts `-` in untouched cells; includes `## Acceptance Walkthrough`), and initial `tasks.md` (group milestone tasks into executable Stage 08 batches such as schema/backend → frontend → integration).
   - `design/baseline-impact.md` (compact `CHANGE_ONLY` + `COMPATIBLE` card allowed for routine Changes) and `design/baseline-binding.json` via `digoo baseline init-binding --change-id <change-id>` (auto-approved with `AUTO_NO_CONSTRAINTS` when zero active project constraints exist; frozen snapshot drift still enforced). Update `capabilities.csv`/`modules.csv` only under `strategy=module-packages`.
3. **Stage-End Finalize**: Run `digoo workflow finish-stage --step 05-feature-requirements --change-id <change-id> --summary "<summary>"` (runs `digoo check stage --step 05` → `digoo gen stage-evidence` → `request-review` → `digoo gen handoff`) and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `digoo agent-context --stage 05 --change <change-id>` (plus `--extract-ids` for matched baseline rows).
- **Outputs**: `proposal.md`, `specs/<capability>/spec.md`, `tasks.md`, `design/user-stories.md`, `design/baseline-impact.md`, `design/baseline-binding.json`, and opt-in `capabilities.csv`/`modules.csv`/`proposal-roadmap.md` amendment.
- **Downstream Handoff**: Approved proposal, delta specs, US/ACs with target platforms, and baseline binding (05→07 transition auto-skips Stage 06 when `ui_mode` requires no visual design).
- **Review & Boundaries**:
  - Finalize via `digoo workflow finish-stage --step 05-feature-requirements --change-id <change-id> --summary "<summary>"`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval (`digoo workflow approve --step 05-feature-requirements --change-id <change-id> --approver "<user>" --transition`). Follow `AGENTS.md`.
