# Stage 07 Reference: UI Actions Semantic Red Lines

> Load **only** for UI Changes in Stage 07. Column syntax, `action_type` enums, `options_source`, and OpenAPI cross-checks are enforced by `digoo check stage --step 07 --change-id <change-id>` (`digoo check ui-actions --strict`); this file covers only semantic rules the validator cannot infer alone.

## Non-Automatable Semantic Red Lines
- **Compact 12-column schema (full coverage mandatory)**: Use the compact 12-column `digoo template show change-assets/design/ui-actions.csv` (`page_id,platform,element_id,element_type,label,event,action_type,target,options_source,response_fields,feedback,notes`) without pre-naming `handler` functions—but enumerate **every** interactive control and **every** page's data initialization (`element_type=lifecycle`: `onMounted`/`onLoad`/`onShow`/`routeChange` with API or explicit `local-ui` static reason + concrete `feedback`; HARD gate in `--strict`).
- **Modal / drawer / picker round-trip parity**: On `open`/`opened`, fetch & echo/pre-select existing persisted bindings (never reset pickers to `[]`); on `ok`/`submit`, save + close + refresh parent view from the **same** backing source; on `cancel`/mask-close, reset or guard dirty state.
- **No silent local stubs**: Never put mutating API calls inside `local-ui`/`local-only` rows, and record explicit user confirmation (`CONFIRMED:<approver>@<YYYY-MM-DD>` in `notes`) for every `local-only` action.
- **Preserve Stage 06 HTML SSOT**: `dom_selector` in `figma-layout.csv` auto-resolves from HTML `data-node-id` (`AUTO` -> `[data-node-id="..."]`); `design.md` `### Event Handling` references `element_id` in `design/ui-actions.csv` without duplicating the CSV table; non-routine `UI-DERIVED` or `UI-DEVIATION` requires an approver.
