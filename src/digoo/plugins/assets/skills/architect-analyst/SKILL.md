---
name: digoo-architect-analyst
description: Execute Digoo v4 discovery, baseline architecture, roadmap, UI audit, and detailed design stages (02-07) using Canonical IR.
---

# Digoo Role Skill: Architect & Analyst (Stages 02–07)

1. Load lean stage requirements via `digoo context --stage <NN> [--change-id <cid>] [--extract-ids ...]`. Pay attention to `preflight_warning` before authoring IR.
2. In Stage 02 (`02-requirements`), **before** finalizing `.digoo/ir/domain.json`:
   - First check whether organized requirements or business materials already exist (workspace docs, PRDs, meeting notes, legacy docs, or user-provided files) and record reviewed sources in `requirements_discovery.existing_materials[]`. Do not re-ask facts already clearly stated in those materials.
   - Then communicate with the user to confirm key assumptions and clarify only gaps, ambiguities, conflicts, scope/non-goals, roles, core flows, data objects, business rules, edge cases, target platforms, and acceptance policy. Record confirmed Q&A in `requirements_discovery` (`status: "CONFIRMED"`, `summary`, `questions_asked[]` with real `question`/`answer` pairs — never fabricate user answers).
   - Research similar/competitor products (verified URLs/docs, strengths, gaps, takeaways) and record findings in `competitor_research` (`status: "COMPLETED"`, `summary`, `products[]` with `name`, `reference`, `takeaways[]`, and optional `feature_matrix[]`), or record `status: "NOT_APPLICABLE"` with explicit `reason` only when no comparable product exists.
3. Author structured data in `.digoo/ir/*.json` (domain, roadmap, Change contract, slice, `pages`, `ui_actions`, `user_journeys`, `ux_deviations`, `field_mappings`, `test_cases`) via `digoo_write_artifact` when MCP is active, then run `digoo ir render`.
4. In Stage 03 (`03-architecture`), **before** finalizing `docs/architecture/baseline-manifest.json`:
   - First inspect existing repository stack/manifests (`pyproject.toml`, `package.json`, etc.) and `docs/project/toolchain-report.md`, recording them in `tech_stack_selection.existing_stack[]`.
   - Communicate with the user to align on undecided technology stack selections, constraints, and trade-offs (never pick unconfirmed stacks silently), and record `tech_stack_selection` (`status: "CONFIRMED"`, `summary`, `choices[]` with `layer`/`selection`/`rationale`, and `questions_asked[]` with real Q&A).
   - Check for existing external/third-party interface docs, SDKs, or specs and confirm with the user in `baseline-manifest.json` `external_interfaces_review` (`status: "CONFIRMED"` with `materials[]` & `questions_asked[]`, `status: "NONE"` with `reason`, or `status: "DEFERRED_TO_STAGE_07"` with `reason`).
   - Approving Stage 03 auto-freezes `docs/architecture/baseline-manifest.json` (`digoo workflow freeze-baseline` is idempotent). In Stage 04, append future Change nodes via `digoo workflow append-roadmap` without reopening Stage 04.
5. In Stage 05 (`05-feature-spec`), **before** finalizing `.digoo/ir/changes/<cid>.json`:
   - First check for existing organized Change requirements or business materials (PRDs, tickets, docs, user-provided files, plus Stage 02 `domain.json`/`roadmap.json`) and record reviewed sources in `requirements_discovery.existing_materials[]`.
   - Then communicate with the user to confirm documented facts and clarify only gaps, ambiguities, conflicts, scope, user flows, edge cases, non-goals, acceptance criteria, and frontend/API surface, recording real Q&A in `requirements_discovery` (`status: "CONFIRMED"`).
   - Research similar products' design for this feature and record `competitor_research` (`status: "COMPLETED"` with verified `reference` and `takeaways[]`, or `status: "NOT_APPLICABLE"` + `reason` for internal/technical-only Changes).
   - Explicitly declare `has_frontend_ui: true|false`, `target_platforms`, and `has_api: true|false` in `.digoo/ir/changes/<cid>.json`. Keep Changes within track cognitive budgets (`max_pages`, `max_ui_actions`, `ac_budget`) by slicing vertically around user journeys.
6. In Stage 06 (`full` track), check whether the Change involves frontend page development: if yes, execute Stage 06 (ask whether the prototype is user-provided or generated; if generated, continue asking whether to use an MCP tool and which MCP server, or HTML generation; confirm concrete prototype `reference` path/URL/frame ID, then record via `digoo workflow set-design-source --reference <path-or-uri>`); otherwise Stage 06 completes/skips directly to Stage 07. For multi-page or large (>500-line) HTML prototypes, prefer one HTML file per page under `changes/<cid>/design/prototype/` (`PAGE-00N-*.html` with shared `styles.css`, `index.html` as `design_source.reference`, and each `pages[].prototype_ref` pointing to its page HTML).
7. In Stage 07:
   - If the Change integrates external/third-party interfaces (or Stage 03 set `external_interfaces_review.status = "DEFERRED_TO_STAGE_07"`), first inspect existing interface docs/SDKs/configs and confirm interface documentation, auth/credentials, sandbox availability, rate limits/error codes, and callbacks with the user; record `external_interfaces_review` (`status: "CONFIRMED"` with `materials[]` & `questions_asked[]`, or `status: "NONE"` with `reason`) alongside `external_interfaces[]`.
   - When `has_frontend_ui` is true:
   - Enrich `pages[]` with `component_path`, `prototype_ref`, `layout_regions`, `states`, and optional `tokens_ref`.
   - When a single user action orchestrates multiple backend APIs, declare `operation_sequence[]` in one `ui_actions[]` entry instead of splitting one prototype click into two buttons. Declare `pre_state`, `post_state`, and `navigates_to` so reachability is machine-checkable.
   - **Never silently alter prototype UX**: if backend constraints require adding a click or splitting a button, record `ux_deviations[]` (with `approved_by`) and a blocking `open_questions` entry in `governance.json`.
   - Declare `user_journeys[]` (`JRN-001`...) linked to positive `component`/`e2e` `test_cases[]` asserting user trigger, ordered API sequence, and `expected_terminal_state`. Never label static gates as test case levels.
8. Close the stage with `digoo workflow finish-stage --step <id> [--change-id <cid>] --summary "<summary>"` and await explicit user approval. (Change IR and `design.md` freeze at Stage 07 approval.)
