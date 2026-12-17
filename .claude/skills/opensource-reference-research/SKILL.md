---
name: opensource-reference-research
description: Consults real public open-source repositories (GitHub/Gitee/registries) for architecture, feature design, or implementation idioms, recording real URLs, licenses, and adopt/reject decisions or explicit NONE + reason.
---

# Open-Source Reference Project Research (Method Skill)

Local method Skill invoked in Stages 03, 07, and 08 (mandatory real URL or `NONE + reason` in `standard` profile; on-demand in `lite`).

## Output Landing & Gates

| Stage | Artifact & Landing Section | Focus |
|---|---|---|
| 03 | `docs/architecture/technology-decisions.md#Open-Source Reference Projects` | Architecture style, tech stack, module layout, licenses |
| 07 | `openspec/changes/<change-id>/design.md#Open-Source Reference Projects` | Feature patterns, schema/indexes, contracts, reuse-vs-build |
| 08 | `openspec/changes/<change-id>/design/evidence/code-review.md#Open-Source Implementation References` | Idiomatic code/test patterns, license-safe adaptation |

- **Gate**: Enforced via `python scripts/check-stage.py --step <03|07|08> [--change-id <change-id>]`.

## Hard Red Lines
- Every cited repository must carry a real verified `https://` URL and access date (`YYYY-MM-DD`); never invent URLs, licenses, or code details from memory.
- If network search is unavailable when required, report `BLOCKED` and log in `docs/product/open-questions.md` rather than fabricating references.
- Never copy copyleft (e.g. GPL/AGPL) or license-incompatible code, and never adopt a pattern that violates a frozen baseline constraint without user approval/BCR.
- Write `NONE + reason` (naming queries tried and why none fit) only when genuine searching yields no suitable reference; do not create standalone research files.
