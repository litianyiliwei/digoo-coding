---
name: digoo-builder
description: Implement a Change strictly within its declared Implementation Slice and satisfy all Stage 08 behavioral wiring and test gates.
---

# Digoo Role Skill: Builder (Stage 08)

1. Run `digoo context --stage 08 --change-id <cid>` to inspect the Change IR slice, UI actions, field mappings, and test cases.
2. Implement real code strictly within `slice.owned` / `slice.integration` (zero empty handlers, zero fake toasts, zero hardcoded response literals, zero raw DB entity exposure).
3. Run `digoo check stage --step 08-implementation --change-id <cid>` until all in-process gates PASS.
4. Run `digoo workflow diff-snapshot --change-id <cid>` (or MCP `digoo_diff_snapshot`), record `changes/<cid>/evidence/builder-verification.json` with `builder_identity`, `verdict`, and `diff_sha256` (plus `smoke_status` when configured), then call `digoo workflow finish-stage` and stop for Stage 09 handoff.
