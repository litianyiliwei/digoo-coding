---
name: opensource-reference-research
description: Open-source reference project research on GitHub, Gitee, and similar platforms. Searches real public repositories with similar architecture or functionality, evaluates license/activity/patterns, records adopt/reject decisions, and enforces real URLs or explicit NONE + reason.
---

# Open-Source Reference Project Research

This is a local **method Skill**: it is invoked inside a workflow stage and does not own a stage or create stage artifacts on its own. The stage Skill/Prompt remains the authority for output paths, review, and gates.

## When to Use

- **Stage 03 (`03-project-architecture-baseline`, 总体设计, mandatory)**: before finalizing overall architecture and technology decisions, search GitHub, Gitee, or similar open-source hosting platforms for projects with comparable system goals or architecture. Focus on **overall architecture style, tech stack combinations, domain/module/package layout, deployment/engineering conventions, and license compatibility**.
- **Stage 07 (`07-detailed-design`, 详细设计, mandatory)**: before finalizing a Change's detailed design, search GitHub, Gitee, or similar platforms for open-source projects or libraries implementing the same or similar feature. Focus on **feature-level module structure, data models/indexes, API/interface contracts, state machines/algorithms, edge-case handling, and reuse-vs-build trade-offs**.
- **Stage 08 (`08-implementation-orchestrator`, 代码开发, mandatory)**: during implementation and testing, consult the open-source references recorded in Stage 03/07 and search GitHub, Gitee, or official library repositories/examples when implementing concrete code paths, edge cases, library integration, or automated tests. Focus on **idiomatic implementation patterns, error/concurrency handling, test fixtures/doubles, performance/security coding details, and license-safe adaptation** without violating the approved Stage 07 design or Change slice.
- Do not use it to replace business/product competitor research (Stage 02 `competitor-research`), user interviews, or frozen baseline constraints.

## Inputs

- **Stage 03**: `docs/product/BASELINE-BRIEF.md`, `docs/product/reference-research.md`, target platforms, NFRs, and tech-stack constraints from the architecture interview.
- **Stage 07**: `openspec/changes/<change-id>/proposal.md`, `design/user-stories.md`, `specs/<capability>/spec.md`, `docs/architecture/technology-decisions.md`, and `docs/architecture/code-layout.json`.
- **Stage 08**: `openspec/changes/<change-id>/design.md` (`### Open-Source Reference Projects`), `tasks.md`, `design/test-cases.csv`, and `docs/architecture/technology-decisions.md` (`## Open-Source Reference Projects`).
- Internet search / fetch tools (`WebSearch`/`WebFetch` or the host's real equivalent). When no network capability exists, mark **BLOCKED** and record in `docs/product/open-questions.md`; never fabricate repository URLs, stars, licenses, or code details from model memory.

## Procedure

1. **Formulate targeted search queries.** Derive concrete queries from the project's domain/architecture (Stage 03) or the Change's specific capability/feature (Stage 07) across GitHub, Gitee, or domain-specific registries (npm, PyPI, Maven Central, Go pkg, crates.io).
2. **Search and inspect real repositories.** Retrieve real public repositories and inspect their README, directory/module layout, architecture docs, key source files, recent commit activity, and `LICENSE`. Record the exact `https://` repository URL and access date (`YYYY-MM-DD`).
3. **Evaluate along stage-appropriate dimensions.**
   - **Stage 03 (总体设计)**: overall architecture style, tech stack & key libraries, domain/module boundaries, deployment & observability conventions, maintenance activity, and license compatibility (e.g., MIT/Apache-2.0 vs. GPL/AGPL risks).
   - **Stage 07 (详细设计)**: feature implementation patterns, data schema/indexes, API/event contracts, concurrency/idempotency/failure-path handling, reuse (dependency) vs. custom implementation trade-offs, and license constraints.
   - **Stage 08 (代码开发)**: concrete code idioms, library integration examples, edge-case/error-path implementations, test cases/fixtures, and license-safe adaptation (never copy-paste copyleft code; never introduce unapproved dependencies or break Stage 07 contracts).
4. **Handle genuine absence explicitly.** If thorough searching finds no suitable open-source reference (e.g., strictly proprietary domain protocol or trivial internal glue Change), write `NONE + reason` (including the search queries tried and why none fit). Never silently skip or leave placeholder text.
5. **Land the findings into the stage artifact.**
   - **Stage 03**: write into `docs/architecture/technology-decisions.md` under `## Open-Source Reference Projects`. Cross-reference adopted libraries into `### Third-Party Library Licenses` and any architectural trade-offs into `## Selection and Reasons` / ADRs.
   - **Stage 07**: write into `openspec/changes/<change-id>/design.md` under `### Open-Source Reference Projects` (inside `## Design Decisions`). Cross-reference adopted patterns or libraries into `### Key Decisions and Trade-offs` and `design/interface-catalog.csv` / `io-catalog.csv` as applicable.
   - **Stage 08**: write into `openspec/changes/<change-id>/design/evidence/code-review.md` under `## Open-Source Implementation References` (recording the real `https://` repository/example URLs consulted during coding—including any carried forward from Stage 07—what code/test pattern was adapted, and license compliance; or `NONE + reason`).
   - Do not create a separate standalone research file.
6. **Check license and baseline conflicts.** If a referenced project's license is incompatible with the project's distribution model (e.g., copyleft GPL/AGPL) or adopting a pattern would break a frozen baseline constraint, flag it explicitly and require user decision (or BCR/ADR) rather than adopting silently.
7. **Run the stage gate.**
   - Stage 03: `python scripts/check-architecture-baseline.py --strict`
   - Stage 07: `python scripts/check-design-sections.py --change <change-id>`
   - Stage 08: `python scripts/check-code-review.py --change <change-id> --strict`
8. **Record method evidence.** Add a `methods` entry for `opensource-reference-research` in the stage evidence JSON with the real evidence path and `<artifact>#<heading>` landing section.

## Output Landing by Stage

| Stage | Artifact | Landing section |
|---|---|---|
| 03 | `docs/architecture/technology-decisions.md` | `## Open-Source Reference Projects` |
| 07 | `openspec/changes/<change-id>/design.md` | `### Open-Source Reference Projects` |
| 08 | `openspec/changes/<change-id>/design/evidence/code-review.md` | `## Open-Source Implementation References` |

## Quality and Safety Boundaries

- Every referenced repository must have a real `https://` URL and access date (`YYYY-MM-DD`); never invent repositories, URLs, or implementation details from memory.
- No network capability means **BLOCKED**, recorded in `docs/product/open-questions.md`; do not pass the stage with fabricated references.
- Never copy-paste copyleft or license-incompatible code; record license checks explicitly.
- Do not create an OpenSpec Change, write business code, or bypass frozen baseline constraints from this Skill.
- `NONE` / `N/A` is valid only with a non-placeholder reason stating what queries were searched and why no open-source reference applies.

## Evidence

```json
{
  "skill": "opensource-reference-research",
  "mode": "stage-scoped",
  "artifact_section": "docs/architecture/technology-decisions.md#Open-Source Reference Projects",
  "evidence": "workflow/evidence/project/03-project-architecture-baseline.json"
}
```
