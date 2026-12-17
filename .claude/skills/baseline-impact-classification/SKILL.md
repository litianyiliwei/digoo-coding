---
name: baseline-impact-classification
description: Classifies each Change item against the frozen project baseline as CHANGE_ONLY, BASELINE_CHANGE_REQUIRED, BASELINE_UPDATE_AFTER_ACCEPTANCE, or N/A; enforces baseline-governance bindings and write-back boundaries.
---

# Baseline Impact Classification (Method Skill)

Local method Skill invoked inside Stages 05, 07, and 10; the active stage Skill/Prompt owns output paths and handoff.

## Classification & Landing

| Classification | When to Use | Action |
|---|---|---|
| `CHANGE_ONLY` | Feature-local behavior, endpoint, page, migration, or test | Keep in Change (compact card allowed in `lite`) |
| `BASELINE_CHANGE_REQUIRED` | Modifies or backports cross-feature rules, shared aspects (auth/401/envelope/audit/tenant), core domain, or global gates | Propose BCR/ADR; `baseline-governance.py open-amendment`; block affected work until approved |
| `BASELINE_UPDATE_AFTER_ACCEPTANCE` | Reusable cross-feature decision deferred until verified | Record now; write back only after Stage 10 approval |
| `N/A` | No baseline impact | Must include explicit reason |

- **Landing**: Stage 05 → `design/baseline-impact.md#5. Change Ownership Classification` + `baseline-governance.py init-binding`; Stage 07 → `#8. Conclusion and Gates` (`NO_IMPACT`/`REBASE_REQUIRED`) + design evidence in `baseline-binding.json`; Stage 10 → `#8. Conclusion and Gates` + `acceptance_verification`.
- **Gate**: Enforced via `python scripts/check-stage.py --step <05|07|10> --change-id <change-id>`.

## Hard Red Lines
- Never edit `docs/architecture/baseline-manifest.json`, `constraint-registry.json`, or frozen baseline files directly during a Change.
- Never approve a baseline amendment or exception on the owner's behalf, and never silently bypass a conflict (classify conservatively as `BASELINE_CHANGE_REQUIRED` and log in `open-questions.md`).
- Never write back `BASELINE_UPDATE_AFTER_ACCEPTANCE` items before explicit Stage 10 user approval.
