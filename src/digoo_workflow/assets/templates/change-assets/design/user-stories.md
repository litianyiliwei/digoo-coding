# Proposal-Level User Stories and Acceptance Criteria

> Change ID: <change-id>
> Status: DRAFT (output of proposal-level requirements analysis in stage 05)
> Source: project business flows/RD matrix, proposal.md, specs/<capability>/spec.md
> Boundary: specs are the sole source of normative behavior; this file only retains scenarios, ACs, and tracking IDs, and does not copy full specifications.
> Target platforms must be declared here and match `## Target Platforms` in `proposal.md` (and the roadmap `Target Platforms` column when present). Use the canonical vocabulary: UI (`web | h5 | mini-program | app | android | ios | harmonyos | desktop | pda`) and/or non-UI (`api | backend | cli | service | worker | sdk`); semicolon-separated. Optional `- UI mode:` overrides Stage 03 `baseline-manifest.json` (`design-first | design-prototype-reuse | requirements-direct | mixed | no-ui | inherit`).

- Target platforms: `<web; app; api>`
- UI mode: `inherit` <!-- optional override: design-first | design-prototype-reuse | requirements-direct | mixed | no-ui | inherit -->

| US ID | User role | Story/value | Related FLOW/NODE/BR | AC IDs | Status | Source/approval |
|---|---|---|---|---|---|---|
| US-001 | PENDING | PENDING | PENDING | AC-001 | DRAFT | PENDING |
| US-002 | PENDING | PENDING | PENDING | AC-002 | DRAFT | PENDING |

> When more than one platform is declared, each platform-specific behavior (permissions, offline/weak network, push/deep link, device capability, layout) needs its own AC or an explicit `N/A + reason`; do not assume Web behavior covers App/Android.

## Data Object Operations & Events

> Walk through every `DO-xxx` touched by this Change (against `docs/product/domain-model.csv` or `data-objects.csv`): evaluate Create, Read (list/detail/filter), Update, Delete/Void, Source, Destination, and Key events / state transitions. Fill touched cells with `AC-xxx` (and brief note if helpful); write `-` or `N/A` in untouched cells. If this Change touches no data objects, replace the table with a single line `N/A + reason`.

| DO ID | Data object | Create (C) | Read (R: list/detail) | Update (U) | Delete/Void (D) | Source | Destination | Key events / state transitions |
|---|---|---|---|---|---|---|---|---|
| DO-001 | PENDING | AC-001 | AC-001 | - | - | Manual entry (AC-001) | Downstream report (AC-002) | Status change / audit (AC-002) |

## Acceptance Criteria

> Use either the compact AC index table below (recommended; `specs/<capability>/spec.md` already holds full Given/When/Then Scenarios) OR expanded `### AC-001` subsections. `- Slice position:` (`entry | behavior | result`) is optional.

| AC ID | Scenario | Coverage / Edge Notes |
|---|---|---|
| AC-001 | `<spec Scenario title>` | permissions, empty values, boundaries, duplicate submission |

## Acceptance Walkthrough

1. AC-001 — PENDING

## Slice Budget

- AC count: 1
- Budget exception: N/A (write `<approver> — <reason>` only when AC count exceeds 30)
