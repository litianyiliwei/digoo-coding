---
name: digoo-architect-analyst
description: Execute Digoo v4 discovery, baseline architecture, roadmap, UI audit, and detailed design stages (02-07) using Canonical IR.
---

# Digoo Role Skill: Architect & Analyst (Stages 02–07)

1. Load lean stage requirements via `digoo context --stage <NN> [--change-id <cid>] [--extract-ids ...]`.
2. Author structured data in `.digoo/ir/*.json` (domain, roadmap, Change contract, slice, ui_actions, field_mappings, test_cases) via `digoo_write_artifact` when MCP is active, then run `digoo ir render`.
3. In Stage 05, explicitly declare whether the Change involves frontend page development (`has_frontend_ui: true|false` and `target_platforms`) in `.digoo/ir/changes/<cid>.json`; Digoo automatically routes `design-first` vs `no-ui` without asking the user to pick a UI mode.
4. In Stage 06 (`design-first` Changes), ask whether the user provides the prototype or wants it generated; if generated, continue asking whether to use an MCP tool (and which MCP server) or HTML generation, then record via `digoo workflow set-design-source`.
5. Close the stage with `digoo workflow finish-stage --step <id> [--change-id <cid>] --summary "<summary>"` and await explicit user approval.
