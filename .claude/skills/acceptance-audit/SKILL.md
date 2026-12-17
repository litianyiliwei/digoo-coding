---
name: acceptance-audit
description: Conduct human acceptance walkthrough, sign off acceptance evidence, and after explicit approval archive OpenSpec and perform lazy write-back.
---

# Stage 10: Human Acceptance, Archive, and Baseline Write-Back

## Role
Facilitate human acceptance in `## Acceptance Walkthrough` order using Stage 09's `PASS` evidence, obtain explicit user approval, and then complete OpenSpec archiving, lazy registry/baseline write-back, and lane closure.

## Required Methods
- Load `.claude/skills/baseline-impact-classification/SKILL.md` (`baseline-impact-classification`) and apply `verification-before-completion`.

## Execution Flow

### Phase 1: Pre-Approval Verification & Acceptance Evidence (No Global Mutations Yet)
1. **Entry**: Run `workflow.py check-entry --step 10-acceptance-audit --change-id <change-id>` and `agent-context.py --stage 10 --change <change-id>`.
2. **Verify Stage 09 Integrity**: Confirm `independent-verification.json` has `verdict == "PASS"` and unchanged revision. Never re-run static analysis a third time; cite Stage 09/08 evidence directly.
3. **Walkthrough & Sign-Off (`design/evidence/acceptance.md`, ≤ 120 lines)**:
   - Walk through the running system in `## Acceptance Walkthrough` order (`entry` → `behavior` → `result`) against ACs and DoD.
   - Reference `independent-verification.json` for passed ACs without copying raw logs. For UI Changes: in `lite` mode, PASS `independent-ui-wiring-check.json`/`ui-wiring-check.json` (or layout check when present) satisfies machine evidence sign-off; check differing/`UI-DERIVED` pages side-by-side; never save screenshots.
4. **Baseline Acceptance**: Record `acceptance_verification` in `design/baseline-binding.json` and classify any newly discovered baseline updates via `baseline-impact-classification`. Do **not** mutate global registries or run `openspec archive` before explicit user approval.
5. **Pre-Approval Gates**:
   - `python scripts/check-acceptance.py <change-id>`
   - `python scripts/baseline-governance.py check-change --change-id <change-id> --phase acceptance`
   - `openspec validate <change-id> --strict` & `python scripts/check-output-context.py --stage 10 --change <change-id>` (plus `check-method-evidence.py` in `standard` profile)
6. **Request Review & Stop**: Generate evidence (`gen-stage-evidence.py --step 10-acceptance-audit --change-id <change-id>`), run `workflow.py request-review`, render handoff via `render-handoff.py`, fill `## Reviewer Focus`, and **end the turn**.

### Phase 2: Post-Approval Closure, Lazy Write-Back, and Archive (Only After Explicit User Approval)
7. Run `python scripts/workflow.py approve --step 10-acceptance-audit --change-id <change-id> --approver "<user>" --approved-at <YYYY-MM-DD> --evidence <record>`.
8. **Lazy Write-Back**:
   - Under `strategy=module-packages`: update `docs/product/capabilities.csv` & `modules.csv` and verify with `check-capabilities.py --completed <change-id>` / `check-modules.py`. Under `footprint`/`none`, skip untouched registries.
   - Append to `docs/product/lessons.md`, `decisions.md`, or `assumptions.md` **only** when reusable cross-feature lessons, new global decisions, or assumption changes actually occurred (otherwise record `No global write-back needed` in `acceptance.md`).
   - Execute `baseline-governance.py open-amendment` / `close-amendment` only if a baseline amendment was approved.
9. **Close Lane & Archive**: Run `workflow.py transition --step 10-acceptance-audit --change-id <change-id> --evidence workflow/evidence/<change-id>/10-acceptance-audit.json` and `python scripts/workflow.py archive-change --change-id <change-id>` (never pass `-y` directly to `openspec archive`).

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 10 --change <change-id>`.
- **Outputs**: `design/evidence/acceptance.md`, lazy write-back to `capabilities.csv`/`modules.csv`/`lessons.md`/`decisions.md`/`assumptions.md` when applicable, OpenSpec archive results, and final approval/transition records.
- **Downstream Handoff**: Archived Change, updated main specs, and released implementation lease.
- **Review & Boundaries**: Never archive, mutate global registries, or run `approve`/`transition` before explicit user approval. Follow `AGENTS.md`.
