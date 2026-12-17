# Stage 08 Stack Reference: Vue / Web Frontend

> Load this reference **only** when implementing a Web/H5 Vue/TypeScript frontend stack (indicated by `stage08-init.py` / `agent-context.py --stage 08`).

## Real UI State, Form Parity, Field Consistency & Wiring (`check-ui-wiring.py`, `check-field-consistency.py`)
- Keep template `prop`/`v-model`/TS API interface field names strictly aligned with `api/openapi.yaml` and backend DTOs (no `snake_case`/`camelCase` drift or undeclared contract fields; register genuine cross-layer aliases in `design.md` Field Inventory).
- Build idiomatic components preserving visual tokens (`tokens.css`) and layout hierarchy from `design/ui-html/` (or `design/figma-code/` when present in `standard` mode).
- Wire reactive state, real API calls consuming return values, and observable UI `feedback` for every row in `design/ui-actions.csv`:
  - Every `v-model` editable form field must map into the mutation submit payload matching `api/openapi.yaml` `requestBody` (no silently dropped form fields).
  - Picker/editor modals must echo/pre-select existing persisted bindings on open (never reset to `[]`) and refresh parent views from the same backing read endpoint after save.
  - No hardcoded static business arrays/tables, no empty `<select>`, no empty `() => {}` / `ElMessage.info` deferral stubs on action controls, no dead `javascript:` links, and no mutating API calls inside `local-ui`/`local-only` rows.
  - No empty `catch {}` blocks and no silent fallback defaults (`|| ''`, `?? []`, `|| 0`) masking missing or mismatched backend contract fields.
- **Full UI design reproduction (`check-figma-layout.py`, mandatory for UI Changes)**: faithfully reproduce geometry, typography, copy, and tokens from `design/ui-html/` + `design/figma-layout.csv` (`design/layout-mock-routes.json` for deterministic API fixtures and `trigger_selector`/`dismiss_selector` for modals when needed) until `figma-layout-check.json` is `PASS`.
