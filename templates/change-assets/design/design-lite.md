# Unified Detailed Design

- Change ID: `<change-id>` | Status: DRAFT | Date: `<YYYY-MM-DD>`
- Related US / AC / FLOW / BR / PAGE: `<IDs>`

> Reference-style only: keep `api/openapi.yaml`, `design/ui-actions.csv`, and `design/test-cases.csv` as the single source of truth (`design/figma-layout.csv` is optional for Stage 09 advisory checks).

## Design Decisions

### Implementation Slice
- Owned paths: `<dir-or-glob paths>`
- Integration paths: `<paths or N/A + reason>`

### Scope and Non-Goals
- In scope: `<...>`
- Non-goals: `<...>`

### Key Decisions and Trade-offs
- `<Architecture choices, authz/concurrency/failure-path decisions>`

### Existing Code Change Impact
- `<Affected repo/branch/files/tables and compatibility/rollback plan; or N/A + reason>`

## Interface Design

### Interface Inventory
- OpenAPI contract: `api/openapi.yaml` (`x-api-scope: none` if no HTTP API).
- **CRUD Completeness**: `<Entity -> Create / List / Detail / Update / Delete / Transitions>`
- **Read-After-Write Closure**: `<Write opId & backing table -> Read opId & response field>`

## Frontend Detailed Design

> Write `N/A + reason` for `no-ui` Changes.
> - All frontend UI modes (`design-first`, `requirements-direct`, `mixed`): declare every `PAGE-00N` route & viewport in `### Responsive and Viewport Rules` and map every interactive control + `element_type=lifecycle` row in `design/ui-actions.csv` (HARD).
> - Visual tokens and `design/figma-layout.csv` are optional (for Stage 09 non-blocking advisory visual checks).

### Event Handling
- Reference `design/ui-actions.csv` by `element_id` (covering page lifecycle initialization and every interactive control); explain non-obvious state flows, modal open/save/cancel refresh, and UI feedback.

### Responsive and Viewport Rules
| PAGE | Platform | Viewport | Route | Notes |
|---|---|---|---|---|
| PAGE-001 | web | 1440×900 | `/...` | `<breakpoints/scrolling>` |

## Backend Detailed Design

> Write `N/A + reason` when the Change has no backend work.

### Data Model and Migration
- `<Schema DDL, indexes, idempotent seed data (roles/admin/dictionaries), migration & rollback>`

### Domain Types and Methods
- Strongly-typed Request/Response DTO/VO classes matching `api/openapi.yaml` (no raw `Map<String, Object>` payloads, no direct DB entity controller exposure).
- **Field Inventory** (convention-over-configuration: OpenAPI fields matching inline SQL DDL `snake_case` columns are satisfied automatically; list only aliases, `DERIVED(...)`, or `REQUEST_ONLY` fields when DDL is declared above):

| Entity | Field | Type | Nullable | Constraints | DB Column / Derived Source | API Path | Frontend Field |
|---|---|---|---|---|---|---|---|
| `<Entity>` | `<fieldName>` | `<Type>` | `<Y/N>` | `<constraints>` | `<table>.<column>` or `DERIVED(<expr>)` | `<data.fieldName>` | `<same or alias>` |

## Test Design

### Test Strategy
- Reference `design/test-cases.csv` covering unit, integration, Edit → Reload Round-Trip, UI wiring, and E2E/journey tests (Stage 09 visual layout/token checks are optional/advisory).
