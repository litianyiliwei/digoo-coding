---
name: acceptance-audit
description: Conduct human acceptance walkthrough, sign off acceptance evidence, and after explicit approval archive OpenSpec and perform lazy write-back.
---

# Stage 10: Human Acceptance, Archive, and Baseline Write-Back

> **CLI prerequisite**: Requires the `digoo` CLI (`digoo version`). If `digoo` is not installed (`command not found`), stop and instruct the user to run `uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"`. Never bypass workflow gates by writing ad-hoc scripts.

## Role
Facilitate human acceptance in `## Acceptance Walkthrough` order using Stage 09's `PASS` evidence, obtain explicit user approval, and only then archive OpenSpec, perform lazy write-back, and close the lane.

## Hard Red Lines
- **Zero pre-approval global mutations**: Never run `approve`, `transition`, `openspec archive`, or mutate global registries/baseline docs before explicit user approval. Never pass `-y` directly to `openspec archive`.
- **Evidence-first (`verification-before-completion` + `baseline-impact-classification`)**: Require Stage 09 `verdict == "PASS"` on unchanged code and **HARD `PASS` `ui-wiring-check.json`** for all frontend UI Changes (`design-first`, `design-prototype-reuse`, `requirements-direct`, `mixed`). Stage 09 visual geometry/token checks (`figma-layout-check.json`, `advisory_ui_checks`) are **advisory reference notes only** and never block human sign-off (`side-by-side verification`, `prototype review`, `functional verification`, or `machine evidence sign-off`). Cite Stage 09/08 evidence without re-running static analysis a third time or saving screenshots.

## Execution Flow

### Phase 1: Pre-Approval Walkthrough & Gate
1. **Entry**: Run `digoo workflow check-entry --step 10-acceptance-audit --change-id <change-id>` and `digoo agent-context --stage 10 --change <change-id>`.
2. **Walkthrough & Sign-Off**: Render `design/evidence/acceptance.md` via `digoo gen acceptance <change-id> --owner "<user>" [--base-url <url>]`, walk through the running system in `## Acceptance Walkthrough` order, note any user-approved deviations, record `acceptance_verification` in `design/baseline-binding.json` (when active constraints exist), and classify any write-back via `baseline-impact-classification`.
3. **Stage-End Finalize & Stop**: Run `digoo workflow finish-stage --step 10-acceptance-audit --change-id <change-id> --summary "<summary>"` until exit 0, fill `## Reviewer Focus`, and **end the turn**.

### Phase 2: Post-Approval Closure & Lazy Write-Back (Only After Explicit User Approval)
4. **Lazy Write-Back**: Update `capabilities.csv`/`modules.csv` only under `strategy=module-packages`; append to `lessons.md`/`decisions.md`/`assumptions.md` only when reusable cross-feature updates occurred (else write `No global write-back needed` in `acceptance.md`); close approved baseline amendments if any.
5. **Approve, Transition & Archive**: Run `digoo workflow approve --step 10-acceptance-audit --change-id <change-id> --approver "<user>" --transition` and `digoo workflow archive-change --change-id <change-id>`.

## Input/Output/Handoff Contract
- **Inputs**: `digoo agent-context --stage 10 --change <change-id>`.
- **Outputs**: `design/evidence/acceptance.md`, lazy write-back to global registries/docs when applicable, OpenSpec archive results, and final approval/transition records.
- **Downstream Handoff**: Archived Change, updated main specs, and released implementation lease.
- **Review & Boundaries**: Never archive, mutate global registries, or run `approve`/`transition` before explicit user approval. Follow `AGENTS.md`.
