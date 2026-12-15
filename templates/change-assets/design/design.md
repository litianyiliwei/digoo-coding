# Unified Detailed Design

- Change ID: `<change-id>`
- Status: DRAFT
- Source baseline: `docs/architecture/baseline-status.md` (`vX.Y.Z`), `openspec/changes/<change-id>/design/user-stories.md`
- Related US / AC / FLOW / BR / PAGE: `<IDs>`
- Generated date/version: `<YYYY-MM-DD>`

> Keep this file concise and reference-style: point to `openapi.yaml`, `figma-audit.md`, `figma-layout.csv`, `ui-actions.csv`, `api-io-mapping.csv`, `io-catalog.csv`, `interface-catalog.csv`, `test-cases.csv`, and `traceability.csv` by ID instead of duplicating full tables. Write `N/A + reason` for inapplicable sections.

## Design Decisions

### Implementation Slice
- Primary capability: `<capability_slug>`
- Owner module: `<module_slug>`
- Related modules: `<module_slugs or N/A + reason>`
- Slice type/coverage: `<initial|extend> / <partial|full>`
- Code packages: `<package paths>`
- Owned paths: `<glob/paths>`
- Integration paths: `<paths or N/A + reason>`
- Module card: `<create|update> <module_path>/MODULE.md`

### Scope and Non-Goals
- In scope: `<...>`
- Non-goals: `<...>`

### Key Decisions and Trade-offs
- `<Decision, rationale, alternatives rejected, and baseline constraint IDs>`

### Open-Source Reference Projects
> Load `.claude/skills/opensource-reference-research/SKILL.md` to search GitHub, Gitee, or similar platforms for open-source projects or libraries implementing comparable features. Record real `https://` repository URLs, access dates (`YYYY-MM-DD`), licenses, implementation/design lessons (data model, API/edge-case patterns, reuse vs. custom build), and adopt/reject decisions. If thorough searching finds no suitable reference, write `NONE + reason` (stating queries tried and why none fit).
- `<Project / https://... (accessed YYYY-MM-DD, License) — relevant implementation pattern and adopt/reject rationale; or NONE + reason>`

### Existing Code Change Impact
> Load `.claude/skills/existing-code-impact-analysis/SKILL.md` when modifying existing code; write `N/A + reason` for greenfield features.
- Affected modules/files, compatibility/migration impact, and rollback notes: `<...>`

### Design Task Breakdown and Interface Scope
- Summary of implementation tasks (synced to `tasks.md`) and cross-boundary interface scope.

### Design Gaps and Entry Conclusion
- Blocking gaps: `<none or Q-xxx>`
- Entry conclusion for Stage 08: `<READY / BLOCKED>`

## Interface Design

### Interface Inventory
- Reference `api/openapi.yaml` (`x-api-scope: none` if no HTTP API). Every 2xx JSON response MUST declare field-level `properties` (verified by `python scripts/check-openapi-schema.py openspec/changes/<change-id>/api/openapi.yaml`).
- **CRUD Completeness Matrix** (required for every in-scope entity/resource; mark omitted operations with `N/A + reason`):
  - Entity → Create (`operationId` or `N/A + reason`), List (`operationId` or `N/A + reason`), Detail (`operationId` or `N/A + reason`), Update (`operationId` or `N/A + reason`), Delete (`operationId` or `N/A + reason`), State Transitions (`operationId` or `N/A + reason`).
- **Read-After-Write Association Closure** (required for every persisted data object and join-table/binding mutation, e.g., `addMembers`, `bindPermissions`, `setGrant`):
  - Write `operationId` & backing table → Read `operationId` & response field returning those persisted records/association IDs from the **same** backing table (enabling picker modal echo on open and post-mutation list refresh without guessing from unrelated columns). Enforced on DB resources in `design/io-catalog.csv` by `python scripts/check-api-io-mapping.py ... --strict` (intentional write-only sinks must record `write-only: <reason>` or `read-in: <source>` in `io-catalog.csv` `notes`).

### Interface Boundary Inventory
- Reference `design/interface-catalog.csv` (or `N/A + reason` if no cross-boundary interfaces).

### Contracts and Error Semantics
- Reference `docs/architecture/api-conventions.md` for global auth/token transport, unified response/error envelope, pagination/time/precision, and idempotency/timeout/retry mechanisms; declare **only** Change-specific auth levels/permission codes, resource-ownership checks, Change-specific business error codes, and explicit exceptions. If a global convention is missing from Stage 03, classify it as `BASELINE_CHANGE_REQUIRED` in `design/baseline-impact.md` and backport it to Stage 03 before freezing Stage 07.

### Interface Traceability
- Reference `traceability.csv` linking `AC → operationId / interface_id → TEST`.

## Frontend Detailed Design

> Write `N/A + reason` for no-UI Changes. For UI Changes, keep `figma-layout.csv`, `check-figma-layout.py`, `ui-actions.csv`, and `check-ui-actions.py` referenced explicitly.

### Routing and Component Tree
- Routes per declared platform and component hierarchy derived from `design/figma-code/`.

### Design Tokens and Implementation Mapping
- Token → CSS variable / component library theme mapping (referencing `design/figma-audit.md` and `docs/architecture/frontend-conventions.md`).

