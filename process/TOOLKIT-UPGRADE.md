# Toolkit Adoption, Upgrade, and v2→v3 Migration Guide

> Language: English (main) | [简体中文](TOOLKIT-UPGRADE-zh.md)

> Applies to **business project repositories** using **Digoo Workflow v3**. The toolkit source repository itself follows [AGENTS.md](../AGENTS.md).

## 1. Architecture Overview (v3 CLI + 7-Agent Thin Plugins)

- **Toolkit package (`digoo-workflow`)**: installed once per developer machine (or invoked ephemerally in CI via `uvx`). It ships the `digoo` CLI, all 61 runtime gate/workflow scripts, the stage-boundary guard, and all packaged templates and process specs.
- **7-Agent Thin Plugins**: lightweight skills, rules, and hook wrappers installed for **Antigravity**, **Claude Code**, **Cursor**, **Qoder**, **Codex**, **WorkBuddy**, and **Trae**.
- **Project repository**: holds **only** business code, `workflow-state.json`, `AGENTS.md`, `docs/`, `openspec/`, `workflow/`, and optional `project-extensions.json`. Zero vendored `scripts/`, `templates/`, `process/`, or `toolkit-lock.json`.

## 2. Install `digoo` CLI and Agent Plugins

### Phase 1 — Install from GitHub (`uv tool`)

```bash
uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"
digoo version
```

### Install Thin Plugins

```bash
# Install plugins for all 7 supported agents:
digoo plugin install --all --lang en
# Or Chinese:
digoo plugin install --all --lang zh
# Or target a single agent (antigravity|claude-code|cursor|qoder|codex|workbuddy|trae):
digoo plugin install --targets claude-code --lang en
```

## 3. Initialize a New Business Project

```bash
digoo init --project . --lang en
```

`digoo init` scaffolds `workflow-state.json`, `AGENTS.md`, `openspec/config.yaml`, and `.gitignore` without vendoring any toolkit runtime files.

### Project-Owned Paths (`project-extensions.json`)

Declare any project-specific top-level directories or extra `docs/` children in `project-extensions.json`:

```json
{
  "root": ["backend", "frontend", "infra", ".vscode"],
  "paths": ["docs/api"]
}
```

- `digoo check layout --mode project` accepts built-in project roots, `workflow-state.json`, and entries declared in `project-extensions.json`.
- Git-ignored local artifacts (`node_modules/`, `.venv/`, `dist/`) are skipped automatically inside a Git work tree.

## 4. CI Integration (Zero Vendoring)

Run the full project CI gate suite without checking any toolkit files into your repository:

```bash
uvx --from "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0" digoo ci-check
```

## 5. Upgrading a v3 Project

Because toolkit files are no longer vendored into project repositories, upgrading is a two-step developer/CI version bump:

```bash
# 1. Upgrade the CLI globally to the new tag:
uv tool install --force "git+https://github.com/litianyiliwei/digoo-coding.git@v3.1.0"

# 2. Refresh installed agent plugins:
digoo plugin install --all --lang en
```

In CI, update the `@v3.x.y` tag in the `uvx --from ... digoo ci-check` command. `workflow-state.json` records `toolkit_version` so projects fail closed if an incompatible older CLI is invoked.

## 6. Migrating a Legacy v2 Vendored Project to v3

Existing v2 projects that vendored `scripts/`, `templates/`, `process/`, `.claude/`, `prompts/`, and `toolkit-lock.json` migrate cleanly with:

```bash
# Preview changes without modifying disk:
digoo migrate-from-vendor --root . --dry-run

# Apply migration (requires a clean Git working tree; backs up workflow-state.json to workflow/state-backups/pre-v3-migrate-<timestamp>.json):
digoo migrate-from-vendor --root .
```

What `digoo migrate-from-vendor` does:
1. Requires a clean Git working tree, backs up `workflow-state.json` to `workflow/state-backups/pre-v3-migrate-<timestamp>.json`, and deletes unmodified vendored files (`toolkit-lock.json`, `scripts/`, `templates/`, `process/`, `prompts/`, and legacy `.claude/` workflow files) directly (roll back via Git).
2. Strips legacy `<!-- toolkit:begin --> ... <!-- toolkit:end -->` managed blocks from `AGENTS.md` / `AGENTS-zh.md` / `.gitignore` while preserving project-owned content.
3. Updates `workflow-state.json` with the v3 `toolkit_version` field (preserving all lanes, approvals, and history).
4. Verifies `digoo check layout --mode project` passes cleanly with zero legacy vendored markers.

## 7. Rollback

- **v3 upgrade rollback**: reinstall the previous tag with `uv tool install --force "git+https://github.com/litianyiliwei/digoo-coding.git@<prev-tag>"` and re-run `digoo plugin install --all`.
- **v2→v3 migration rollback**: roll back via Git (`git checkout -- .` before committing or `git revert <migration-commit>` after committing); `workflow-state.json` is also backed up at `workflow/state-backups/pre-v3-migrate-<timestamp>.json`.
- **Workflow state rollback**: `digoo workflow recover-state --backup workflow/state-backups/<timestamp>.json`.

## 8. Multi-Person & Governance Notes

- Never commit `_trash/` or local agent caches; keep `project-extensions.json` committed so all teammates pass `digoo check layout --mode project`.
- Static analysis (`docs/architecture/quality-gates.json`) and module packages (`docs/architecture/code-layout.json`) remain conditional on adoption; dormant projects continue upgrading without disruption.
