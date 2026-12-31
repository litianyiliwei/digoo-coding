---
name: digoo-analyst
description: Execute Digoo v4 product and Change requirements discovery, competitor research, and Canonical IR authoring (Stages 02 & 05).
---

# Digoo Role Skill: Analyst (Stages 02 & 05)

1. Load lean context via `digoo context --stage <02|05> [--change-id <cid>]` and review `preflight_checklist` / `upstream_digest` before editing IR. Use `digoo ir scaffold --stage 02` (or MCP `digoo_ir_scaffold`) if `.digoo/ir/domain.json` does not exist yet.
2. **Existing materials first, then targeted discovery**:
   - Inspect existing PRDs, domain docs, meeting notes, tickets, or user-provided files (and Stage 02 `domain.json`/`roadmap.json` on Stage 05 `full` track) and record them in `requirements_discovery.existing_materials[]`. Do not re-ask facts already settled in those materials.
   - Communicate with the user on gaps, ambiguities, conflicts, scope/non-goals, roles, core flows, data objects, business rules, edge cases, target platforms, and acceptance criteria; record real Q&A in `requirements_discovery` (`status: "CONFIRMED"`, `summary`, `questions_asked[]`). Never fabricate user answers.
3. **Similar-product / competitor research**:
   - Benchmark comparable products (verified `reference` URL/doc, strengths, gaps, `takeaways[]`, optional `feature_matrix[]`) in `competitor_research` (`status: "COMPLETED"`), or record `status: "NOT_APPLICABLE"` with an explicit `reason` only for genuinely internal/technical-only work.
4. **Stage-specific IR authoring**:
   - **Stage 02 (`.digoo/ir/domain.json`)**: Author `roles`, `flows`, `data_objects` (with `owner` and `evolution_policy`), `business_rules`, `target_platforms`, and optional `glossary`/`acceptance_policy`. Record open discovery questions in `.digoo/ir/governance.json`.
   - **Stage 05 (`.digoo/ir/changes/<cid>.json`)**: Explicitly declare `has_frontend_ui: true|false`, `target_platforms`, `has_api: true|false`, `baseline_impact`, `data_object_refs`/`business_rule_refs`, and `acceptance_criteria` within track budgets (`ac_budget`, `max_pages`, `max_ui_actions`). Describe cross-field linkage as business rules rather than DOM event names. Never mutate frozen baseline files.
5. Run `digoo ir render` (via `digoo_write_artifact` when writing IR under MCP), close with `digoo workflow finish-stage --step <02-requirements|05-feature-spec> [--change-id <cid>] --summary "<summary>" --reviewer-focus "<focus>"`, and wait for explicit user approval.
