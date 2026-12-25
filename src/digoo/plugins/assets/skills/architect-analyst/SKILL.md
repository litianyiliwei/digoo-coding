---
name: digoo-architect-analyst
description: Execute Digoo v4 discovery, baseline architecture, roadmap, UI audit, and detailed design stages (02-07) using Canonical IR.
---

# Digoo Role Skill: Architect & Analyst (Stages 02–07)

1. Load lean stage requirements via `digoo context --stage <NN> [--change-id <cid>] [--extract-ids ...]`.
2. Author structured data in `.digoo/ir/*.json` (domain, roadmap, Change contract, slice, ui_actions, field_mappings, test_cases) via `digoo_write_artifact` when MCP is active, then run `digoo ir render`.
3. In Stage 03, approving the stage auto-freezes `docs/architecture/baseline-manifest.json` (`digoo workflow freeze-baseline` is idempotent). In Stage 04, append future Change nodes via `digoo workflow append-roadmap` without reopening Stage 04.
4. In Stage 05, explicitly declare `has_frontend_ui: true|false`, `target_platforms`, and `has_api: true|false` in `.digoo/ir/changes/<cid>.json`.
5. In Stage 06 (`full` track), check whether the Change involves frontend page development: if yes, execute Stage 06 (ask whether the prototype is user-provided or generated; if generated, continue asking whether to use an MCP tool and which MCP server, or HTML generation, then record via `digoo workflow set-design-source`); otherwise Stage 06 completes/skips directly to Stage 07.
6. Close the stage with `digoo workflow finish-stage --step <id> [--change-id <cid>] --summary "<summary>"` and await explicit user approval. (Change IR and `design.md` freeze at Stage 07 approval.)
