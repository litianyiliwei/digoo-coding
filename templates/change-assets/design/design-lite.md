# Unified Detailed Design (Lite)

- Change ID: `<change-id>` | Status: DRAFT | Date: `<YYYY-MM-DD>`
- Related US / AC / FLOW / BR / PAGE: `<IDs>`

> Reference-style only: keep `api/openapi.yaml`, `design/ui-actions.csv`, `design/figma-layout.csv`, and `design/test-cases.csv` as the single source of truth.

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

> Write `N/A + reason` for no-UI Changes. Keep `data-node-id` attributes from `design/ui-html/` on rendered elements so `check-figma-layout.py` auto-resolves `[data-node-id="..."]` selectors.

### Design Tokens and Implementation Mapping
- Token CSS file: `<path/to/tokens.css>` (maps `--color-*`, typography `px`, spacing `px` matching `design/ui-html/tokens.css`).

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
- **Field Inventory** (verified by `check-field-consistency.py --design-only`):

| Entity | Field | Type | Nullable | Constraints | DB Column / Derived Source | API Path | Frontend Field |
|---|---|---|---|---|---|---|---|
| `<Entity>` | `<fieldName>` | `<Type>` | `<Y/N>` | `<constraints>` | `<table>.<column>` or `DERIVED(<expr>)` | `<data.fieldName>` | `<same or alias>` |

## Test Design

### Test Strategy
- Reference `design/test-cases.csv` covering unit, integration, Edit → Reload Round-Trip, UI layout/tokens (`check-figma-layout.py` + `check-design-tokens.py`), and E2E/journey tests.
