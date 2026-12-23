# Stage 09 Reference: Unified Independent Code Review Checklist

> Loaded by the **unified Stage 09 Independent Reviewer & Verifier** (separate read-only session from Stage 08 Builder; `Reviewer/Verifier identity != Builder identity`; never inherit Builder chat history). Applies under **unified** governance.

## Scope & Risk-Tiered Review
- **Unified ownership**: Perform both deep static/semantic code review (`design/evidence/code-review.md`) and independent black-box verification (`independent-verification.json` / `independent-verification-report.md`) in one independent session. Also review and approve any pending entries in `design/footprint-delta.json` before `digoo check change-footprint --verify`.
- **R1 (Initial review)**: Prioritize deep line-by-line review on high-risk surfaces (auth/session/token filters, permission & tenant/enterprise scope guards, state mutations, API contract boundaries, DB migrations/seeds) and spot-check standard boilerplate.
- **R2+ (Re-review after fixes)**: Perform a **delta-only re-review**—verify only previously flagged blocking findings, their regression tests, and files touched since the prior round.

## Mandatory Checks (`## Spec compliance, security, data consistency, failure paths`)
Any violation below is a **blocking** finding:

1. **Frontend Referenced Fields, Collection Shape & Read-After-Write Parity (逐项对照与读写闭环)**:
   - Verify item-by-item that every field name, nesting, and collection shape (e.g., flat `parentId` array vs. nested `children` tree) referenced in frontend templates/stores/adapters matches the backend DTO/serializer, `api/openapi.yaml`, and `design/ui-actions.csv` (`response_fields`).
   - **Masked-field round-trip safety**: edit/re-enable mutations must key on primary ID + explicit target status, never on masked display fields (e.g., `138****0001`).
   - **Read-after-write & modal echo closure**: mutations writing to join/association tables must be returned by read endpoints, picker modals must pre-check existing bindings on open, and post-save refresh must re-render from that same backing source.
2. **Zero Empty `catch`, No Default-Value Masking, Typed DTOs & No Hardcoded Backend Literals**:
   - Confirm zero empty `catch {}` blocks, zero silently swallowed failures, and zero fallback defaults (`|| ''`, `?? []`, `|| 0`) masking missing/renamed backend contract fields; failures must surface via declared `feedback`.
   - Confirm backend APIs use dedicated typed Request/Response DTO/VO classes matching `api/openapi.yaml` (no raw `Map<String, Object>` business payloads, no direct DB `*DO`/`*PO`/`*Entity` controller exposure, and no hardcoded placeholder literals in response builders; confirm `backend-wiring-check.json` PASS).
3. **Session State, Privilege Scope & Token Lifecycle Walkthrough**:
   - When auth, token scope/replacement, identity/tenant switching, role assignment, or protected (`x-permission` / `x-auth-state`) endpoints are involved, walk through the AC journey end-to-end (unactivated-state rejection, token replacement/clearing, privilege-scope isolation, full-set replacement on membership/permission updates).
4. **Shared-Contract Evolution, Real-Producer Fixtures & Boundary Policy (`DO`/`DF`/`BR`)**:
   - When the diff touches shared tables/columns, JSON/BLOB payloads, MQ/event bodies, shared configs/cache keys, or multi-writer `DO-xxx`/`DF-xxx`, confirm real writers/readers were enumerated repo-wide (no single-shape assumption on shared columns) and any `COMPATIBLE_EXTEND` / `BREAKING_CHANGE` was written back to the baseline (or escalated via `BASELINE_CHANGE_REQUIRED`).
   - Confirm tests exercise real producer serialization round-trips and/or sourced golden snapshots (covering other-producer and legacy/unknown/missing-field shapes) rather than only unsourced hand-crafted simplified JSON.
   - Confirm boundary discipline: persisted/async/config deserialization uses **Tolerant Reader** (never raw primitives failing on evolved optional fields), while live internal API DTOs stay **Fail-Fast** (no silent fallback masking drift).

## Gate
- Author `openspec/changes/<change-id>/design/evidence/code-review.md` (from `digoo template show change-assets/evidence/code-review.md`; optional `## Static analysis`, `## UI fidelity`, and `## Open-Source Implementation References` tables are validated strictly when present, while machine JSON evidence is always HARD).
- Verified automatically by `digoo check stage --step 09 --change-id <change-id>` (which runs `digoo check code-review --strict`, `digoo check change-footprint --verify`, and `digoo check independent-verification`).
