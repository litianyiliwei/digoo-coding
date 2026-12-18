# UI / Prototype Handoff Index & Requirements Consistency Review

- Change ID: `<change-id>`
- Target platforms: `<web>` (must match `design/user-stories.md` and `proposal.md`)
- Direct platforms: `N/A` <!-- optional for mixed mode: platforms built directly from requirements without Stage 06 visual design -->

> Internal visual artifact structure (HTML tags, CSS tokens, Figma/Pencil/MasterGo/Axure layout details) is owned by the design software / design Skill. Stage 06 records only this lightweight PAGE index, Requirements Coverage, and the 6-dimension Requirements-UI Consistency Review for user sign-off.
> `design/figma-layout.csv` is optional (only needed if you want Stage 09 advisory DOM geometry comparison).

## Design Source and Selection

- Design source status: APPROVED (`APPROVED` | `N/A` + `- Reason for no UI:` | `DIRECT_FROM_REQUIREMENTS` + `- Reason for skipping UI design:`)
- Design source: `<Design-to-HTML | Figma | Pencil | MasterGo | Axure | Prototype>`
- Design source input: `<prototype URL, file link, or local path such as design/ui-html/index.html>`
- Source selected/supplied by, date: `<name or role / YYYY-MM-DD>`

## PAGEs and Nodes

| PAGE ID | Platform | Design source ref | Notes / States |
|---|---|---|---|
| PAGE-001 | web | `<design/ui-html/web/PAGE-001.html or Figma/prototype URL/frame>` | default, loading, empty, error |

## Requirements Coverage

| Requirement | Type | Platform | PAGE / Block | States | Coverage | Evidence / notes |
|---|---|---|---|---|---|---|
| AC-001 | AC | web | PAGE-001 | default; error | FULL | `<prototype/design reference>` |
| US-001 | US | web | PAGE-001 | default | FULL | derived from AC-001 |

## Requirements-UI Consistency Check

- Overall consistency: `CONSISTENT` (`CONSISTENT` | `CONSISTENT_WITH_DIFFS` | `INCONSISTENT`)

| Dimension | Status | Findings / Discrepancy |
|---|---|---|
| Scope & Entry | CONSISTENT | All declared platforms and primary entry pages covered |
| Data & Fields | CONSISTENT | Required DO fields and formats present |
| Actions & Flow | CONSISTENT | Core controls and transitions match spec Scenarios |
| Business Rules & Boundaries | CONSISTENT | Key BR constraints and limits reflected |
| States & Exceptions | CONSISTENT | Default, loading, empty, and error states covered |
| Platform & Role | CONSISTENT | Role visibility and platform form factors aligned |

## Discrepancies & Decisions

<!-- Add UI-DIFF-### rows only when any dimension is PARTIAL/INCONSISTENT; omit or leave None when CONSISTENT -->
- Discrepancies: None

## UI Review

- UI review status: DRAFT (set to `APPROVED` or `APPROVED_WITH_DIFFS` after the user reviews the prototype and the 6-dimension consistency check)
- Reviewer: `<name or role>`
- Review date: `<YYYY-MM-DD>`
- Coverage review status: DRAFT (set to `APPROVED` or `APPROVED_WITH_DIFFS` after coverage review)
- Coverage reviewed by: `<name or role / YYYY-MM-DD>`
- Review evidence: `inline`
