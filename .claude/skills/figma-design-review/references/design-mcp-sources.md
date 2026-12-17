# Optional Design-Tool MCP Sources Reference (Stage 06)

> Load this reference **only** when the user selects `Design-MCP-to-HTML` (including legacy `Figma-to-HTML`) or `Design MCP (direct)`. Do not load or require any design-tool MCP for `User-provided HTML` or `AI-authored from requirements`.

## 1. Universal Prerequisites & Fail-Closed Rules

1. **Confirm the target first**: Confirm the design tool (`Figma`, `Pencil`, `MasterGo`, or another connected MCP) and the exact target source (URL / `fileKey` / `.pen` file path / `fileId`, plus target pages or frame/node IDs) with the user before reading via MCP. Never assume or guess a design file.
2. **Verify live MCP access**: Confirm the selected design tool's MCP server is connected and returns real data. If the file/nodes are unreadable or MCP is unavailable, stop and report `BLOCKED`; never fabricate nodes, tokens, copy, or measurements.
3. **Read serially per page**: Read pages/frames serially (not in unbounded parallel bursts) to avoid MCP/API rate limiting.
4. **No screenshots as evidence**: Never save design-tool screenshots or pixel diffs as contracts, assets, or gate evidence.

## 2. Supported Design-Tool MCP Adapters

All design-tool MCPs map onto the same four read capabilities: **Target confirmation**, **Structure/Nodes**, **Variables/Tokens**, and **Styles/Code context**.

| Design Tool (`- Design tool:`) | Target Identifier (`- Design source input:`) | Typical MCP Read Capabilities (use active server tools) | Node / Frame Reference Format | Notes |
|---|---|---|---|---|
| **Figma** | Figma URL / `fileKey` / `node-id` | `get_metadata` (structure/geometry), `get_variable_defs` (tokens), `get_design_context` (styles/code) | `X:Y` (e.g. `1:2`) | When transcribing directly from `get_design_context`, load the official `figma-design-to-code` skill if installed; report honestly if absent. |
| **Pencil** | Local `.pen` file path + frame/node IDs (e.g. `design-files/app.pen#frame-login`) | Editor/document state, node tree & geometry (`batch_get` / `get_editor_state`), design variables (`get_variables`) | Frame/node ID from `.pen` (e.g. `frame-login-web`) | Confirm the exact workspace `.pen` path before reading; extract actual hex/px/font values from `.pen` variables and styles. |
| **MasterGo** | MasterGo URL / `fileId` / `layerId` (e.g. `https://mastergo.com/file/<id>?layer_id=...`) | DSL / layer metadata / token & component read tools (`get_dsl` / `get_meta` / `get_component` or active MasterGo MCP equivalents) | Layer/node ID (e.g. `88:12` or MasterGo layer ID) | Read page layers serially to avoid rate limits; extract concrete CSS values from DSL rather than guessing. |
| **Other Design Tool MCP** (e.g. Pixso, Motiff, Stitch, Sketch, Penpot) | Tool URL, project/file ID, or local file path + frame/page IDs | Use the connected MCP server's real node-inspection, token/variable, and layout/style tools | Tool's native node/frame ID | Declare `- Design tool: <ToolName>` and record exact MCP tool names, targets, results, and timestamps in `design/figma-audit.md`. |

## 3. Preferred Path: `Design-MCP-to-HTML`

1. Read actual nodes, tokens/variables, text styles, and layout metadata serially per page using the selected tool's MCP.
2. Convert each page into a self-contained HTML design page under `openspec/changes/<change-id>/design/ui-html/<platform>/PAGE-00N.html` with stable `data-node-id` attributes, `tokens.css`, `index.html`, and `README.md` (zero external network dependencies).
3. In `design/figma-audit.md`:
   - Set `- Design source: Design-to-HTML`, `- HTML provenance: Design-MCP-to-HTML` (legacy `Figma-to-HTML` also accepted for Figma), `- Design tool: <Figma | Pencil | MasterGo | ...>`, and `- Design source input: <real URL / fileKey / .pen path / fileId>`.
   - Record real MCP read/conversion rows (tool name, target, result, timestamp, `Success`) **and** HTML render/DOM measurement rows under `## HTML Read Records`.
4. In `standard` profile (or when pixel-regression is explicitly requested): render and measure the generated HTML pages to populate `design/figma-layout.csv` (`figma_node_id` stores the HTML `data-node-id`), then transcribe into target-framework code under `design/figma-code/`.

## 4. Optional Direct MCP Path: `Design MCP (direct)`

Use only when the user explicitly opts out of `design/ui-html/`:
1. Omit `design/ui-html/` and record `- Design source: Design MCP (direct)` (or legacy `Figma`), `- Design tool: <Tool>`, and `- Design source input: <real ref>` in `design/figma-audit.md`.
2. Populate `design/figma-audit.md` (actual token values, text styles, PAGEs/nodes using the tool's real node/frame IDs, `## MCP Read Records`, requirements coverage, UI review) directly from real MCP responses.
3. Transcribe MCP layout/context output into target-framework design code under `design/figma-code/PAGE-00N.<ext>` using the project's component library and tokens from `docs/architecture/technology-decisions.md`.
4. Populate `design/figma-layout.csv` (`figma_node_id` stores the tool's real node/frame ID) from measured MCP metadata.
