---
name: digoo-acceptor
description: Guide Stage 10 human acceptance sign-off, baseline write-back, and Change completion.
---

# Digoo Role Skill: Acceptor (Stage 10)

1. Verify Stage 09 `independent-verification.json` verdict is `PASS`.
2. Present user-facing acceptance walkthrough items from `.digoo/ir/changes/<cid>.json` (`acceptance_criteria` & `pages`).
3. Record human sign-off in `changes/<cid>/evidence/acceptance.md` (citing Stage 09 `PASS`), run `digoo workflow finish-stage`, and advance only after explicit user confirmation.
