# Logical ERD

> Change ID: N/A (project-level baseline)
> Status: PENDING
> Source baseline: PENDING
> Related requirement/AC IDs: PENDING
> Version/date: PENDING

> Logical entities and relationships only; physical DDL stays in each Change.

## Entities

| Entity ID | DO ID | Owner Domain | Attributes Summary | Invariants |
|---|---|---|---|---|
| ENT-001 | PENDING | PENDING | PENDING | PENDING |

## Relationships

| Relationship ID | From Entity | To Entity | Cardinality | Ownership |
|---|---|---|---|---|
| REL-001 | PENDING | PENDING | PENDING | PENDING |

## Data Ownership and Invariants

- PENDING — domain data ownership plus shared schema conventions (ID strategy, multi-tenant/org isolation key, soft-delete column, audit columns `created_by`/`created_at`/`updated_by`/`updated_at`, optimistic lock version, timezone & numeric/currency precision).
- Multi-writer / cross-Change shared `DO-xxx` (and any pure-technical shared config/cache keys without a `DO`): record owner domain, discriminator/version (`type`/`schemaVersion`), shared status enum, and immutable legacy skeleton fields in `Invariants`; private/optional display fields stay in Stage 07.
