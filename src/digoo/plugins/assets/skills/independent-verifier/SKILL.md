---
name: digoo-independent-verifier
description: Perform independent read-only code review and behavioral verification in Stage 09 (reviewer != builder).
---

# Digoo Role Skill: Independent Verifier (Stage 09)

1. Run in a separate read-only session (`reviewer_identity != builder_identity`).
2. Re-run `digoo check stage --step 09-independent-verify --change-id <cid>` to verify footprint, UI/backend wiring, and field consistency independently.
3. Audit shared-contract (`DO`/`DF`) boundaries (Tolerant Reader for persisted/async/config vs Fail-Fast for live internal APIs).
4. Write `changes/<cid>/evidence/independent-verification.json` (`verdict: "PASS" | "FAIL"`, `builder_identity`, `reviewer_identity`, live `diff_sha256` from `digoo workflow diff-snapshot`, and `test_runs` on `full`/`standard` tracks) and `.md`, run `digoo workflow finish-stage`, and wait for user approval.
