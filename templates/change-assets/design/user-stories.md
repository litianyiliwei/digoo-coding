# Proposal-Level User Stories and Acceptance Criteria

> Change ID: <change-id>
> Status: DRAFT (output of proposal-level requirements analysis in stage 05)
> Source: project business flows/RD matrix, proposal.md, specs/<capability>/spec.md
> Boundary: specs are the sole source of normative behavior; this file only retains scenarios, ACs, and tracking IDs, and does not copy full specifications.
> Target platforms must be declared here and match `## Target Platforms` in `proposal.md` (and the roadmap `Target Platforms` column when present). Use the canonical vocabulary `web | h5 | mini-program | app | android | ios | harmonyos | desktop | pda`; semicolon-separated.

- Target platforms: `<web; app; android>`

| US ID | User role | Story/value | Related FLOW/NODE/BR | AC IDs | Status | Source/approval |
|---|---|---|---|---|---|---|
| US-001 | PENDING | PENDING | PENDING | AC-001 | DRAFT | PENDING |
| US-002 | PENDING | PENDING | PENDING | AC-002 | DRAFT | PENDING |

> When more than one platform is declared, each platform-specific behavior (permissions, offline/weak network, push/deep link, device capability, layout) needs its own AC or an explicit `N/A + reason`; do not assume Web behavior covers App/Android.

## Data Object Operations & Events

> Walk through every `DO-xxx` touched by this Change (against `docs/product/data-objects.csv`): evaluate Create, Read (list/detail/filter), Update, Delete/Void, Source (manual input / import / upstream flow / external sync / system-generated), Destination (downstream flow / export / print / notification / archive / external sync), and Key events / state transitions. Fill each cell with `AC-xxx` (and brief note if helpful) or explicit `N/A + reason`. If this Change touches no data objects, replace the table with a single line `N/A + reason`.

| DO ID | Data object | Create (C) | Read (R: list/detail) | Update (U) | Delete/Void (D) | Source | Destination | Key events / state transitions |
|---|---|---|---|---|---|---|---|---|
| DO-001 | PENDING | AC-001 | AC-001 | N/A + reason | N/A + reason | Manual entry (AC-001) | Downstream report (AC-002) | Status change / audit (AC-002) |

## Acceptance Criteria

### AC-001

- Given: PENDING
- When: PENDING
- Then: PENDING
- Coverage: permissions/empty values/boundaries/exceptions/duplicate submission/concurrency (mark N/A + reason when not applicable)
- Scenario: <spec Scenario title>
- Slice position: entry | behavior | result

## Acceptance Walkthrough

1. AC-001 — PENDING

## Slice Budget

- AC count: 1
- Budget exception: N/A (write `<approver> — <reason>` only when AC count exceeds 12)
