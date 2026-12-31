---
name: digoo-orchestrator
description: Determine the single safe next Digoo v4 workflow stage via CLI or MCP, honor session boundaries, and route to the stage's focused role skill.
---

# Digoo Role Skill: Orchestrator (Stage 01 & Routing)

1. Call `digoo_next_step` (MCP) or `digoo next-step` (CLI) to inspect pending approvals, blockers, and runnable project/Change lanes.
2. Check `session_boundary` (`fresh_recommended` / `fresh_required` for Stage 09): advise starting a clean session before loading a new stage when recommended or required.
3. Call `digoo_context` (or `digoo context --stage <NN> [--change-id <cid>]`) and route to the stage's `role_skill` (`analyst`, `architect`, `ui-reviewer`, `designer`, `builder`, `independent-verifier`, or `acceptor`).
4. For Stage 01 (`01-bootstrap`), verify real local tool versions in `docs/project/toolchain-report.md` (zero placeholders), confirm track/goals in `AGENTS.md`, run `digoo workflow finish-stage --step 01-bootstrap --summary "<summary>" --reviewer-focus "<focus>"`, and wait for approval. Never edit `.digoo/state/**`, `.digoo/events/**`, or `.digoo/evidence/**`.
