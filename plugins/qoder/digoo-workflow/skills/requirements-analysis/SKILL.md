---
name: requirements-analysis
description: Conduct project-level requirements business analysis, target-platform inventory, and product baseline authoring.
---

# Stage 02: Requirements Business Analysis

> **CLI prerequisite**: Requires the `digoo` CLI (`digoo version`). If `digoo` is not installed (`command not found`), stop and instruct the user to run `uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"`. Never bypass workflow gates by writing ad-hoc scripts.

## Role
Transform user goals, interviews, and optional reference research into a closed, verifiable project product baseline (`FLOW`/`NODE`/`DO`/`BR` + target platforms). **Stage 02 is identical across all UI strategies** — do not ask about UI design vs direct-code strategy here (Stage 03 decides `ui_mode`).

## Red Lines & On-Demand References
- **Built-in `brainstorming`**: clarify unclear goals, scope, roles, and edge cases first (`ASSUMED: <basis>` when unambiguous; compare ≥2 alternatives in `docs/product/decisions.md`; log open items in `docs/product/open-questions.md`).
- **Opt-in Research**: use the `competitor-research` skill and `internet-research` (real URLs + dates) into `docs/product/reference-research.md` when researching reference products; if the file is created it is validated strictly (never fabricate URLs or self-approve major deviations), and if omitted it is cleanly skipped.
- **Optional checklist**: pass `--checklist` to `digoo agent-context --stage 02` (or open `digoo doc show QUESTION-COVERAGE-CHECKLIST`) only when conducting full interview elicitation.

## Execution Flow
1. **Entry**: Run `digoo workflow check-entry --step 02-requirements-analysis` and `digoo agent-context --stage 02`.
2. **Author Product Baseline** (unified governance accepts consolidated default OR legacy split files seamlessly):
   - **Recommended consolidated layout (4 files from `digoo template list` / `digoo template show product/lite/<file>`)**: author `docs/product/BASELINE-BRIEF.md` (≤ 60 lines), `docs/product/requirements.md` (in-scope `## Target Platforms` using UI platforms `web|h5|mini-program|app|android|ios|harmonyos|desktop|pda` and/or non-UI platforms `api|backend|cli|service|worker|sdk`, `FLOW`/`NODE`, `BR`, glossary/decisions), `docs/product/domain-model.csv`, and `docs/product/open-questions.md`.
   - **Shared `DO` / `BR` skeleton rule (minimal, cross-`FLOW` only)**: record shared status values and cross-`FLOW` state transitions in `BR-xxx` (never leave Changes to guess meanings). When a `DO-xxx` in `domain-model.csv` / `data-objects.csv` has **≥2 `source_nodes`** (multi-writer) or is shared across `FLOW`s, list its irreducible skeleton fields in `key_attributes` (join key, discriminator/version such as `type`/`schemaVersion`, and shared status enum); leave optional display/extension fields to Stage 07.
   - **Opt-in audit / split artifacts**: `rd-matrix.csv`, `reference-research.md`, `BASELINE-INDEX.md` (`digoo gen baseline-index --write`), `change-sizing.md`, `id-conventions.md`, `acceptance-policy.md`, `role-permission-matrix.csv`, `decisions.md`, `assumptions.md`, and `lessons.md` are validated whenever present and cleanly skipped when absent.
3. **Stage-End Finalize**: Run `digoo workflow finish-stage --step 02-requirements-analysis --summary "<summary>"` (runs `digoo check stage --step 02` → `digoo gen stage-evidence` → `request-review` → `digoo gen handoff`) and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `digoo agent-context --stage 02` (user materials, open questions, matched IDs via `--extract-ids`).
- **Outputs**: Core `docs/product/*` artifacts (`requirements.md` + `domain-model.csv` + `BASELINE-BRIEF.md` + `open-questions.md`, or split equivalents; `rd-matrix.csv` and `reference-research.md` opt-in).
- **Downstream Handoff**: Approved product baseline (`FLOW`/`NODE`/`DO`/`BR`, target platforms, `BASELINE-BRIEF.md`) for Stage 03.
- **Review & Boundaries**:
  - Finalize via `digoo workflow finish-stage --step 02-requirements-analysis --summary "<summary>"`, fill `## Reviewer Focus`, and end the turn. Advance only after explicit user approval (`digoo workflow approve --step 02-requirements-analysis --approver "<user>" --transition`). Follow `AGENTS.md`.
