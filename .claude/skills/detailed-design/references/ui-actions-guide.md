# Stage 07 Reference: UI Actions, Lifecycle & Fidelity Rules

> Load this reference **only** for UI Changes in Stage 07 (`detailed-design`). Skip for no-UI Changes.

## `design/ui-actions.csv` Coverage Rules
Map every page lifecycle hook and interactive control to an explicit action (verified by `python scripts/check-ui-actions.py --change <change-id> --strict`):

1. **Page lifecycle hooks (`element_type=lifecycle`)**:
   - Cover `onMounted`/`onLoad`, `onShow`/`onActivated`, `routeChange`, `onPullDownRefresh`/`onReachBottom`, and `onBeforeRouteLeave`/`onBeforeUnmount`/`onUnload` where applicable.
   - Declare concrete `event`, action (`api`/`local-ui`), `response_fields` (for `api`), and mandatory `feedback` (loading/skeleton, success render/toast/navigation, empty state/CTA, error toast/retry/rollback, or dirty-leave guard).
2. **Interactive controls**:
   - Buttons, icons, links, tabs, switches, upload/export, retry.
   - Dropdowns/selects/pickers: declare mandatory `options_source` (`api:<opId>` / `dict` / `static` / `derived`).
   - Menus: declare `route`, `route_params`, and permission visibility.
   - Tables: row actions, pagination, sorting, and batch controls.
   - Modals / drawers / confirm dialogs: `open`/`opened` detail fetch **with existing-binding echo/pre-selection for pickers/editors**, all internal buttons/forms/selects, `ok`/`confirm`/`submit` save + close + parent refresh reading from the **same** mutated backing source, and `cancel`/`close`/mask-close reset or dirty guard with `feedback`.
3. **Action types**:
   - `api`: valid `operationId` in `api/openapi.yaml` + exact `response_fields` paths consumed/rendered (or `NONE` for void mutations), cross-checked against `api/openapi.yaml` 2xx schemas.
   - `navigate`: target route + `route_params`.
   - `local-ui`: pure presentation state or lifecycle guard/cleanup (reason in `notes`; never performs mutating API calls).
   - `local-only`: requires user confirmation (`approver` + `confirmed_at`).

## Reference-Style `design.md` Rules
- In `### Event Handling`, explain handler behavior and UI feedback by referencing `element_id` in `design/ui-actions.csv`—do **not** duplicate the CSV table.
- Complete `route` and `dom_selector` in `design/figma-layout.csv` (when present; optional in `lite`).
- Keep Stage 06 visual layout/copy intact: `UI-DERIVED (routine)` is allowed without an approver for loading/empty/error/toast/skeleton; non-routine `UI-DERIVED` or `UI-DEVIATION` requires an approver.
- Plan `design/layout-mock-routes.json` for API-driven pages when layout verification is enabled.
