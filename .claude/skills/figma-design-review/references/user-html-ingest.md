# User-Provided HTML Auto-Normalization Reference (Stage 06)

> Load this reference when the user supplies HTML directly (`- HTML provenance: User-provided HTML`), whether as a single `.html` file, an exported prototype directory, a `.zip` archive, or pasted HTML code.

## 1. Supported Inputs

- **Single `.html` file** (or inline HTML snippet): one screen or a multi-view/tabbed prototype file.
- **Exported prototype directory**: multi-page HTML + local CSS/JS/images (e.g., exported from Axure, Modao, Stitch, Sketch, Pencil, MasterGo, or hand-coded).
- **`.zip` archive**: zipped prototype folder or HTML bundle.

## 2. Deterministic Normalization Workflow

Never modify the user's original source files in place. Produce the canonical Stage 06 artifacts under `openspec/changes/<change-id>/design/ui-html/`:

1. **Inspect & Unpack Safely**:
   - For a `.zip` archive, unpack to a temporary staging directory (never leave temp archives or `__MACOSX/` inside `design/ui-html/`).
   - Skip `node_modules/`, `vendor/`, `dist/`, `.venv/`, `.git/`, `__MACOSX/`, and raw screenshot dumps.
2. **Map Platforms & Freeze PAGE IDs**:
   - Match declared `- Target platforms:` from `design/user-stories.md` (e.g., `web`, `app`, `h5`, `mini-program`). Ask the user only when platform ownership or page boundaries are genuinely ambiguous.
   - Assign frozen `PAGE-001..PAGE-00N` IDs and place each normalized page at `design/ui-html/<platform>/PAGE-00N.html`.
   - If a single HTML file contains multiple distinct views/screens corresponding to separate pages, split each screen into its own `PAGE-00N.html` while preserving its visual fidelity and copy.
3. **Make Every Page Self-Contained & Offline**:
   - Inline or copy referenced local CSS and real image/SVG assets (register real image/SVG files in `design/figma-assets/` or inline small SVGs; never save screenshots).
   - Remove or localize external `http(s)://` URLs (`<link>`, `<script>`, `<img>`, CSS `@import`/`url()`):
     - Replace external web fonts with local/system fallback stacks (e.g., `'Noto Sans SC', system-ui, sans-serif`).
     - Replace external CSS/icon CDN dependencies with minimal local CSS or inline SVGs that preserve the visual layout.
     - Document every removed or localized external URL in `design/figma-audit.md` (`## HTML Design Docs` or `## Differences and Pending Confirmation`).
4. **Extract Tokens & Tag `data-node-id`**:
   - Extract actual colors (hex), spacing/radii (`px`), shadows, and typography styles from the user's HTML/CSS into `design/ui-html/tokens.css` (using CSS custom properties) and record the same actual values in `design/figma-audit.md`.
   - Add stable `data-node-id="..."` attributes to key layout containers, headings, form controls, tables, and primary actions if missing, without altering visual rendering.
5. **Generate Review Entry & Audit Trail**:
   - Create `design/ui-html/index.html` (navigation entry linking every `<platform>/PAGE-00N.html`) and `design/ui-html/README.md` (mapping each `PAGE-00N` back to its original user HTML file/section).
   - In `design/figma-audit.md`:
     - Record `- Design source: Design-to-HTML`, `- HTML provenance: User-provided HTML`, `- Design tool: N/A`, `- Design source input: <original file / directory / archive path>`, and `- Source selected/supplied by, date:`.
     - Under `## HTML Read Records`, log both the **User HTML normalize** step (original path → normalized `ui-html/` files) and the **render / DOM measurement** step.
6. **Preserve Downstream Parity**:
   - Continue with `design/figma-audit.md` (`## Requirements Coverage` + `## State Coverage`), `06-figma-ui-review.md` (6-dimension consistency check), and optional `figma-code/` + `figma-layout.csv` (in `standard` profile) identically to other Stage 06 sources.