### PAGE→BLOCK→Figma Specifications
- Reference `design/figma-audit.md` and `design/figma-layout.csv`; list only `UI-DEVIATION` or `UI-DERIVED` notes with approver.

### PAGE→BLOCK→Component Mapping
- Map each `PAGE-00N` in `design/figma-code/` to target runtime component paths and business adapters.

### Component Responsibilities and States
- Local/server state ownership and component responsibilities (reference `docs/architecture/frontend-conventions.md` for global state slices, request layer/token/401 refresh, route/permission guards, and global feedback shell; do not redesign global mechanisms locally — backport omissions to Stage 03 via `design/baseline-impact.md`).

### Event Handling
- Handler behavior and UI feedback notes for **page lifecycle events** (`element_type=lifecycle`: `onMounted`/`onLoad` initial fetch, `onShow`/`onActivated` return refresh, `routeChange`/query-param watch, `onPullDownRefresh`/`onReachBottom`, `onBeforeRouteLeave`/`onBeforeUnmount`/`onUnload` guard/cleanup — each mapping its API/action, `response_fields`, and `feedback`: loading/skeleton, success render/toast/navigation, empty state/CTA, error toast/retry/rollback), **modals / drawers / confirm dialogs** (every internal button, form/select control, `open`/`opened` detail fetch **and existing-binding echo/pre-selection for pickers/editors**, `ok`/`confirm`/`submit` save + close + parent refresh reading from the **same** mutated backing source, and `cancel`/`close`/mask-close reset or dirty guard with `feedback`), and **every interactive control** (buttons, dropdown buttons / menu items & selects/pickers with `options_source`: `api:<opId>`/`dict`/`static`/`derived`, menus with `route` + `route_params` + visibility, tabs, table row/pagination/sort/batch controls, switches, search/reset/form submit, upload/export, icons, links) referencing `design/ui-actions.csv` by `element_id` (every `action_type=api` row must declare `response_fields` bound to `api/openapi.yaml` 2xx response fields, or `NONE` for void mutations); verified by `python scripts/check-ui-actions.py --change <change-id> --strict`.

### State Coverage
- Default, loading, empty, error, permission-denied, and platform-specific states (consistent with `design/figma-audit.md` and `feedback` declarations in `design/ui-actions.csv`).

### Test Mapping
- Reference `design/test-cases.csv` for frontend unit/component/e2e coverage.

### Responsive and Viewport Rules
- Per-platform viewports and breakpoints matching `design/figma-layout.csv`.

### Page Geometry and Fidelity Assertions
- Runtime geometry/text/font assertions executed via `python scripts/check-figma-layout.py --change <change-id> --base-url <url>` against `design/figma-layout.csv` and `python scripts/check-design-tokens.py`.

## Backend Detailed Design

> Write `N/A + reason` when the Change has no backend work.

### API Execution Chain
- Request validation → authz → domain service → persistence/external calls → response mapping.

### API→IO Mapping
- Reference `design/api-io-mapping.csv` (every OpenAPI `operationId` maps to ≥ 1 real IO ID).

### IO Contracts
- Reference `design/io-catalog.csv` (transaction boundaries, timeouts, retries, idempotency, error mapping).

### Data Model and Migration
- Physical schema changes, indexes, required initialization/seed data (e.g., built-in roles, default admin account with hashed/configurable credentials, core permissions/menus, baseline dictionaries), backward-compatible migration and rollback plan.

### Non-Database IO
- Cache, MQ, object storage, third-party HTTP/RPC calls (or `N/A + reason`).

### Domain Types and Methods
- Core domain types, invariants, and service entry points.
- **Field Inventory**: canonical table of every exposed/persisted field (entity, field name, type, nullable, validation/enum, DB column, API response/request path).
- **ID Vocabulary**: canonical ID naming table per entity (`Entity | DB Column | OpenAPI Field | Frontend Field | Notes`) — forbid ad-hoc aliases across endpoints/pages (e.g., never mix `farm_id` / `farmId` / `id` without an explicit mapped boundary).

### Errors and Consistency
- Transaction scope, compensation, concurrency control, and failure paths.

### Shared Concerns
- Reference Stage 03 cross-cutting aspects (`docs/architecture/api-conventions.md` `## Cross-Cutting Concerns and Runtime Aspects` and `docs/architecture/logical-erd.md`) and list **only** Change-specific bindings or exceptions (permission codes, data-scope/tenant exceptions, audited business actions & snapshot fields, PII fields masked, rate-limit/idempotency endpoints). Backport any omitted project-wide aspect to Stage 03 via `BASELINE_CHANGE_REQUIRED` in `design/baseline-impact.md`.

### Test Coverage
- Reference `design/test-cases.csv` for unit/integration/contract/failure-injection tests.

### Open Decisions
- Unresolved technical questions (`none` or `Q-xxx` in `docs/product/open-questions.md`).

## Test Design

### Test Strategy
- Unit, integration, contract, UI layout/token, and e2e test plan referencing `design/test-cases.csv` and `docs/architecture/test-strategy.md`.

### Test Environment and Doubles
- Required fixtures, sandboxes, and test doubles for external/IO dependencies.

### Manual Verification
- Items requiring human verification with explicit reason (or `N/A + reason`).

### Static Analysis
- Reference `docs/architecture/quality-gates.json` (or `N/A + reason` if static analysis is not adopted) and `design/static-waivers.json` (if any waivers apply).
