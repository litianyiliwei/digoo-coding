# Stage 06 Reference: External Design Sources (MCP & User HTML)

> Load **only** when UI comes from a design-tool MCP (`Design-MCP-to-HTML` / `Design MCP (direct)`) or raw user HTML (`User-provided HTML`). The machine contract is enforced by `python scripts/check-stage.py --step 06 --change-id <change-id>`; this file lists only non-automatable red lines.

## Design-Tool MCP Red Lines (Figma, Pencil, MasterGo, or Any Other MCP)
- **Confirm target first**: Always confirm the design tool (`- Design tool:`) and exact target file/URL/path/frames (`- Design source input:`) with the user before calling MCP.
- **Inspect live schemas**: Use the connected MCP server's actual read tools (structure/nodes, variables/tokens, styles/context) serially per page to avoid rate limits.
- **Fail closed**: If MCP is unavailable or unreadable, stop and report `BLOCKED`—never fabricate nodes, tokens, copy, or geometry.
- **Preferred output**: Convert pages into self-contained `design/ui-html/<platform>/PAGE-00N.html` + `tokens.css` (`HTML provenance: Design-MCP-to-HTML`; legacy `Figma-to-HTML` accepted) and log real MCP reads in `## HTML Read Records`. Only omit `design/ui-html/` (`Design MCP (direct)`) when the user explicitly opts out.
- **HTML SSOT fidelity boundary**: Never compare Figma/Pencil/MasterGo files against exported HTML—design-tool-to-HTML conversion fidelity is guaranteed by the vendor's skill/MCP. Development and verification UI fidelity (Stages 06–10) compares strictly against `design/ui-html/` (exported or user-provided HTML + `tokens.css` + DOM-measured `design/figma-layout.csv`).
- **No screenshots**: Never save design-tool screenshots or pixel diffs as contracts, assets, or gate evidence.

## User-Provided HTML Red Lines (Single `.html`, Exported Directory, or `.zip`)
- **Never mutate originals**: Unpack/normalize into `design/ui-html/<platform>/PAGE-00N.html` + `tokens.css` + `index.html` + `README.md` without modifying the user's original files or leaving temp/`__MACOSX/`/`node_modules/` behind.
- **Preserve visual truth while normalizing**: Split multi-view files into frozen `PAGE-00N` per declared platform when needed, tag key blocks with `data-node-id`, extract actual colors/spacing/typography into `tokens.css` & `figma-audit.md`, and remove/localize external `http(s)://` URLs (documenting every replaced/removed external URL in `figma-audit.md`).
- **Record provenance**: Log original path/archive in `- Design source input:` and log the normalization step in `## HTML Read Records`.
