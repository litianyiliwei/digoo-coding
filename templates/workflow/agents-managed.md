> Managed block — installed and updated by `scripts/toolkit-sync.py`; never edit inside `toolkit:begin` / `toolkit:end`. Project-specific conventions belong outside the block.

## Process Entry

- When the user says "next step / continue", run `python scripts/next-step.py` (and load `workflow-orchestrator` / `prompts/00-next-step.md`) to pick the single safe next stage.
- Before starting any stage, run `python scripts/workflow.py check-entry --step <step-id> [--change-id <id>]` (stop if non-zero) and `python scripts/agent-context.py --stage <NN> [--change <change-id>] [--extract-ids ID1,ID2]` to load lean inputs, precision ID slices, guidance, and gates (never read full `STEP-ARTIFACT-CONTRACTS*.md/.json` or whole baseline docs by default).
- Start a Change only via `python scripts/workflow.py start-change --change-id <id>` (enforces frozen baseline + accepted roadmap dependencies).
- Stage-specific authoring rules (UI, OpenAPI, slice fields, testing, method skills) live in each stage's `.claude/skills/<stage>/SKILL.md` — follow the active stage's Skill as the single source of truth.

## Stage Boundaries & Review Stop-and-Wait (Mandatory)

- **Stage completion ≠ permission to advance.** Before explicit user approval, never read/execute the next stage's Prompt/Skill or create next-stage artifacts.
- **Immutable end-of-stage sequence:**
  1. Write all contract artifacts to disk (never chat-only) and run all stage gates via `python scripts/check-stage.py --step <NN> [--change-id <id>]` before `request-review` (review packets pin artifact SHA-256 hashes);
  2. Generate evidence (`python scripts/gen-stage-evidence.py --step <step-id> [--change-id <id>]`, auto-waiving optional `lite`/`footprint` artifacts) and run `python scripts/workflow.py request-review --step <step-id> [--change-id <id>] --evidence <evidence-path> --summary "<summary>"`;
  3. Render the handoff report with `python scripts/render-handoff.py --step <step-id> [--change-id <id>]` (fill only `## Reviewer Focus`: decisions, risks, open questions — never manually re-copy check/output tables) and **end the turn immediately**.
- Only after explicit user approval may you run `workflow.py approve` and `workflow.py transition`. Never infer approval from silence or passing checks, and never edit `workflow-state.json` directly (only `workflow.py` writes it).
- `approval_policy` defaults to `standard`; `risk-based` is opt-in via `workflow.py set-approval-policy`. Across **all modes** (`lite` and `standard`), independent code review and independent verification are merged into Stage 09 (`09-independent-verification`), which **always** requires an independent Reviewer/Verifier in a separate session and user approval (Builder never runs Stage 09).
- Stage 06 is conditional: no-UI Changes skip via `workflow.py skip-stage --step 06-figma-design-review --change-id <id> --reason "<reason>"`.
- Under Claude Code, `.claude/settings.json` PreToolUse hook blocks out-of-stage, approved-artifact, pending-review, and direct `workflow-state.json` writes; stop and report if blocked, never bypass.

## Governance Profile & Hard Behavioral Gates

- **Governance profile (`lite` default vs `standard`)**: Initialized in `workflow-state.json` (Stages 01–02) and authoritative in `docs/architecture/baseline-manifest.json` from Stage 03 (`code-layout.json` defaults to `strategy: "footprint"`).
  - In `lite` mode, **Stage 02/03 baselines consolidate** (`requirements.md` + `domain-model.csv` + `BASELINE-BRIEF.md` + `open-questions.md`; `architecture.md` + `technology-decisions.md` + `conventions.md` + `code-layout.json`), while **behavioral & HTML-SSOT UI-fidelity gates remain HARD** (affected-stack tests, `check-test-execution.py`, compact 12-col `ui-actions.csv` covering all interactions + page data initialization `lifecycle`, `check-ui-wiring.py`, `check-backend-wiring.py`, `check-field-consistency.py`, `check-openapi-schema.py`, `static-analysis.json`, `smoke-check.json`, `check-design-tokens.py`, `check-figma-layout.py` / `figma-layout.csv` / `figma-layout-check.json` with auto `[data-node-id]` selectors for UI Changes, unified Stage 09 independent review + verification, and footprint/slice checks). Ceremony artifacts/gates marked `[OPTIONAL in lite]` (plus `figma-code/`, hand-copied Token/Text/PAGE tables in `figma-audit-lite.md`, pointer-only `design.md` H3s, and `check-method-evidence.py`) are optional; Stage 09/10 reports are auto-generated via `gen-verification-bundle.py` and `gen-acceptance.py`.
- **HTML-SSOT UI fidelity**: UI reproduction compares strictly against `design/ui-html/` (exported or user-provided HTML + `tokens.css` + `figma-layout.csv`); never compare Figma/design-tool files against HTML (vendor skills own design-tool-to-HTML conversion) and never save screenshots as evidence.
- **Module/Slice hard transitions**: `07→08` validates `### Implementation Slice` and acquires the implementation lease; `08→09` verifies footprint (`check-change-footprint.py --verify`; justified non-frozen utility tweaks may be declared in `design/footprint-delta.json` for Stage 09 approval). Under `strategy=none`, both skip with an explicit marker.

## Artifacts, OpenSpec & Boundaries

- Follow templates in `process/TEMPLATE-POLICY.md` and `process/OUTPUT-TEMPLATE-MATRIX.csv`; keep outputs **reference-style** (reference upstream by ID/path, never copy baselines). Strict-gated artifacts submitted for review must contain no `PENDING`/`TODO`/`TBD` (confirm with user or append to `docs/product/open-questions.md`, which is append-only and closed only by the owner/user).
- Project baselines live under `docs/product/`, `docs/architecture/`, `docs/adr/`; Change artifacts live under `openspec/changes/<change-id>/` (`proposal.md`, `specs/<capability>/spec.md`, `design.md`, `tasks.md` with `- [ ]`/`- [x]`). Never bypass `openspec archive` with `-y`.
- Check scripts (`scripts/README.md`) are fail-closed; never forge results.
- English is the main language for toolkit files; project artifacts and replies follow the user's habitual language.
- **Never** auto-install dependencies, commit, modify CI, archive, release, overwrite existing `AGENTS.md`/config without approval, or approve undecided rules on behalf of owners. External tools (e.g., design-tool MCP) are subject to actual accessible capability.
