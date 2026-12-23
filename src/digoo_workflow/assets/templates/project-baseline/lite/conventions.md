# Engineering Conventions & Test Strategy (Lite Consolidated)

- Status: DRAFT | Version: 0.1.0 | Date: PENDING

> Shared project-wide decisions only; Stage 07 Changes reference these mechanisms instead of redesigning them locally (backport omissions via `BASELINE_CHANGE_REQUIRED`). For conditional rows that do not apply, write `N/A + reason`.

## API Conventions

| Topic | Decision / Convention | Exceptions / Notes |
|---|---|---|
| Envelope, Error Model & HTTP Status | PENDING — unified response wrapper, HTTP vs business error code ranges, global exception handler, sanitization | PENDING |
| Shared Protocols (Pagination, ID, Time, Currency, Dict) | PENDING — pagination/sort params & allowlist, ID strategy & `BigInt`/string JSON precision, timezone/ISO format, currency/numeric precision & rounding, enum vs dynamic dictionary | PENDING |
| Authentication & Authorization | PENDING — login methods, token carrier/refresh/revocation, multi-device/kick-out, account-disable invalidation, RBAC/ABAC & data-scope injection, perm-cache invalidation, anonymous allowlist, service-to-service/Webhook signing | PENDING |
| Runtime Aspects & Context Propagation | PENDING — filter/interceptor order (`TraceId`→CORS→rate-limit→auth→tenant→perm→audit→error), `UserContext`/`TenantContext`/`TraceId` propagation & cleanup in async/MQ/jobs, tx rollback vs no-swallow rules, audit log (diff/retention) & PII masking | PENDING |
| Data-Access Aspects & Concurrency | PENDING — multi-tenant isolation (`N/A + reason` if single-tenant), soft-delete + unique-index conflict policy, audit columns auto-fill, optimistic/pessimistic/distributed lock, idempotency & rate-limiting | PENDING |
| Async Events, Jobs & Files (conditional) | PENDING — post-commit events (`afterCommit`/Outbox), MQ retry/DLQ/idempotency, multi-instance scheduled-job dedup; file upload (pre-signed vs proxy, private authz, MIME/size limits) & async import/export | `N/A + reason` if unused |
| Notifications & Realtime (conditional) | PENDING — SMS/email/push abstraction, templates/rate-limit/sandbox; SSE/WebSocket auth/heartbeat/reconnect | `N/A + reason` if unused |
| Third-Party Interface and Integration Conventions | PENDING — provider auth, error mapping, timeout/retry/idempotency, webhook signing, sandbox/mock switching | `NONE + reason` if none |

- Strongly-typed Request/Response DTO/VO rule (no raw `Map<String, Object>` payloads, no direct DB entity exposure in controllers): ENFORCED (`check-backend-wiring.py`)

## Frontend Conventions

> Write `N/A + reason` when `ui_mode` is `no-ui`.

| Topic | Decision / Convention | Exceptions / Notes |
|---|---|---|
| State Management | PENDING — global store (auth/user, perms/menus, dicts, tenant/theme) vs page-local/server-cache, URL/route state (filter/page/tab), dirty-form leave guard, logout & multi-tab sync cleanup, local-storage schema versioning | PENDING |
| Request Layer | PENDING — single HTTP client, BaseURL/proxy, token injection, 401 refresh & concurrent request queue, error tiers (silent/toast/modal/login), timeout/retry, anti-duplicate-submit | PENDING |
| Routing, Guards & Global Feedback Shell | PENDING — auth/perm route guards, dynamic menus, button permission policy (hide vs disable), 403/404/offline fallbacks, `keep-alive` policy, global loading/toast/confirm/error-boundary | PENDING |
| Client Compatibility, Offline & Native (conditional) | PENDING — min compatible API/app version & force-update prompt, offline cache/conflict sync, native bridge/push | `N/A + reason` if web-only |

### Visual Conventions

- Color tokens (`--color-bg`, `--color-surface`, `--color-brand`, `--color-text`, `--color-border`): PENDING
- Typography, spacing scale, border radius & target viewports: PENDING

## Data Evolution, Config & Security Baseline

| Topic | Decision / Convention | Exceptions / Notes |
|---|---|---|
| DB Migration & Seed Data | PENDING — migration tool/naming, Expand-Contract compatibility rules, idempotent base seeds (admin/roles/dicts) vs demo-data isolation | PENDING |
| Shared Contract & Payload Evolution | PENDING — new shared columns ban un-discriminated multi-shape payloads (separate table or require `type`/`schemaVersion`); existing shared columns require discriminator branches or full backward compat; **Tolerant Reader** (persisted JSON/MQ/config: ignore unknown fields, schema-declared defaults/nullables for optional evolved fields) vs **Fail-Fast** (live internal API DTOs: no silent fallback masking drift); change tiers (`LOCAL_ONLY`, `COMPATIBLE_EXTEND` → write back to `DO`/`ENT`/`DF` + minor bump, `BREAKING_CHANGE` → `BASELINE_CHANGE_REQUIRED` + Expand-Contract); tests cover live-producer round-trips + sourced golden snapshots | `N/A + reason` if no shared contracts |
| Config, Secrets & Env Isolation | PENDING — env config hierarchy, secrets source & rotation (never in repo), feature flags, external sandbox/mock toggles | PENDING |
| Security Baseline | PENDING — CORS, XSS/rich-text sanitization, CSRF, dynamic sort/field allowlist, SSRF, upload anti-exec, dependency scanning | PENDING |
| Shared Module Boundary | PENDING — what belongs in `common`/`shared` vs forbidden business dependencies | PENDING |

## Test Strategy

- Stack test commands & report formats (`junit` / `vitest-json` / `playwright-json`): PENDING
- Behavioral gates: `verify-before-completion.py`, `check-test-execution.py`, `check-ui-wiring.py`, `check-backend-wiring.py`, `check-field-consistency.py`, `check-figma-layout.py` (UI Changes), optional `quality-gates.json`
