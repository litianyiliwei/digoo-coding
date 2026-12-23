# API Conventions

> Change ID: N/A (project-level baseline)
> Status: PENDING
> Source baseline: PENDING
> Related requirement/AC IDs: PENDING
> Version/date: PENDING

> Shared conventions only; individual API contracts live in each Change's `api/openapi.yaml`.

## operationId Rules

- PENDING — naming pattern, uniqueness scope, mapping expectation to IO IDs.

## Request and Response DTO Conventions

- **Typed API contracts only**: Every HTTP API request and response payload must use dedicated strongly-typed Request/Response DTO/VO classes (e.g., Java `record`/DTO, Pydantic `BaseModel`, Go `struct`, TypeScript interface) whose field names and types match `api/openapi.yaml`.
- **No untyped `Map` business payloads**: Do not construct business API responses with raw `Map<String, Object>` / `LinkedHashMap` builders (`view.put(...)`); map persisted domain objects into typed Response DTOs instead (enforced by `scripts/check-backend-wiring.py`).
- **No direct DB entity exposure**: Do not bind persistence entities (`*DO` / `*PO` / `*Entity`) directly to `@RequestBody` or controller return types, to prevent mass-assignment vulnerabilities, sensitive column leakage, and schema-to-API coupling.

## Authentication and Authorization

- PENDING — token carrier (`Authorization: Bearer` / Cookie), issuance/refresh/revocation lifecycle, multi-device login/kick-out & account-disable invalidation timing, backend auth filter/middleware & current-user context injection, authorization model (RBAC/ABAC & data-scope SQL/aspect injection for self/dept/org/cross-tenant views), permission-cache invalidation latency, public/anonymous endpoint allowlist, and service-to-service / webhook signature verification.

## Error Model

> Define the unified response envelope, HTTP status vs. business error code ranges, global exception handler, and sanitization rules so individual Changes only declare Change-specific business error codes and special handling.

| Condition | Status Code | Body Shape | Retryable |
|---|---|---|---|
| PENDING | PENDING | PENDING | PENDING |

## Compatibility Policy

- PENDING — additive change rules, deprecation window, versioning scheme, and minimum compatible client version / force-update signaling (when App/mini-program/cached SPA clients exist).

## Shared Headers and Metadata

- PENDING — `TraceId` / request-ID propagation, pagination/sorting/filtering protocol (param names, default/max `pageSize`, sortable/filterable field allowlist), ID generation & JSON `BigInt`/string precision rule, date/time & timezone format (storage/wire/display), currency/numeric precision & rounding, enum vs. dynamic dictionary contract, idempotency key header, and file upload/download protocol (direct OSS pre-signed vs. backend proxy, private read authz, size/MIME limits, temp-file cleanup).

## Cross-Cutting Concerns and Runtime Aspects

> Define project-wide backend/runtime aspects here so Stage 07 Changes reference them instead of reinventing them. If a later Change discovers a missing cross-cutting mechanism, backport it here via a baseline amendment (`BASELINE_CHANGE_REQUIRED`).

- **Filter / Interceptor Order & Context Propagation**: PENDING — explicit execution chain (e.g., `TraceId` → CORS → rate-limit → auth → tenant → permission → audit → global error), unified `UserContext`/`TenantContext`/`TraceId` holder, propagation into async threads/MQ/scheduled jobs, mandatory cleanup (`try/finally`), and transaction rollback vs. no-swallow exception rules.
- **Audit Logging & Observability**: PENDING — structured log format, `TraceId` propagation (including frontend error correlation), business audit log vs. technical log (who/when/action/target/before-after diff, retention), metrics/slow-query hooks, and PII/sensitive field masking rules.
- **Security & Resilience**: PENDING — rate limiting / anti-brush, idempotency & anti-duplicate-submit mechanism, input validation pipeline, CORS/XSS (rich-text)/CSRF/SSRF/dynamic-sort allowlist/upload anti-exec/encryption conventions, and secrets handling (never committed).
- **Data-Access Aspects & Concurrency**: PENDING — multi-tenant / organization isolation filter (or `N/A + reason`), soft-delete policy and unique-index conflict handling, audit column auto-fill (`created_by`/`updated_at`), optimistic/pessimistic/distributed locking, and default cache/transaction rules.
- **Async Events, Jobs, Import/Export & Notifications**: PENDING — post-commit side effects (`afterCommit` / Transactional Outbox), MQ retry/idempotency/DLQ, multi-instance scheduled-job dedup/leader election & manual rerun, sync vs. async import/export (partial-success error reports), notification channels (template/rate-limit/sandbox), and realtime push (SSE/WebSocket auth/reconnect); write `N/A + reason` for unused capabilities.
- **Shared Module Boundary**: PENDING — what belongs in `common`/`shared` libraries vs. forbidden business/domain dependencies.
- **Shared Contract & Payload Evolution**: PENDING — ban un-discriminated multi-shape columns for new design (separate table or require `type`/`schemaVersion`); existing shared columns require discriminator branches or full backward compatibility; **Tolerant Reader** (persisted JSON/MQ/config: ignore unknown fields, schema-declared defaults/nullables for optional evolved fields) vs. **Fail-Fast** (live internal API DTOs: no silent fallback masking drift); change tiers (`LOCAL_ONLY`, `COMPATIBLE_EXTEND` → write back to `DO`/`ENT`/`DF` + minor bump, `BREAKING_CHANGE` → `BASELINE_CHANGE_REQUIRED` + Expand-Contract); tests cover live-producer round-trips + sourced golden snapshots (`N/A + reason` if none).

## Third-Party Interface and Integration Conventions

> Record provider authentication, error mapping, timeout/retry/idempotency, versioning, sandbox/test doubles, and data sharing/privacy for every third-party interface; write `NONE + reason` when there are none. Keep this section consistent with `technology-decisions.md` `## Third-Party Interface Dependency List` and the EXTERNAL data flows in `data-flows.md`.

- PENDING

## Cross-Boundary Interface and Integration Conventions

> Shared conventions for non-HTTP cross-boundary interfaces (native bridge, mini-program/app SDK, device/IoT, async MQ/events, file exchange); write `N/A + reason` when the project is HTTP-only.

- PENDING
