---
name: competitor-research
description: Confirms same-category/competitor products with the user, verifies real public sources, compares against project IDs, and requires explicit user confirmation for any major deviation.
---

# Competitor / Similar-Product Research (Method Skill)

Local method Skill invoked in Stage 02 (mandatory in `standard` profile, optional in `lite`), with targeted refreshes in Stages 03/05 only when decisions depend on it.

## Output Landing & Gate
- **Artifact**: `docs/product/reference-research.md` (Sections 1–7 + `## 9. Similar Product Deviation Confirmation`, tying comparisons to `FLOW`/`NODE`/`DO`/`BR`/`NFR`). Never create a separate research file.
- **Gate**: `python scripts/check-reference-research.py --strict` (automatically run by `check-stage.py --step 02` in `standard` profile).

## Hard Red Lines
- Confirm the product landscape with the user first. When reference products exist, include ≥ 1 **same-category** product and ≥ 2 rows in Section 9; if none exist, write `NONE + reason` and mark Section 9 `N/A + reason`.
- Every claim requires a real `http(s)` URL and access date (`YYYY-MM-DD`); if no network access exists when required, mark `BLOCKED` in `docs/product/open-questions.md`—never substitute model memory.
- Stop on any **major deviation** (`重大偏差` / `major`): present it to the user and record explicit confirmation (`用户已确认` / `confirmed`, confirmer, date); never self-approve or treat silence as consent.
