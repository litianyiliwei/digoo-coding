---
name: feature-requirements
description: Author Change-scoped proposal, delta specs, user stories/ACs, initial tasks, and baseline impact/binding.
---

# Stage 05: Proposal-Level Requirements Analysis

## Role
Define externally observable behavior, user stories, acceptance criteria, and baseline impact for a single Change. Do **not** create `design.md` here (Stage 07 is its single writer).

## Required Methods & Guidance
- Load `.claude/skills/baseline-impact-classification/SKILL.md` (`baseline-impact-classification`).
- **Infer-first clarification**: adopt clear upstream behavior with `ASSUMED: <basis>`; trigger option comparison only for genuinely ambiguous scope, complex state machines, or baseline conflicts.
- Review the `05-*` checklist summary from `agent-context.py --stage 05 --change <change-id>` (pass `--checklist` or open `process/QUESTION-COVERAGE-CHECKLIST.md` only for full interview phrasing).

## Execution Flow
1. **Entry**: Ensure `workflow.py start-change --change-id <change-id>` ran, then run `workflow.py check-entry --step 05-feature-requirements --change-id <change-id>` and `agent-context.py --stage 05 --change <change-id> [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`. Scaffold Change assets via `bash scripts/new-change-assets.sh <change-id>` if absent.
2. **Proposal & Target Platforms**:
   - Author `openspec/changes/<change-id>/proposal.md` with `### New Capabilities` / `### Modified Capabilities` and `## Target Platforms` matching the roadmap row verbatim (add an approved `## Roadmap Amendments` row only for off-roadmap Changes).
3. **Delta Specs & User Stories / ACs (Single-Source Behavior)**:
   - Walk every touched `DO-xxx` for **CRUD** (Create / Read list & detail / Update / Delete or Void), **Source**, **Destination**, and **Key events / state transitions** (`05-T05-02`), recording the matrix in `design/user-stories.md` `## Data Object Operations & Events` (`AC-xxx` or `N/A + reason`).
   - Author `openspec/changes/<change-id>/specs/<capability>/spec.md` as the **normative behavior SSOT** (`ADDED`/`MODIFIED`/`REMOVED`/`RENAMED` Requirements + `#### Scenario:`).
   - Keep `openspec/changes/<change-id>/design/user-stories.md` concise and reference-style: declare `- Target platforms:`, US table, `## Data Object Operations & Events`, `### AC-xxx` (each citing `- Scenario: <exact spec Scenario title>` and `- Slice position: entry|behavior|result` without copying full spec prose), `## Acceptance Walkthrough`, and `## Slice Budget`.
   - Write initial `- [ ]` tasks in `openspec/changes/<change-id>/tasks.md`.
4. **Baseline Impact & Optional Registries**:
   - Classify baseline impact into `design/baseline-impact.md`: in `lite` profile for routine `CHANGE_ONLY` + `COMPATIBLE` Changes, a **compact card** (metadata header + `## 8. Conclusion and Gates`) is accepted instead of 7 empty tables; expand all 8 sections whenever `BASELINE_CHANGE_REQUIRED` or in `standard` profile.
   - Generate `design/baseline-binding.json` via `baseline-governance.py init-binding`.
   - Update `docs/product/capabilities.csv` and `modules.csv` only under `strategy=module-packages`.
5. **Stage-End Gates**:
   - `python scripts/check-requirements.py --change <change-id> --strict`
   - `openspec validate <change-id> --strict`
   - `python scripts/check-baseline-impact.py <change-id>` & `python scripts/baseline-governance.py check-change --change-id <change-id> --phase requirement`
   - Under `strategy=module-packages`: `check-capabilities.py` & `check-modules.py`; if roadmap amended: `check-roadmap.py --strict`
   - In `standard` profile: `check-method-evidence.py --step 05-feature-requirements --evidence workflow/evidence/<change-id>/05-feature-requirements.json`

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 05 --change <change-id>` (plus `--extract-ids` for matched baseline rows).
- **Outputs**: `proposal.md`, `specs/<capability>/spec.md`, `tasks.md`, `design/user-stories.md`, `design/baseline-impact.md`, `design/baseline-binding.json`, and conditional `capabilities.csv`/`modules.csv`/`proposal-roadmap.md` amendment.
- **Downstream Handoff**: Approved proposal, delta specs, US/ACs with target platforms, and baseline binding for Stage 06.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 05-feature-requirements --change-id <change-id>`), run `workflow.py request-review`, render handoff via `render-handoff.py --step 05-feature-requirements --change-id <change-id>`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval. Follow `AGENTS.md`.
