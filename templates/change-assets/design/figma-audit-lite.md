# UI Design Contract & Review (Lite, HTML-First)

- Change ID: `<change-id>`
- Target platforms: `<web>` (must match `design/user-stories.md` and `proposal.md`)
- HTML SSOT: `design/ui-html/` (`index.html`, `tokens.css`, `<platform>/PAGE-00N.html` with `data-node-id`)
- Geometry/Text/Font assertion SSOT: `design/figma-layout.csv` (`dom_selector` auto-resolves to `[data-node-id="<figma_node_id>"]` unless overridden)

## Design Source and Selection

- Design source status: APPROVED
- Design source: `Design-to-HTML`
- HTML provenance: `AI-authored from requirements` (`User-provided HTML` | `AI-authored from requirements` | `Design-MCP-to-HTML`)
- Design tool: `N/A` (`Figma` | `Pencil` | `MasterGo` | `<other MCP tool>` | `N/A`)
- Design source input: `N/A`
- Source selected/supplied by, date: `<name or role / YYYY-MM-DD>`

## PAGEs and Nodes

| PAGE ID | Platform | Design source ref | Viewport/frame size | State |
|---|---|---|---|---|
| PAGE-001 | web | `ui-html/web/PAGE-001.html` | 1440×900 | default |

## HTML Read Records

| Step/command | Target | Actual result | Time | Status |
|---|---|---|---|---|
| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted into `figma-layout.csv` | `<time>` | Success |

## State Coverage

| PAGE ID | State | Design has frame | Notes/decision |
|---|---|---|---|
| PAGE-001 | default | Yes | — |
| PAGE-001 | loading / empty / error | No | `UI-DERIVED (routine)` using `tokens.css` |

## Requirements Coverage

| Requirement | Type | Platform | PAGE / Block | States | Coverage | Evidence / notes |
|---|---|---|---|---|---|---|
| AC-001 | AC | web | PAGE-001/PAGE-001-E01 | default; error | FULL | `ui-html/web/PAGE-001.html` |
| US-001 | US | web | PAGE-001 | default | FULL | derived from AC-001 |

## Requirements-UI Consistency Check

- Overall consistency: `CONSISTENT` (`CONSISTENT` | `CONSISTENT_WITH_DIFFS` | `INCONSISTENT`)

| Dimension | Requirement Ref | UI Ref | Status | Findings / Discrepancy |
|---|---|---|---|---|
| Scope & Entry | `US-001`, `AC-001` | `PAGE-001` | CONSISTENT | All declared platforms and entries match |
| Data & Fields | `DO-001`, `AC-001` | `PAGE-001` | CONSISTENT | Fields, units, and real copy match |
| Actions & Flow | `AC-001` | `PAGE-001` | CONSISTENT | Triggers, navigation, and feedback match |
| Business Rules & Boundaries | `BR-001`, `AC-001` | `PAGE-001` | CONSISTENT | Validation and boundaries reflected |
| States & Exceptions | `AC-001` | `PAGE-001` | CONSISTENT | Default and routine states covered |
| Platform & Role | `ROLE-001` | `PAGE-001` | CONSISTENT | Role visibility and platform behavior match |

## Differences and Pending Confirmation

- Discrepancies: None

## UI Review

- UI review status: DRAFT (set to `APPROVED` after design owner review)
- Reviewer: `<name or role>`
- Review date: `<YYYY-MM-DD>`
- Coverage review status: DRAFT (set to `APPROVED` after coverage review)
- Coverage reviewed by: `<name or role / YYYY-MM-DD>`
- Review evidence: `design/figma-audit.md` (inline 6-dimension consistency check above)
