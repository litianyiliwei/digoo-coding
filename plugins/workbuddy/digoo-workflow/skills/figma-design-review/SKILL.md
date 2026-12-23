---
name: figma-design-review
description: Author and review HTML-first UI design documents (supporting User-provided HTML auto-normalization, AI-authored HTML, and multi-tool design MCPs such as Figma, Pencil, and MasterGo), optional target-framework code/assertions, and the UI design contract.
---

# Stage 06: UI / Prototype Design and Requirements-UI Consistency Review

> **CLI prerequisite**: Requires the `digoo` CLI (`digoo version`). If `digoo` is not installed (`command not found`), stop and instruct the user to run `uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"`. Never bypass workflow gates by writing ad-hoc scripts.

## Role
Establish the single-file frozen per-platform `PAGE-00N` index, bidirectional **Requirements Coverage** (`US/AC` ↔ `PAGE-00N`), and mandatory **6-dimension Requirements-UI Consistency Check** with explicit discrepancy reporting (`UI-DIFF-###`) inline in `design/figma-audit.md` (`- Review evidence: inline`, or separate `design/evidence/ui-review.md` if preferred) for **user review** on visual-design platforms (`design-first`, `design-prototype-reuse`, or the `design-first` platforms of `mixed`).
- **Design-file internal structure belongs to the design software / design Skill**: Stage 06 accepts ANY UI or prototype artifact (HTML, Figma, Pencil, MasterGo, Axure, prototype URL/file) and does **not** hard-audit HTML internal tags, `data-node-id`, CDN links, CSS token tables, MCP read logs, `figma-code/`, or `figma-layout.csv`.
- **`design/figma-layout.csv` is opt-in**: only author it if you want Stage 09's optional non-blocking DOM geometry report (`digoo check figma-layout`).

## Red Lines & Conditional Reference
- **External sources**: Load `references/design-sources.md` **only** when converting or normalizing external design-tool MCP / user HTML sources.
- **Confirm before reading external sources**: Confirm target design tool/file/frames with the user before calling MCP; if MCP is unavailable or unreadable, report `BLOCKED` and never fabricate nodes or prototypes. Never modify user original files in place.
- **Mandatory user review of consistency check**: Never hide Requirements-UI discrepancies. Documented discrepancies (`CONSISTENT_WITH_DIFFS` or `INCONSISTENT` with `UI-DIFF-###` entries) do not block passing once explicitly reviewed and approved by the user (`APPROVED` / `APPROVED_WITH_DIFFS`).
- **No screenshots**: Never save screenshots as contracts, assets, or gate evidence; never traverse `node_modules/`, `vendor/`, `dist/`, `.venv/`, or external CDN files.

## Execution Flow
1. **Conditional Skip (`no-ui` / `requirements-direct` / direct-only `mixed`)**:
   - Stage 05→07 `digoo workflow transition` **automatically skips Stage 06** when `ui_mode` requires no visual design (`no-ui`, `requirements-direct`, or direct-only `mixed`). If Stage 06 is active manually, run `digoo workflow skip-stage --step 06-figma-design-review --change-id <change-id> --mode <no-ui|requirements-direct> --reason "<reason>"` and end the turn. (Behavioral UI gates — `design/ui-actions.csv`, `digoo check ui-actions`, `digoo check ui-wiring`, and Stage 10 human UI acceptance — remain HARD in Stages 07–10 for all frontend UI modes.)
2. **Entry (when `design-first`, `design-prototype-reuse`, or cross-platform `mixed`)**: Run `digoo workflow check-entry --step 06-figma-design-review --change-id <change-id>` and `digoo agent-context --stage 06 --change <change-id>`. Read `- Target platforms:` (`design/user-stories.md`) and `Visual Conventions` (`docs/architecture/conventions.md` or `frontend-conventions.md`).
3. **Author Single-File UI / Prototype Handoff & Consistency Check** (from `digoo template show change-assets/design/figma-audit-lite.md`):
   - In **`design-prototype-reuse` mode**, record the reusable prototype code directory/reference in `design/figma-audit.md` (no fixed directory layout is enforced) so Stage 08 can reuse/migrate it directly instead of rewriting UI from scratch.
   - In **`mixed` mode**, cover **only `design-first` platforms** (e.g., `app`) here, and list direct platforms under `- Direct platforms: web` so back-office pages proceed directly from requirements in Stage 07.
   - Produce or link the UI/prototype artifacts using the project's chosen design tool/Skill (HTML, Figma, Pencil, MasterGo, Axure, or user-provided prototype).
   - Fill single-file `design/figma-audit.md`: `## Design Source and Selection`, `## PAGEs and Nodes` (frozen `PAGE-00N` ID + canonical `Platform` + design/prototype ref), `## Requirements Coverage` (every `US`/`AC` per `design-first` platform + every `PAGE` back-mapped), inline `## Requirements-UI Consistency Check` (all 6 dimensions: `Scope & Entry`, `Data & Fields`, `Actions & Flow`, `Business Rules & Boundaries`, `States & Exceptions`, `Platform & Role`), `## Discrepancies & Decisions` (`UI-DIFF-###`), and `## UI Review` (`- Review evidence: inline`; separate `design/evidence/ui-review.md` optional).
4. **Stage-End Finalize**: Run `digoo workflow finish-stage --step 06-figma-design-review --change-id <change-id> --summary "<summary>"` (runs `digoo check stage --step 06` → `digoo gen stage-evidence` → `request-review` → `digoo gen handoff`) and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `digoo agent-context --stage 06 --change <change-id>` (plus `--extract-ids` for matched baseline rows).
- **Outputs**: Single-file `design/figma-audit.md` (PAGE index, Requirements Coverage, inline 6-dimension consistency check & `UI-DIFF-###`, user sign-off), UI/prototype artifacts from the design Skill, and opt-in `design/evidence/ui-review.md` / `design/figma-layout.csv`.
- **Downstream Handoff**: Frozen per-platform `PAGE-00N` index and user-approved Requirements-UI consistency review for Stage 07.
- **Review & Boundaries**:
  - Finalize via `digoo workflow finish-stage --step 06-figma-design-review --change-id <change-id> --summary "<summary>"` (`digoo gen handoff` automatically surfaces `## Requirements-UI Consistency Review (For User Sign-Off)` and all `UI-DIFF-###` discrepancies), fill `## Reviewer Focus`, and end the turn for user review. Advance only after explicit user approval (`digoo workflow approve --step 06-figma-design-review --change-id <change-id> --approver "<user>" --transition`). Follow `AGENTS.md`.
