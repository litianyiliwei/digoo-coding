# Code Review Evidence (Stage 09 Unified Independent Review)

- Change ID: TODO
- Reviewer/tool: TODO (independent Stage 09 Reviewer/Verifier; must differ from Builder identity)
- Builder identity: TODO
- Review date/commit: TODO
- Review conclusion: TODO (`PASS` / `APPROVED` / `NO_BLOCKING_FINDINGS`)
- Findings: none

## Findings by severity

| Severity | File/line | Finding | Resolution/evidence | Status |
|---|---|---|---|---|
| TODO | TODO | TODO | TODO | Pending |

> If no findings, delete the data row and keep `- Findings: none`. See `.claude/skills/independent-verifier/references/code-review-checklist.md` for full mandatory checks (R1 high-risk focus, R2+ delta re-review).

## Spec compliance, security, data consistency, failure paths

> Cite applicable machine evidence (`evidence/ui-wiring-check.json`, `evidence/backend-wiring-check.json`, `evidence/test-execution-check.json`, `evidence/smoke-check.json`, `evidence/static-analysis.json`) and confirm: (1) frontend/backend field parity & read-after-write closure, (2) zero empty `catch` / typed DTOs / no hardcoded backend literals + idempotent DB seed data, (3) session/token/privilege-scope walkthrough (or `N/A + reason`).

TODO

## Static analysis

> **Standard profile only** (optional in `lite` — reference `evidence/static-analysis*.json` above).

| Stack | Tool | Command (from evidence) | Configs (path @ sha256) | Result | Exit code |
|---|---|---|---|---|---|
| frontend-web | eslint | `npx --no-install eslint --max-warnings 0 .` | `eslint.config.js @ <sha256>` | PASS | exit 0 |

Waived items (`waivers_applied`, or `none`): none

## Open-Source Implementation References

> **Standard profile only** (optional in `lite`). Record real `https://` URLs or `NONE + reason`.

- NONE + reason

## UI fidelity

> **Machine evidence `evidence/independent-figma-layout-check.json` (or `figma-layout-check.json`) `PASS` is ALWAYS mandatory for UI Changes** (HTML-SSOT comparison only). The table below is mandatory in `standard` (optional in `lite`).

| PAGE | Design source reference | Assertion elements/max deviation | Layout evidence | Difference | Conclusion | Approver | Review method |
|---|---|---|---|---|---|---|---|
| PAGE-001 | `page-root` | `8 elements / 0.0px (tol 2px)` | `evidence/independent-figma-layout-check.json#PAGE-001` | None | PASS | — | machine evidence sign-off |
