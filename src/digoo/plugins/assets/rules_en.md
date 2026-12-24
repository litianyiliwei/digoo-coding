# Digoo v4 Workflow Rules (v{{version}})

> Delivered by `digoo plugin install` (CLI: `digoo version`, MCP: `digoo mcp`).
> If `digoo` is missing, stop and ask the user to install `digoo-workflow-v4` (`v{{version}}`).

## Core Operating Protocol

1. **Always check state via tool/CLI**: Run `digoo next-step` (or MCP `digoo_next_step`) to select one safe runnable stage, then `digoo context --stage <NN>` (or MCP `digoo_context`) to load lean inputs, declarative gates, and precision IR slices.
2. **Canonical IR first**: Write structured requirements, roadmap, and Change contracts into `.digoo/ir/*.json`, then run `digoo ir render` (or MCP `digoo_ir_render`) to generate human-readable Markdown views. Never invent ad-hoc scripts to bypass gates.
3. **Stage boundary & review discipline**:
   - Never mutate `.digoo/state/**` or `.digoo/events/**` directly.
   - Prefer MCP `digoo_write_artifact` (or respect `digoo guard` hooks) so stage boundaries are enforced uniformly across every agent.
   - End a stage atomically with `digoo workflow finish-stage --step <id> [--change-id <cid>] --summary "<summary>"`, fill `## Reviewer Focus`, and **end the turn**.
   - Advance ONLY after explicit user approval via `digoo workflow approve --step <id> --approver "<user>" --transition`.
4. **Adaptive tracks & automatic UI routing (`design-first` / `no-ui`)**:
   - Tracks: `full` (10 stages), `standard` (5 change stages), `micro` (3 change stages).
   - No manual UI-mode selection is required. Requirements MUST explicitly declare whether a Change involves frontend page development (`has_frontend_ui: true|false` and `target_platforms` in `.digoo/ir/changes/<id>.json`): frontend page Changes automatically route to `design-first`, otherwise `no-ui`.
   - In Stage 06 (`design-first` Changes), explicitly ask whether the user provides the prototype (`user-provided`) or wants it generated (`generated`); if generated, continue asking whether to use an MCP tool (`mcp` + `mcp_server`) or HTML generation (`html`), and record via `digoo workflow set-design-source`.
   - Behavioral UI gates (`ui-actions`, `ui-wiring`) are HARD for `design-first` Changes; Stage 06 and all UI gates auto-skip for `no-ui` Changes.
5. **Independent Stage 09**: Stage 09 (`09-independent-verify`) MUST run in an independent read-only session (`reviewer_identity != builder_identity`).
6. **Agent red lines**: Never auto-install dependencies, commit, tag, push, release, or approve unresolved rules on behalf of owners.
