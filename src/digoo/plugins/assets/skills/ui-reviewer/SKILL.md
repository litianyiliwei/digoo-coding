---
name: digoo-ui-reviewer
description: Execute Digoo v4 Stage 06 UI prototype provenance confirmation, grouped-checklist requirements reconciliation, and UI audit.
---

# Digoo Role Skill: UI Reviewer (Stage 06)

1. Load lean context via `digoo context --stage 06 --change-id <cid>` and inspect `preflight_checklist` & `upstream_digest`. (If `has_frontend_ui` is `false`, Stage 06 auto-skips to Stage 07.)
2. **Confirm prototype provenance & split large HTML**:
   - Ask the user whether the prototype is `user-provided` or `generated`; if `generated`, ask whether to use `mcp` (plus which `mcp_server`) or `html`, then confirm the concrete `reference` (local path, URL, or frame ID) and record it via `digoo workflow set-design-source`.
   - For multi-page or oversized (>500 lines / >30KB) HTML prototypes, split into per-page files under `changes/<cid>/design/prototype/PAGE-00N-*.html` with shared `styles.css`, set `index.html` as `design_source.reference`, and point each `pages[].prototype_ref` to its page file so Stages 08–09 can slice context cleanly.
   - Stage 06 prototype HTML is the **authoritative UI source of truth** for Stages 08 & 09 (DOM, CSS, copy, and all states including non-primary/error states).
3. **Mandatory prototype-vs-requirements reconciliation (blocking gate)**:
   - Compare the finished prototype against Stage 05 `.digoo/ir/changes/<cid>.json` / `proposal.md` and Stage 02 `.digoo/ir/domain.json` (flows, roles, pages/actions, fields, business rules, states/edge cases, ACs).
   - If ANY discrepancy exists, present them to the user as a **grouped numbered checklist** with concrete options and recommended defaults (so the user can confirm in one reply; never guess, waive, or defer to Stage 07/08). Record each discrepancy and its confirmed decision individually in IR, apply the agreed change (`UPDATE_PROTOTYPE`, `UPDATE_REQUIREMENTS` + `digoo ir render --change-id <cid>`, or `UPDATE_BOTH`), and re-verify until completely consistent.
   - Record `prototype_consistency_review` (`status: "CONSISTENT"`, `checked_against[]`, `summary`, `discrepancies[]` with every item `status: "RESOLVED"`) in `.digoo/ir/changes/<cid>.json`.
4. Complete `changes/<cid>/design/ui-audit.md` (`PAGE-00N` index + Requirements-UI Consistency Check), run `digoo workflow finish-stage --step 06-ui-review --change-id <cid> --summary "<summary>" --reviewer-focus "<focus>"`, and wait for explicit user approval.
