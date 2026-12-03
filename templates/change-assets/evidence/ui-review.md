# UI Review Report & Requirements-UI Consistency Check

- Change ID: `<change-id>`
- Design source / HTML provenance: `Design-to-HTML` / `<User-provided HTML | AI-authored from requirements | Figma-to-HTML (AI conversion)>`
- Review entry: `design/ui-html/index.html`
- Reviewer: `<name or role>`
- Review date: `<YYYY-MM-DD>`
- UI review status: DRAFT (change to `APPROVED` only after the reviewer confirms the HTML review entry and the consistency check below)
- Overall consistency: PENDING (`CONSISTENT` | `CONSISTENT_WITH_DIFFS` | `INCONSISTENT`)

> Complete this report during Stage 06 (`06-figma-design-review`) by comparing Stage 05 requirements (`proposal.md`, `specs/<capability>/spec.md`, `design/user-stories.md`, and referenced `FLOW/NODE/DO/BR/ROLE` IDs) against Stage 06 UI artifacts (`design/ui-html/`, `design/figma-code/`, `design/figma-audit.md`). Inspect only the authored/project UI files themselves; do **not** read or traverse referenced third-party files or dependency directories (e.g., `node_modules/`, `vendor/`, `dist/`, `.venv/`, external libraries).
> Running the 6-dimension comparison and recording the result is mandatory. Documented differences (`CONSISTENT_WITH_DIFFS` or `INCONSISTENT` with recorded discrepancies) do **not** block the reviewer from marking `UI review status: APPROVED` when the differences are explicitly accepted.

## Requirements-UI Consistency Check

> Status values: `CONSISTENT` | `PARTIAL` | `INCONSISTENT` | `N/A` (every `N/A` row must state a concrete reason in `Findings / Discrepancy`).
> Every `PARTIAL` or `INCONSISTENT` row must record the concrete discrepancy and reference `UI-DIFF-###` in `## Discrepancies & Decisions` (and in `design/figma-audit.md` `## Differences and Pending Confirmation`).

| Dimension | Requirement Ref | UI Ref | Status | Findings / Discrepancy |
|---|---|---|---|---|
| Scope & Entry | `US-001`, `AC-001`, `FLOW-001` | `PAGE-001` (`ui-html/web/PAGE-001.html`) | CONSISTENT | All declared platforms, US/ACs, and flow entries are represented without unrequested scope creep |
| Data & Fields | `DO-001`, `AC-001` | `PAGE-001` (`login-form-card`) | CONSISTENT | Required/optional fields, units, and real copy match requirements |
| Actions & Flow | `AC-001` (When/Then) | `PAGE-001` (`login-submit`) | CONSISTENT | Primary/secondary actions, triggers, navigation transitions, and feedback match specs |
| Business Rules & Boundaries | `BR-001`, `AC-001` | `PAGE-001` | CONSISTENT | Validation hints, boundary constraints, and duplicate-submit guards are reflected |
| States & Exceptions | `AC-001` | `PAGE-001` (`## State Coverage`) | CONSISTENT | Default, loading, empty, error, permission-denied, and mobile offline states match or have explicit decisions |
| Platform & Role | `ROLE-001`, `Target platforms` | `PAGE-001`, `PAGE-003` | CONSISTENT | Role visibility/permissions and per-platform interaction differences match requirements |

## Discrepancies & Decisions

> When `- Overall consistency:` is `CONSISTENT` and there are no discrepancies, replace the data row below with `- Discrepancies: None`.
> When any dimension is `PARTIAL` or `INCONSISTENT`, list every discrepancy here and mirror it in `design/figma-audit.md` `## Differences and Pending Confirmation`.

| Diff ID | Dimension | Requirement vs UI | Impact | Decision / Disposition |
|---|---|---|---|---|
| UI-DIFF-001 | `<Dimension>` | `<Requirement expectation vs actual UI>` | `<Low / Medium / High + impact>` | `<Accepted by reviewer / Fixed in HTML / Deferred to Stage 07>` |

## Review Sign-off

- Consistency check executed by: `<agent / reviewer>` on `<YYYY-MM-DD>`
- Reviewer decision: `<APPROVED | APPROVED_WITH_DIFFS | CHANGES_REQUESTED>`
- Reviewer notes: `<confirmation of HTML review entry, Requirements-UI consistency result, and accepted discrepancies if any>`
