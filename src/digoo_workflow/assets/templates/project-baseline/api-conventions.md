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

- PENDING — token carrier (`Authorization: Bearer` / Cookie), issuance/refresh/revocation lifecycle, backend auth filter/middleware & current-user context injection, authorization model (RBAC/ABAC/data-scope interception), and public/anonymous endpoint allowlist mechanism.

## Error Model

> Define the unified response envelope, HTTP status vs. business error code ranges, global exception handler, and sanitization rules so individual Changes only declare Change-specific business error codes and special handling.

| Condition | Status Code | Body Shape | Retryable |
|---|---|---|---|
| PENDING | PENDING | PENDING | PENDING |

## Compatibility Policy

- PENDING — additive change rules, deprecation window, versioning scheme.

## Shared Headers and Metadata

- PENDING — `TraceId` / request-ID propagation, pagination/sorting/filtering protocol (param names, default/max `pageSize`), date/time & timezone format, currency/numeric precision, idempotency key header, and file upload/download protocol (direct OSS pre-signed vs. backend proxy, size/MIME limits).

## Cross-Cutting Concerns and Runtime Aspects

> Define project-wide backend/runtime aspects here so Stage 07 Changes reference them instead of reinventing them. If a later Change discovers a missing cross-cutting mechanism, backport it here via a baseline amendment (`BASELINE_CHANGE_REQUIRED`).

- **Audit Logging & Observability**: PENDING — structured log format, `TraceId` propagation, audit log capture aspect (who/when/action/target/snapshot), metrics/slow-query hooks, and PII/sensitive field masking rules.
- **Security & Resilience**: PENDING — rate limiting / anti-brush, idempotency & anti-duplicate-submit mechanism, input validation pipeline, XSS/CSRF/encryption conventions.
- **Data-Access Aspects**: PENDING — multi-tenant / organization isolation filter, soft-delete policy, audit column auto-fill (`created_by`/`updated_at`), optimistic locking, and default transaction/cache/async (MQ/job idempotency & DLQ) conventions.

## Third-Party Interface and Integration Conventions

> Record provider authentication, error mapping, timeout/retry/idempotency, versioning, sandbox/test doubles, and data sharing/privacy for every third-party interface; write `NONE + reason` when there are none. Keep this section consistent with `technology-decisions.md` `## Third-Party Interface Dependency List` and the EXTERNAL data flows in `data-flows.md`.

- PENDING

## Cross-Boundary Interface and Integration Conventions

> Shared conventions for non-HTTP cross-boundary interfaces (native bridge, mini-program/app SDK, device/IoT, async MQ/events, file exchange); write `N/A + reason` when the project is HTTP-only.

- PENDING
