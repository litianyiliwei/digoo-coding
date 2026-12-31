# Digoo v4 Workflow Rules (v{{version}})

> Delivered by `digoo plugin install` (CLI: `digoo version`, MCP: `digoo mcp`). If `digoo` is missing, stop and ask the user to install `digoo-workflow-v4` (`v{{version}}`).

## Core Invariants

1. **Engine-driven & focused context**: Always run `digoo next-step` (or `digoo_next_step`) to select the single safe stage, then `digoo context --stage <NN> [--change-id <cid>]` (or `digoo_context`) to load lean stage contracts and slices. Load ONLY the active stage's `role_skill`, and use `--journey-id`, `--page-id`, `--op-id`, `--ac-id`, or `--extract-ids` to keep context tight.
2. **Session boundaries & independent review**: Follow `session_boundary` hints from `next-step` / `context`. Stage 09 (`09-independent-verify`) is `fresh_required` and MUST run in an independent read-only session (`reviewer_identity != builder_identity`, never edit business source files).
3. **Canonical IR first**: Author requirements, roadmap, governance constraints, and Change contracts in `.digoo/ir/*.json`, then run `digoo ir render` (or `digoo_ir_render`). Never write ad-hoc scripts to bypass gates.
4. **Stage boundaries & approval stops**:
   - Never mutate `.digoo/state/**`, `.digoo/events/**`, or `.digoo/evidence/**` directly; prefer MCP `digoo_write_artifact` (or respect `digoo guard` hooks).
   - End every stage atomically with `digoo workflow finish-stage --step <id> [--change-id <cid>] --summary "<summary>" --reviewer-focus "<focus>"` (never edit `.digoo/evidence/**` manually), post a concise approval card in chat (outcome, key changes, risks, decisions needed, and the `approve` command), and **end the turn**. Advance ONLY after explicit user approval via `digoo workflow approve --step <id> --approver "<user>" --transition`.
5. **Truthfulness & real-verification red lines**:
   - Inspect existing repository docs, code, and fixtures first, then align with the user on undecided requirements, architecture choices, prototype discrepancies, and any missing real-environment config or desensitized test data — never fabricate user answers or guess values.
   - Never substitute static gates, unit/util tests, or stubs/mocks/fakes for real `component`/`e2e` behavior tests or Stage 09 real-environment verification; never commit raw secrets or sensitive production data into evidence JSON.
6. **Agent red lines**: Never auto-install dependencies, commit, tag, push, release, or approve unresolved rules on behalf of owners.
