# UI Design Contract and UI Review (Single File, HTML-first)

- Change ID: `<change-id>`
- Design source: `Design-to-HTML`
- HTML provenance: `AI-authored from requirements` (`User-provided HTML` | `AI-authored from requirements` | `Design-MCP-to-HTML` [legacy `Figma-to-HTML` also accepted])
- Design tool: `N/A` (`Figma` | `Pencil` | `MasterGo` | `<other MCP tool>` | `N/A`)
- Design source input: `N/A` (`<Figma URL/fileKey | Pencil .pen path | MasterGo URL/fileId | user HTML file/dir/zip path>` or `N/A`)
- Target platforms: `<web; app; android>` (must match `design/user-stories.md` and `proposal.md`)
- Review entry: `design/ui-html/index.html`
- Machine contract: `design/figma-code/` (one target-framework file per PAGE) and `design/figma-layout.csv`
- Asset directory: `design/figma-assets/` (real image/SVG assets only; **never store screenshots**)

> Sole Stage 06 UI contract (see `.claude/skills/figma-design-review/SKILL.md`).
> - For `no-ui` Changes: write `- Design source status: N/A` and `- Reason for no UI: <reason>` (or run `workflow.py skip-stage --mode no-ui`).
> - For `requirements-direct` Changes (or `mixed` Changes touching only direct platforms): write `- Design source status: DIRECT_FROM_REQUIREMENTS` and `- Reason for skipping UI design: <reason>` (or run `workflow.py skip-stage --mode requirements-direct`).
> - For cross-platform `mixed` Changes: design only `design-first` platforms here and list direct platforms under `- Direct platforms: <web>` so Stage 06 skips visual checks for them while Stage 07–10 still enforce `ui-actions.csv` and `check-ui-wiring.py`.

## Design Source and Selection

- Design source status: PENDING (change to `APPROVED` after design review; `N/A` + `- Reason for no UI:` for `no-ui`; `DIRECT_FROM_REQUIREMENTS` + `- Reason for skipping UI design:` for `requirements-direct`)
- Direct platforms: `N/A` <!-- optional for mixed mode: e.g. web (platforms built directly from requirements without Stage 06 HTML) -->
- Design source: `Design-to-HTML`
- HTML provenance: `AI-authored from requirements`
- Design tool: `N/A`
- Design source input: `N/A`
- Source selected/supplied by, date: `<name or role / YYYY-MM-DD>`
- Target platforms: `<web; app; android>`

| Item | Content |
|---|---|
| Design source | Design-to-HTML |
| HTML provenance | `<User-provided HTML / AI-authored from requirements / Design-MCP-to-HTML>` |
| Design tool | `<Figma / Pencil / MasterGo / other MCP / N/A>` |
| Design source input | `<Figma URL/fileKey / Pencil .pen path / MasterGo URL/fileId / user HTML path / N/A>` |
| Selector/date | `<name or role / YYYY-MM-DD>` |
| PAGE list | `<PAGE-001…PAGE-00N>` (frozen in Stage 06) |
| Platform coverage | `<web: PAGE-001…; app: PAGE-00N…>` (≥ 1 PAGE per declared platform) |
| Source version | `<HTML snapshot commit/time or design file version/lastModified>` |
| Notes | `<key constraints or deviations>` |

## Design Inputs and Style References

| Input | Source/path | Status |
|---|---|---|
| Requirements and AC | `openspec/changes/<change-id>/proposal.md`, `design/user-stories.md` | READ |
| HTML design docs | `design/ui-html/index.html`, `design/ui-html/<platform>/PAGE-00N.html` | READ |
| Design MCP (optional) | `<Figma / Pencil / MasterGo / other MCP ref or N/A>` | READ / N/A |
| Design conventions | `docs/architecture/frontend-conventions.md` (`## Visual Conventions`), `technology-decisions.md` | READ |

## Design Tokens (Actual Values)

| Variable | Type | Actual value | CSS variable / component-library mapping |
|---|---|---|---|
| `color/bg` | COLOR | `#f4f7f1` | `--color-bg` |
| `color/surface` | COLOR | `#ffffff` | `--color-surface` |
| `color/brand` | COLOR | `#2f6b3f` | `--color-brand` |
| `color/text` | COLOR | `#1f2a24` | `--color-text` |
| `color/text-secondary` | COLOR | `#5f6f64` | `--color-text-secondary` |
| `color/border` | COLOR | `#dce5d7` | `--color-border` |
| `space/page` | NUMBER | `22px` | `--space-page` |
| `radius/card` | NUMBER | `10px` | `--radius-card` |
| `radius/control` | NUMBER | `8px` | `--radius-control` |
| `shadow/card` | EFFECT | `<actual value>` | `--shadow-card` |

## Text Styles (Actual Values)

| Style | Font family | Weight | Font size | Line height | Letter spacing |
|---|---|---|---|---|---|
| `Type/12 Regular` | Noto Sans SC | 400 | 12px | 100% | 0 |
| `Type/14 Regular` | Noto Sans SC | 400 | 14px | 100% | 0 |
| `Type/14 Medium` | Noto Sans SC | 500 | 14px | 100% | 0 |
| `Type/18 Regular` | Noto Sans SC | 400 | 18px | 100% | 0 |
| `Type/24 Bold` | Noto Sans SC | 700 | 24px | 100% | 0 |

