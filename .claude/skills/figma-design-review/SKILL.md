---
name: figma-design-review
description: Author and review HTML-first UI design documents (supporting User-provided HTML auto-normalization, AI-authored HTML, and multi-tool design MCPs such as Figma, Pencil, and MasterGo), optional target-framework code/assertions, and the UI design contract.
---

# Stage 06: UI Design and Review (HTML-First, Multi-Tool MCP & User HTML)

## Role
Establish frozen per-platform `PAGE-00N` IDs, self-contained HTML design documents (`design/ui-html/`), the executable UI geometry/copy/font assertion table (`design/figma-layout.csv`), and the single UI contract (`design/figma-audit.md`) with 6-dimension requirements-vs-UI consistency check. **HTML SSOT fidelity rule**: development and verification UI reproduction compares **strictly against `design/ui-html/`** (exported/generated HTML or user-provided HTML + `tokens.css` + DOM-measured `design/figma-layout.csv`). **Never** compare Figma/Pencil/MasterGo files against HTML—design-tool-to-HTML fidelity is guaranteed by the vendor's skill/MCP. In `lite` profile, `design/figma-code/` and hand-copied Token/Text/PAGE Spec tables are optional (use `templates/change-assets/design/figma-audit-lite.md` with inline 6-dimension consistency check); `design/ui-html/`, `tokens.css`, `design/figma-layout.csv`, and real render/DOM measurement remain **mandatory** for full UI fidelity.

## Red Lines & Conditional Reference
- **External sources**: Load `.claude/skills/figma-design-review/references/design-sources.md` **only** when UI comes from a design-tool MCP (Figma, Pencil, MasterGo, or other MCP) or raw user HTML (`User-provided HTML`: single file, directory, or `.zip`).
- **Confirm before reading external sources**: Confirm target design tool/file/frames with the user before calling MCP; if MCP is unavailable or unreadable, report `BLOCKED` and never fabricate nodes or tokens. Never modify user original HTML files in place, and never run Figma-vs-HTML visual diffs.
- **No screenshots**: Never save screenshots as contracts, assets, or gate evidence; never traverse `node_modules/`, `vendor/`, `dist/`, `.venv/`, or external CDN files.

## Execution Flow
1. **No-UI Skip**: Run `python scripts/workflow.py skip-stage --step 06-figma-design-review --change-id <change-id> --reason "<reason>"` and end the turn.
2. **Entry**: Run `workflow.py check-entry --step 06-figma-design-review --change-id <change-id>` and `agent-context.py --stage 06 --change <change-id>`. Read `- Target platforms:` (`design/user-stories.md`) and `Visual Conventions` (`docs/architecture/conventions.md` or `frontend-conventions.md`).
3. **Author UI Artifacts** (from `templates/change-assets/design/figma-audit-lite.md` in `lite` or `figma-audit.md` in `standard`, plus `ui-html/`):
   - If no UI source was provided: ask whether the user has raw HTML or a design-tool MCP source (back-office/admin UI may default to `AI-authored from requirements`).
   - Produce `design/ui-html/` (`README.md`, `index.html`, `tokens.css`, self-contained `<platform>/PAGE-00N.html` with `data-node-id` and zero external URLs; ≥1 PAGE per declared platform; freeze PAGE IDs), render/measure every PAGE at its platform viewport into `design/figma-layout.csv` (mandatory in both `lite` and `standard`; set `dom_selector=AUTO` for HTML `data-node-id` elements), and in `standard` profile also transcribe `design/figma-code/`.
   - Complete `design/figma-audit.md` (`HTML provenance`, `- Design tool:`, `- Design source input:`, PAGEs, `## HTML Read Records` with render/DOM measure row, `## State Coverage`, `## Requirements Coverage`, and the 6-dimension `## Requirements-UI Consistency Check` inline in `lite` or in `workflow/evidence/<change-id>/06-figma-ui-review.md` in `standard`).
4. **Stage-End Gate**: Run `python scripts/check-stage.py --step 06 --change-id <change-id>` and fix every reported issue until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 06 --change <change-id>` (plus `--extract-ids` for matched baseline rows).
- **Outputs**: `design/figma-audit.md`, `workflow/evidence/<change-id>/06-figma-ui-review.md`, `design/ui-html/`, `design/figma-layout.csv`, conditional `design/figma-assets/README.md`, and (`standard` profile) `design/figma-code/`.
- **Downstream Handoff**: Frozen per-platform PAGEs, tokens, and HTML visual contract for Stage 07.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 06-figma-design-review --change-id <change-id>`), run `workflow.py request-review`, render handoff (`render-handoff.py`), present the 6-dimension consistency table/conclusion in conversation, and end the turn. Advance per `approval_policy`. Follow `AGENTS.md`.
