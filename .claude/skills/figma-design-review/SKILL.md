---
name: figma-design-review
description: Author and review HTML-first UI design documents (supporting User-provided HTML auto-normalization, AI-authored HTML, and multi-tool design MCPs such as Figma, Pencil, and MasterGo), optional target-framework code/assertions, and the UI design contract.
---

# Stage 06: UI Design and Review (HTML-First, Multi-Tool MCP & User HTML Supported)

## Role
Establish the frozen per-platform PAGE set, self-contained HTML design documents (`design/ui-html/`), single UI contract (`design/figma-audit.md`), and 6-dimension consistency check (`workflow/evidence/<change-id>/06-figma-ui-review.md`). In `lite` profile (default), pre-transcribed static `design/figma-code/` and pixel-coordinate `design/figma-layout.csv` are **optional** (`design/ui-html/` + `tokens.css` is the visual truth; Stage 08 builds real components directly).

## Guidance & Conditional References
- Derive UI structure and states directly from approved `design/user-stories.md` and `docs/architecture/frontend-conventions.md` (`ASSUMED: <basis>` when clear; ask only for genuine interaction ambiguity).
- Load `.claude/skills/figma-design-review/references/design-mcp-sources.md` **only** when `Design-MCP-to-HTML` (Figma, Pencil, MasterGo, or another design-tool MCP; legacy `Figma-to-HTML` also supported) or `Design MCP (direct)` is chosen; confirm the target design tool and file/URL/path before reading via MCP.
- Load `.claude/skills/figma-design-review/references/user-html-ingest.md` **only** when the user supplies HTML directly (`User-provided HTML`: single `.html`, exported prototype directory, or `.zip` archive) to auto-normalize it into `design/ui-html/`.

## Execution Flow

### Path A: No-UI Change (Conditional Skip)
- Run `python scripts/workflow.py skip-stage --step 06-figma-design-review --change-id <change-id> --reason "<reason>"` and end the turn.

### Path B: UI Change (HTML-First Default)
1. **Entry**: Run `workflow.py check-entry --step 06-figma-design-review --change-id <change-id>` and `agent-context.py --stage 06 --change <change-id>`. Read `- Target platforms:` from `design/user-stories.md` and `## Visual Conventions` from `docs/architecture/frontend-conventions.md`.
2. **HTML Design Docs (`design/ui-html/`)**:
   - If `design/ui-html/` does not exist (and no UI path/source was given): ask first whether the user has raw HTML (single file, directory, or `.zip`) or a design-tool MCP source (Figma, Pencil, MasterGo, etc.); back-office/admin UI may proceed directly to `AI-authored from requirements`; user-facing UI (App/mini-program/H5) confirms whether to use a design-tool MCP, User-provided HTML, or AI-authored HTML.
   - Record one explicit provenance (`User-provided HTML`, `AI-authored from requirements`, or `Design-MCP-to-HTML` with `- Design tool: <Figma | Pencil | MasterGo | ...>`) and `- Design source input:`, and produce `README.md`, `index.html` (review entry), `tokens.css`, and one self-contained `<platform>/PAGE-00N.html` per PAGE per declared platform (with stable `data-node-id`, real copy, zero external network dependencies). Every declared platform needs ≥ 1 PAGE; PAGE IDs freeze here.
3. **Optional Framework Code & Layout Assertions (`standard` profile only; optional in `lite`)**:
   - In `standard` profile (or when pixel-regression is explicitly requested): transcribe `design/figma-code/PAGE-00N.<ext>` + `README.md`, and measure `design/figma-layout.csv` per viewport (`route` may remain `PENDING` until Stage 07).
   - In `lite` profile: omit `figma-code/` and `figma-layout.csv` by default so Stage 08 implements idiomatic data-driven components directly from `design/ui-html/` and `tokens.css`.
4. **Single UI Contract (`design/figma-audit.md`)**:
   - Record provenance, actual token values & text styles, PAGE list per platform, state coverage (`UI-DERIVED (routine)` allowed for loading/empty/error/toast/skeleton without approver), `## Requirements Coverage` (every AC/US per platform `FULL` or `N/A + reason`, every PAGE back-mapped), asset list (real images/SVG only; **never save screenshots**), render records, and UI review status. (In `lite` HTML mode, omit hand-copied pixel geometry block tables and `## Design Code`/`## Assertion Scope` when `figma-code/`/`figma-layout.csv` are absent.)
5. **Requirements-vs-UI Consistency Check (`workflow/evidence/<change-id>/06-figma-ui-review.md`)**:
   - Compare Stage 05 requirements against Stage 06 authored UI artifacts (never traverse `node_modules/`, `vendor/`, `dist/`, `.venv/`, or external CDN files) across all 6 dimensions (`Scope & Entry`, `Data & Fields`, `Actions & Flow`, `Business Rules & Boundaries`, `States & Exceptions`, `Platform & Role`).
   - Record discrepancies (`UI-DIFF-###` or `None`) and `- Overall consistency:` (`CONSISTENT` | `CONSISTENT_WITH_DIFFS` | `INCONSISTENT`); documented differences do not block `UI review status: APPROVED`.
6. **Stage-End Gates**:
   - `python scripts/check-figma-audit.py --change <change-id> --strict --require-framework`
   - In `standard` profile: `python scripts/check-method-evidence.py --step 06-figma-design-review --evidence workflow/evidence/<change-id>/06-figma-design-review.json`

## Input/Output/Handoff Contract
- **Inputs**: `python scripts/agent-context.py --stage 06 --change <change-id>` (lean read set; use `--extract-ids` for matched baseline rows).
- **Outputs**: `design/figma-audit.md`, `workflow/evidence/<change-id>/06-figma-ui-review.md`, `design/ui-html/`, conditional `design/figma-assets/README.md`, and (`standard` profile) `design/figma-code/`, `design/figma-layout.csv`.
- **Downstream Handoff**: Frozen per-platform PAGEs, tokens, and HTML visual contract for Stage 07.
- **Review & Boundaries**:
  - Generate evidence (`gen-stage-evidence.py --step 06-figma-design-review --change-id <change-id>`), run `workflow.py request-review`, render handoff via `render-handoff.py`, present the 6-dimension consistency table/conclusion in conversation, and end the turn. Advance per `approval_policy`. Follow `AGENTS.md`.
