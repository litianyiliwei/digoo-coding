# Stage 08 Stack Reference: Java / Backend APIs

> Load this reference **only** when implementing a Java backend stack (indicated by `digoo stage08-init` / `digoo agent-context --stage 08`).

## Typed Contracts, Field Consistency & Real Persistence Wiring (`digoo check backend-wiring`, `digoo check field-consistency`)
- Define dedicated strongly-typed Request/Response DTO/VO classes (e.g., Java `record` or typed DTO classes) matching `api/openapi.yaml` field-for-field, and keep Entity (`*DO`/`*PO`/`*Entity`) persistence fields aligned with SQL DDL columns (`snake_case` ↔ `camelCase`, `@TableField`/`@Column`, or `@TableField(exist = false)` / `@Transient` for derived fields).
- Never use raw `Map<String, Object>` / `Map.of(...)` as business API response builders, and never expose persistence entities (`*DO`/`*PO`/`*Entity`) directly in `@RequestBody` / `@*Mapping` controller signatures.
- Bind every OpenAPI 2xx response field to real persisted entity columns, DB query projections, or explicit domain computations — never hardcode placeholder literals (e.g., `view.put("type", "PROJECT")`, `dto.setMemo("")`, `builder().memo("")`). If a contracted field lacks storage, add the migration column + mapper or narrow `api/openapi.yaml`.
- Include idempotent bootstrap/seed SQL in DB init/migration scripts (built-in roles, default admin with hashed/configurable credentials, core permissions/menus, baseline dictionaries) — never DDL-only schemas or plaintext production secrets.
- Write Edit -> Reload Round-Trip integration assertions for every CRUD resource so persisted mutations are proven against re-reads from the same backing table.
