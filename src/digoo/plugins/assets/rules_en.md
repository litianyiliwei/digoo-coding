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
4. **Adaptive tracks & Stage 06 frontend UI check**:
   - Tracks: `full` (10 stages), `standard` (5 change stages), `micro` (3 change stages).
   - There is no UI mode concept. Stage 05 requirements MUST explicitly declare frontend page development (`has_frontend_ui: true|false`, `target_platforms`) and API surface (`has_api: true|false`) in `.digoo/ir/changes/<id>.json`.
   - Stage 06 (`06-ui-review`, `full` track) checks that declaration: if the Change involves frontend page development, execute Stage 06 (ask whether the prototype is `user-provided` or `generated`; if `generated`, continue asking `mcp` + `mcp_server` or `html`, record via `digoo workflow set-design-source`, and complete `ui-audit.md`); otherwise Stage 06 completes/skips directly to Stage 07.
   - Behavioral gates follow declarations: `ui-actions`/`ui-wiring` on `has_frontend_ui`; `openapi-schema`/`backend-wiring`/`field-consistency-*` on `has_api`.
   - Baseline & roadmap: Stage 03 approval auto-freezes the baseline (`digoo workflow freeze-baseline` is idempotent); Stage 10 baseline write-back uses `digoo workflow amend-baseline --action start|finish`; new roadmap entries use `digoo workflow append-roadmap`.
5. **Independent Stage 09**: Record `diff_sha256` in Stage 08 via `digoo workflow diff-snapshot --change-id <cid>`. Stage 09 (`09-independent-verify`) MUST run in an independent read-only session (`reviewer_identity != builder_identity`), verify live `diff_sha256`, and record `test_runs` on `full`/`standard` tracks.
6. **Agent red lines**: Never auto-install dependencies, commit, tag, push, release, or approve unresolved rules on behalf of owners.
