# Project Architecture Baseline (Lite Consolidated)

- Status: DRAFT | Version: 0.1.0 | Date: PENDING

## System Context & External Boundaries

- Users / clients, core system boundary, and external systems (`EXT-*` or `NONE + reason`): PENDING

## Domain Boundaries & Ownership

- Bounded contexts / modules, data ownership, and cross-module call rules: PENDING

## Containers & Deployment

- Runtime containers, environments, network/storage topology: PENDING

## Data Flows

| DF ID | Flow | Sync / Async | Transaction Boundary | Failure / Compensation |
|---|---|---|---|---|
| DF-001 | PENDING | Sync | PENDING | PENDING (note `DO-xxx` payload anchor / discriminator / replay compatibility for async or cross-module payloads) |

## Logical ERD & Invariants

- Core entities (`DO-xxx` mapping), relationships, tenant/soft-delete/audit columns, domain invariants: PENDING
- Multi-writer / cross-Change shared `DO-xxx` (and any pure-technical shared config/cache keys without a `DO`): mark owner domain, discriminator/version (`type`/`schemaVersion`), shared status enum, and immutable legacy skeleton fields here; private/optional display fields stay in Stage 07.