## PAGEs and Nodes

| PAGE ID | Platform | Design source ref | Viewport/frame size | State |
|---|---|---|---|---|
| PAGE-001 Login (Web) | web | `ui-html/web/PAGE-001.html` | 1440×900 | default |
| PAGE-002 Login (App) | app | `ui-html/app/PAGE-002.html` | 375×812 | default |

## PAGE Key Specifications

### PAGE-001 Login (Web)

| Block | data-node-id / Figma node | Position/size | Layout/spacing | Fill/border/radius | Font/text |
|---|---|---|---|---|---|
| Form card | `login-form-card` | x=210,y=265,w=420,h=370 | vertical gap 18, padding 18 | `color/surface`, 1px `color/border`, radius 10 | `Type/24 Bold` |
| Login button | `login-submit` | x=19,y=280,w=66,h=39 | padding 18/10 | `color/brand`, radius 8 | `Type/14 Medium` |

<!-- Repeat ### PAGE-00N table for each remaining PAGE. -->

## HTML Design Docs

- Review entry: `design/ui-html/index.html`
- Provenance: `<AI-authored from requirements / User-provided HTML / Design-MCP-to-HTML>`
- README: `design/ui-html/README.md`
- Tokens: `design/ui-html/tokens.css` (and/or embedded CSS custom properties)
- Page files: `design/ui-html/<platform>/PAGE-00N.html` (self-contained, real copy, `data-node-id`)
- Review notes: `<platform navigation, responsive rules, states shown>`

## HTML Read Records

> Replace rows with real executed commands/targets/results/times (include MCP read/conversion rows for `Design-MCP-to-HTML`, or normalization rows for `User-provided HTML`; delete and use `## MCP Read Records` only for `Design MCP (direct)`).

| Step/command | Target | Actual result | Time | Status |
|---|---|---|---|---|
| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for `<N>` rows | `<time>` | Success |

## Design Code

- Target framework: `<Vue 3 + TypeScript + Element Plus / React + ...>`
- Design code extension: `<.vue / .tsx / .jsx>`
- Selection basis: `<ADR / technology-decisions version and date>`
- Transcription method: HTML → `design/figma-code/PAGE-00N.<ext>` preserving tokens, copy, hierarchy, and `data-node-id` (static skeleton only; see `design/figma-code/README.md`).
- Assertion table: `design/figma-layout.csv` (verified by `check-figma-audit.py --strict --require-framework`, `check-figma-layout.py`, `check-design-tokens.py`; no screenshots).

## Assertion Scope

| PAGE | Assertion coverage | Not asserted/notes |
|---|---|---|
| PAGE-001 | Form card, title, inputs, submit button | Minor labels covered by design code and manual acceptance |

## State Coverage

| PAGE ID | State | Design has frame | Notes/decision |
|---|---|---|---|
| PAGE-001 | default | Yes | — |
| PAGE-001 | loading | No | `UI-DERIVED (routine)` using project tokens |

## Requirements Coverage

> Every AC/US in `design/user-stories.md` must map to ≥ 1 PAGE per declared platform (or `N/A + reason`); every PAGE must map back to ≥ 1 requirement.

| Requirement | Type | Platform | PAGE / Block | States | Coverage | Evidence / notes |
|---|---|---|---|---|---|---|
| AC-001 | AC | web | PAGE-001/PAGE-001-E01 | default; error | FULL | `ui-html/web/PAGE-001.html#login-form` |
| US-001 | US | web | PAGE-001 | default | FULL | derived from AC-001 |

## Asset List

> Real image/SVG assets downloaded to `design/figma-assets/` only (no screenshots). Write `- Assets: none` when absent.

| Asset | Source node/page | File | Size | Purpose |
|---|---|---|---|---|
| `<logo>` | `<PAGE-001 / node>` | `figma-assets/asset-logo.svg` | `<w×h>` | `<...>` |

## Differences and Pending Confirmation

| Difference ID | Requirement/AC requirement | Actual design status | Impact | Choice/reason | Approver/status |
|---|---|---|---|---|---|
| UI-DIFF-001 | `<...>` | `<...>` | `<...>` | `<...>` | `<...>` |

## UI Review

- UI review status: DRAFT (set to `APPROVED` after design owner review)
- Reviewer: `<name or role>`
- Review date: `<YYYY-MM-DD>`
- Coverage review status: DRAFT (set to `APPROVED` after requirements coverage confirmation)
- Coverage reviewed by: `<name or role / YYYY-MM-DD>`
- Review evidence: `workflow/evidence/<change-id>/06-figma-ui-review.md` (from `templates/change-assets/evidence/ui-review.md`; includes 6-dimension `## Requirements-UI Consistency Check` and `- Overall consistency:`)
- Review scope: 6-dimension requirements-vs-UI consistency check, requirements coverage matrix, per-platform PAGEs, tokens, `figma-code/`, and `figma-layout.csv`
