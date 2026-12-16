# Stage 08 Reference: Independent Code Review Checklist

> Load this reference **only** when executing Phase 3 as the **independent Reviewer** (separate context from Builder; `Reviewer/tool != Builder identity`; never inherit Builder chat history).

## Division of Labor with Stage 09
- Focus on static semantic, security, and contract review consuming Builder's machine JSON evidence (`ui-wiring-check.json`, `backend-wiring-check.json`, `test-execution-check.json`, `smoke-check.json`; plus `static-analysis.json` and `figma-layout-check.json` in `standard` profile).
- Do **not** re-run the full test/static suite here; independent black-box re-execution belongs to Stage 09 Verifier.

## Risk-Tiered Review & Delta Re-Review
- **R1 (Initial review)**: prioritize deep line-by-line review on high-risk surfaces (auth/session/token filters, permission & tenant/enterprise scope guards, state mutations, API contract boundaries, DB migrations/seeds) and spot-check standard layout/CSS boilerplate.
- **R2+ (Re-review after fixes)**: perform a **delta-only re-review**—verify only previously flagged blocking findings, their regression tests, and files touched since the prior round; never re-audit untouched files from scratch.

## Mandatory Checks (`## Spec compliance, security, data consistency, failure paths`)
Any violation below is a **blocking** finding:

1. **Frontend Referenced Fields, Collection Shape & Read-After-Write Parity (逐项对照与读写闭环)**:
   - When UI/API are involved, verify item-by-item that every field name, nesting, and collection shape (e.g., flat `parentId` array vs. nested `children` tree) referenced in frontend templates/stores/adapters matches the backend DTO/serializer, `api/openapi.yaml`, and `design/ui-actions.csv` (`response_fields`).
   - **Masked-field round-trip safety**: edit/re-enable mutations must key on primary ID + explicit target status, never on masked display fields (e.g., `138****0001`).
   - **Read-after-write & modal echo closure**: when a mutation writes to a join/association table (e.g., `org_member`/`role_permission`/`data_grant`), the read endpoint must return those persisted IDs, the picker modal must pre-check existing bindings on open (never resetting to `[]`), and post-save refresh must re-render from that same backing source rather than filtering an unrelated column.
2. **Zero Empty `catch`, No Default-Value Masking & No Hardcoded Backend Response Literals (禁止空 catch / 默认值掩盖 / 后端硬编码响应字面量)**:
   - Verify there are no empty `catch {}` blocks, no silently swallowed API/IO failures, and no fallback defaults (`|| ''`, `?? []`, `|| 0`, silent `?.` fallbacks) hiding missing/renamed backend contract fields; failures must surface via declared `feedback` / error handlers.
   - Verify backend APIs use dedicated typed Request/Response DTO/VO classes matching `api/openapi.yaml` (never raw `Map<String, Object>` business response builders and never direct DB `*DO`/`*PO`/`*Entity` controller exposure), verify response/view builders (`Map.put`, `Map.of`/`Map.entry`, DTO/VO setters & builders, dict/map subscripts) read every OpenAPI business field from persisted domain objects / DB query projections / real computed values instead of hardcoding placeholder literals (e.g., `view.put("type", "PROJECT")`, `view.put("memo", "")`), and confirm `backend-wiring-check.json` is `PASS` (or `N/A` when no HTTP API).
3. **Session State, Privilege Scope & Token Lifecycle Walkthrough (会话状态、权限边界与令牌生命周期走查)**:
   - When auth, token scope/replacement, identity/tenant switching, role assignment, or protected (`x-permission` / `x-auth-state`) endpoints are involved, walk through the AC journey end-to-end: unactivated-state rejection, token replacement/clearing, non-platform admin blocked from assigning platform-scoped roles, and full-set replacement on membership/permission updates so removals take effect.

## Gate
- Write `openspec/changes/<change-id>/design/evidence/code-review.md` (from `templates/change-assets/evidence/code-review.md`; in `standard` profile include `## Static analysis`, `## UI fidelity`, and `## Open-Source Implementation References`).
- Verify with `python scripts/check-code-review.py --change <change-id> --strict`.
