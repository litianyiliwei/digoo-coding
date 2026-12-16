# Code Review Evidence

- Change ID: TODO
- Reviewer/tool: TODO
- Builder identity: TODO (must differ from Reviewer/tool; no Builder self-review)
- Review date/commit: TODO
- Review conclusion: TODO (`PASS` / `APPROVED` / `NO_BLOCKING_FINDINGS`; `FAIL`/`BLOCKED` cannot exit Stage 08)
- Findings: none

## Findings by severity

| Severity | File/line | Finding | Resolution/evidence | Status |
|---|---|---|---|---|
| TODO | TODO | TODO | TODO | Pending |

> If no findings, delete the data row and set `- Findings: none`. Allowed statuses: `fixed`/`resolved`/`closed`/`accepted`/`risk-accepted`/`n/a`/`none`.

## Spec compliance, security, data consistency, failure paths

> Record substantive review conclusions here (empty/placeholder text fails Stage 08). Reference machine evidence paths where applicable: `evidence/ui-wiring-check.json`, `evidence/backend-wiring-check.json`, `evidence/test-execution-check.json`, `evidence/smoke-check.json`, `evidence/static-analysis.json`. If DB migrations/init scripts are present, confirm idempotent required bootstrap/seed data (no plaintext production secrets).
> Review scope policy: R1 focuses deep review on high-risk surfaces (auth/session/token, permission & tenant/enterprise scope, state mutations, API contract boundaries, DB migrations/seeds) and spot-checks layout boilerplate; R2+ performs a **delta-only re-review** of flagged findings, regression tests, and touched diff.
> Mandatory review items:
> 1. **Frontend Referenced Fields, Collection Shape & Read-After-Write Parity (逐项对照与读写闭环)**: list each UI/API pair (`PAGE / element_id` | `operationId` | frontend referenced fields & shape | backend DTO/OpenAPI returned fields & shape | match/finding; confirm masked display fields are never used as mutation keys; for association/picker modals confirm read-after-write uses the same backing table, picker echoes existing bindings on open, and parent list refreshes from that same source; write `N/A + reason` if no UI/API).
> 2. **Zero Empty `catch`, No Default-Value Masking, Typed API DTOs & No Hardcoded Backend Response Literals**: explicitly confirm zero empty `catch` blocks, zero silently swallowed errors, no fallback defaults (`|| ''`, `?? []`, `|| 0`) masking missing/mismatched backend response fields, dedicated typed Request/Response DTO/VO classes (no raw `Map<String, Object>` business response builders and no direct DB `*DO`/`*PO`/`*Entity` controller exposure), and no hardcoded placeholder literals (`view.put("type", "PROJECT")`, `view.put("memo", "")`, DTO setters/builders, `Map.of(...)`) in backend response builders (reference `evidence/backend-wiring-check.json` PASS or N/A).
> 3. **Session State, Privilege Scope & Token Lifecycle Walkthrough (会话状态、权限边界与令牌生命周期走查)**: when the Change involves authentication, token replacement/scope, identity/tenant switching, role assignment, or protected (`x-permission` / `x-auth-state`) endpoints, walk through the AC journey end-to-end (`anonymous → login → transition/activate → protected call → expiry/logout`) and confirm token storage/replacement/clearing, unactivated-state rejection, privilege-scope boundaries (non-platform admin cannot assign platform roles), and full-set replacement on membership/permission updates; write `N/A + reason` if no auth/session/protected API is involved.

TODO

## Static analysis

> **Standard profile only** (when `docs/architecture/quality-gates.json` exists; in `lite` profile you may omit this table and reference `evidence/static-analysis.json` above). Copy rows verbatim from `evidence/static-analysis.json` ending with literal `exit 0`. If no quality gates, delete table and write `- Static analysis: N/A (no quality-gates.json)`.

| Stack | Tool | Command (from evidence) | Configs (path @ sha256) | Result | Exit code |
|---|---|---|---|---|---|
| frontend-web | eslint | `npx --no-install eslint --max-warnings 0 .` | `eslint.config.js @ <sha256>` | PASS | exit 0 |

Waived items (`waivers_applied`, or `none`):

| Waiver id | File | Rule | Approved by | Expires at |
|---|---|---|---|---|
| PENDING | PENDING | PENDING | PENDING | PENDING |

## Open-Source Implementation References

> **Standard profile only** (optional in `lite`). Record real `https://` GitHub/Gitee URLs consulted during implementation/testing, or `NONE + reason`.

| Repo / Example URL | Access Date | License | Implementation / Test Pattern Referenced | License & Contract Check |
|---|---|---|---|---|
| TODO | TODO | TODO | TODO | TODO |

## UI fidelity

> **Standard profile UI Changes only** (optional in `lite`; for no-UI Changes delete table and write `- UI fidelity: N/A (no UI)`). Copy `element_count` / `max_delta_px` verbatim from `evidence/figma-layout-check.json`; never use screenshots.

| PAGE | Design source reference | Assertion elements/max deviation | Layout evidence | Difference | Conclusion | Approver | Review method |
|---|---|---|---|---|---|---|---|
| PAGE-001 | `3:2` | `8 elements / 0.0px (tol 2px)` | `evidence/figma-layout-check.json#PAGE-001` | None | PASS | — | machine evidence sign-off |
