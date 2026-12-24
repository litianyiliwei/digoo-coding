---
name: digoo-orchestrator
description: Determine the single safe next Digoo v4 workflow stage via CLI or MCP and route to the right role skill.
---

# Digoo Role Skill: Orchestrator

1. Call `digoo_next_step` (MCP) or `digoo next-step` (CLI).
2. Inspect pending approvals, blockers, and runnable project/Change lanes.
3. Call `digoo_context` (or `digoo context --stage <NN> [--change-id <cid>]`) for the selected stage.
4. Route to the stage's `role_skill` (`architect-analyst`, `builder`, `independent-verifier`, or `acceptor`). Never skip approvals or edit `.digoo/state/**`.
