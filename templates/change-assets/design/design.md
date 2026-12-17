# Unified Detailed Design

- Change ID: `<change-id>`
- Status: DRAFT
- Source baseline: `docs/architecture/baseline-status.md` (`vX.Y.Z`), `openspec/changes/<change-id>/design/user-stories.md`
- Related US / AC / FLOW / BR / PAGE: `<IDs>`
- Generated date/version: `<YYYY-MM-DD>`

> Reference-style only: point to `openapi.yaml`, `figma-audit.md`, `figma-layout.csv`, `ui-actions.csv`, `api-io-mapping.csv`, `io-catalog.csv`, `interface-catalog.csv`, `test-cases.csv`, and `traceability.csv` by ID instead of duplicating tables. Write `N/A + reason` for inapplicable sections. See `.claude/skills/detailed-design/SKILL.md` for full rules.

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
- `<Project / https://... (accessed YYYY-MM-DD, License) — pattern & adopt/reject rationale; or NONE + reason>`

### Existing Code Change Impact
- `<Affected modules/files, compatibility/migration impact, rollback notes; or N/A + reason>`

### Design Task Breakdown and Interface Scope
- `<Summary of implementation tasks synced to tasks.md and cross-boundary interface scope>`

### Design Gaps and Entry Conclusion
- Blocking gaps: `<none or Q-xxx>`
- Entry conclusion for Stage 08: `<READY / BLOCKED>`

## Interface Design

### Interface Inventory
- OpenAPI contract: `api/openapi.yaml` (`x-api-scope: none` if no HTTP API; concrete field-level `properties` required on every 2xx JSON response).
- **CRUD Completeness** (inherited from `user-stories.md` `## Data Object Operations & Events`): `<Entity → Create / List / Detail / Update / Delete / State Transitions: operationId or N/A + reason>`
- **Read-After-Write Association Closure**: `<Write operationId & backing table → Read operationId & response field from same backing table, or write-only:/read-in: in io-catalog.csv>`

### Interface Boundary Inventory
- Reference `design/interface-catalog.csv` (or `N/A + reason`).

### Contracts and Error Semantics
- Reuse `docs/architecture/api-conventions.md` for global auth/envelope/pagination/idempotency; list only Change-specific permissions, resource-ownership checks, business error codes, and exceptions (backport global omissions via `BASELINE_CHANGE_REQUIRED`).

### Interface Traceability
- Reference `traceability.csv` linking `AC → operationId / interface_id → TEST`.

## Frontend Detailed Design

> Write `N/A + reason` for no-UI Changes. For UI Changes, keep `figma-layout.csv`, `check-figma-layout.py`, `ui-actions.csv`, and `check-ui-actions.py` referenced explicitly (see `detailed-design/references/ui-actions-guide.md`).

### Routing and Component Tree
- `<Per-platform routes and component hierarchy derived from design/figma-code/>`

### Design Tokens and Implementation Mapping
- `<Token → CSS variable / component library theme mapping referencing design/figma-audit.md & frontend-conventions.md>`

### PAGE→BLOCK→Figma Specifications
- Reference `design/figma-audit.md` and `design/figma-layout.csv`; list only `UI-DEVIATION` or `UI-DERIVED` notes with approver.

### PAGE→BLOCK→Component Mapping
- `<Map each PAGE-00N in design/figma-code/ to target runtime component path and business adapter>`

### Component Responsibilities and States
- `<Local/server state ownership; reuse docs/architecture/frontend-conventions.md for global state, request/401 layer, guards, and feedback shell>`

### Event Handling
- Reference `design/ui-actions.csv` by `element_id` (verified by `check-ui-actions.py --strict`); describe non-obvious handler flows, lifecycle hooks, modal open/save/cancel refresh & binding echo, and UI feedback without duplicating the CSV table.

### State Coverage
- `<Default, loading, empty, error, permission-denied, and platform-specific states matching figma-audit.md & ui-actions.csv>`

### Test Mapping
- Reference `design/test-cases.csv` for frontend unit/component/e2e coverage.

### Responsive and Viewport Rules
- `<Per-platform viewports and breakpoints matching design/figma-layout.csv>`

### Page Geometry and Fidelity Assertions
- Runtime assertions via `python scripts/check-figma-layout.py --change <change-id> --base-url <url>` (`design/figma-layout.csv`) and `python scripts/check-design-tokens.py`.

## Backend Detailed Design

> Write `N/A + reason` when the Change has no backend work.

### API Execution Chain
- `<Request validation → authz → domain service → persistence/external calls → response mapping>`

### API→IO Mapping
- Reference `design/api-io-mapping.csv` (every `operationId` maps to ≥ 1 IO ID).

### IO Contracts
- Reference `design/io-catalog.csv` (transactions, timeouts, retries, idempotency, error mapping).

### Data Model and Migration
- `<Schema changes, indexes, idempotent initialization/seed data, backward-compatible migration and rollback>`

### Non-Database IO
- `<Cache, MQ, object storage, third-party HTTP/RPC; or N/A + reason>`

### Domain Types and Methods
- Core domain types, invariants, dedicated typed Request/Response DTO/VO classes matching `api/openapi.yaml` (no raw `Map<String, Object>` business payloads and no direct DB `*DO`/`*PO`/`*Entity` controller exposure), and service entry points.
- **Field Inventory** (verified by `check-field-consistency.py --design-only`; every OpenAPI business field must bind to a real `table.column` or explicit `DERIVED(...)` / `REQUEST_ONLY` source; list cross-layer frontend alias in `Frontend Field` only when renamed):

| Entity | Field | Type | Nullable | Constraints | DB Column / Derived Source | API Path | Frontend Field |
|---|---|---|---|---|---|---|---|
| `<Entity>` | `<fieldName>` | `<Type>` | `<Y/N>` | `<constraints>` | `<table>.<column>` or `DERIVED(<expr>)` | `<data.fieldName>` | `<same or alias>` |

### Errors and Consistency
- `<Transaction scope, compensation, concurrency control, failure paths>`

### Shared Concerns
- Reference Stage 03 cross-cutting aspects (`api-conventions.md`, `logical-erd.md`) and list only Change-specific bindings/exceptions (permissions, tenant scope, audit, PII masking, rate-limit/idempotency).

### Test Coverage
- Reference `design/test-cases.csv` for unit/integration/contract/failure-injection tests.

### Open Decisions
- `<none or Q-xxx in docs/product/open-questions.md>`

## Test Design

### Test Strategy
- `<Unit, integration, contract, UI layout/token, and e2e plan referencing design/test-cases.csv & test-strategy.md>`

### Test Environment and Doubles
- `<Fixtures, sandboxes, and test doubles for external/IO dependencies>`

### Manual Verification
- `<Items requiring human verification with reason; or N/A + reason>`

### Static Analysis
- Reference `docs/architecture/quality-gates.json` (or `N/A + reason`) and conditional `design/static-waivers.json`.
