# Stage 08 Stack Reference: Vue / Web Frontend

> Load this reference **only** when implementing a Web/H5 Vue/TypeScript frontend stack (indicated by `digoo stage08-init` / `digoo agent-context --stage 08`).

## Real UI State, Form Parity, Field Consistency & Wiring (`digoo check ui-wiring`, `digoo check field-consistency`)
- Keep template `prop`/`v-model`/TS API interface field names strictly aligned with `api/openapi.yaml` and backend DTOs (no `snake_case`/`camelCase` drift or undeclared contract fields; register genuine cross-layer aliases in `design.md` Field Inventory).
- Build idiomatic components preserving visual tokens (`tokens.css`) and layout hierarchy from the approved Stage 06 UI/prototype artifacts (`design/ui-html/`, Figma/Pencil/MasterGo/prototype) for `design-first` pages, or clean component-library pages (`conventions.md`) for `requirements-direct` pages.
- Wire reactive state, real API calls consuming return values, and observable UI `feedback` for every row in `design/ui-actions.csv`:
  - Every `v-model` editable form field must map into the mutation submit payload matching `api/openapi.yaml` `requestBody` (no silently dropped form fields).
  - Picker/editor modals must echo/pre-select existing persisted bindings on open (never reset to `[]`) and refresh parent views from the same backing read endpoint after save.
  - No hardcoded static business arrays/tables, no empty `<select>`, no empty `() => {}` / `ElMessage.info` deferral stubs on action controls, no dead `javascript:` links, and no mutating API calls inside `local-ui`/`local-only` rows.
  - No empty `catch {}` blocks and no silent fallback defaults (`|| ''`, `?? []`, `|| 0`) masking missing or mismatched backend contract fields.
- **Visual fidelity checks are Stage 09 advisory (non-blocking)**: `digoo check ui-wiring` is HARD in Stage 08 for all frontend UI modes; `digoo check figma-layout` and `digoo check design-tokens` are NOT Stage 08 hard gates (they run optionally as non-blocking advisory reference checks in Stage 09 when `design/figma-layout.csv` or token CSS targets are provided).
