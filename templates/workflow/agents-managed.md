> Managed block — installed and updated by `scripts/toolkit-sync.py`; never edit inside `toolkit:begin` / `toolkit:end`. Project-specific conventions belong outside the block.

## Process Entry

- When the user says "next step / continue", run `python scripts/next-step.py` (and load `workflow-orchestrator` / `prompts/00-next-step.md`) to pick the single safe next stage.
- Before starting any stage, run `python scripts/workflow.py check-entry --step <step-id> [--change-id <id>]` (stop if non-zero) and `python scripts/agent-context.py --stage <NN> [--change <change-id>] [--extract-ids ID1,ID2]` to load lean inputs, precision ID slices, guidance, and gates (never read full `STEP-ARTIFACT-CONTRACTS*.md/.json` or whole baseline docs by default).
- Start a Change only via `python scripts/workflow.py start-change --change-id <id>` (enforces frozen baseline + accepted roadmap dependencies).
- Stage-specific authoring rules (UI, OpenAPI, slice fields, testing, method skills) live in each stage's `.claude/skills/<stage>/SKILL.md` — follow the active stage's Skill as the single source of truth.

## Stage Boundaries & Review Stop-and-Wait (Mandatory)

- **Stage completion ≠ permission to advance.** Before explicit user approval, never read/execute the next stage's Prompt/Skill or create next-stage artifacts.
- **Immutable end-of-stage sequence:**
  1. Write all contract artifacts to disk (never chat-only) and run all stage gates before `request-review` (review packets pin artifact SHA-256 hashes);
  2. Generate evidence (`python scripts/gen-stage-evidence.py --step <step-id> [--change-id <id>]`, auto-waiving optional `lite`/`footprint` artifacts) and run `python scripts/workflow.py request-review --step <step-id> [--change-id <id>] --evidence <evidence-path> --summary "<summary>"`;
  3. Render the handoff report with `python scripts/render-handoff.py --step <step-id> [--change-id <id>]` (fill only `## Reviewer Focus`: decisions, risks, open questions — never manually re-copy check/output tables) and **end the turn immediately**.
- Only after explicit user approval may you run `workflow.py approve` and `workflow.py transition`. Never infer approval from silence or passing checks, and never edit `workflow-state.json` directly (only `workflow.py` writes it).
- `approval_policy` defaults to `standard`; `risk-based` is opt-in via `workflow.py set-approval-policy`. Stage 09 (independent verification) **always** requires an independent Verifier in a separate session and user approval (Builder never runs Stage 09).
- Stage 06 is conditional: no-UI Changes skip via `workflow.py skip-stage --step 06-figma-design-review --change-id <id> --reason "<reason>"`.
- Under Claude Code, `.claude/settings.json` PreToolUse hook blocks out-of-stage, approved-artifact, pending-review, and direct `workflow-state.json` writes; stop and report if blocked, never bypass.

## Governance Profile & Hard Behavioral Gates

- **Governance profile (`lite` default vs `standard`)**: Configured in `docs/architecture/baseline-manifest.json` (`code-layout.json` defaults to `strategy: "footprint"`).
  - In `lite` mode, **behavioral gates remain HARD** (affected-stack tests, `check-test-execution.py`, `check-ui-wiring.py`, `check-backend-wiring.py`, `check-openapi-schema.py`, `static-analysis.json` when `quality-gates.json` exists, `smoke-check.json`, `check-design-tokens.py`, independent Stage 08/09 review, footprint/slice checks), while ceremony artifacts/gates marked `[OPTIONAL in lite]` (plus pointer-only `design.md` H3s and `check-method-evidence.py`) are optional, `CHANGE_ONLY` `baseline-impact.md` allows a compact card, and Stage 09 may fingerprint-verify unchanged Stage 08 static/wiring evidence via `diff_sha256`.
- **Module/Slice hard transitions**: `07→08` validates `### Implementation Slice` and acquires the implementation lease; `08→09` verifies footprint (`check-change-footprint.py --verify`; small Reviewer-approved non-frozen utility tweaks may be declared in `design/footprint-delta.json`). Under `strategy=none`, both skip with an explicit marker.
- **No screenshots as evidence**: UI contracts and checks use HTML/target-framework design code + machine JSON evidence, never saved screenshots.

## Artifacts, OpenSpec & Boundaries

- Follow templates in `process/TEMPLATE-POLICY.md` and `process/OUTPUT-TEMPLATE-MATRIX.csv`; keep outputs **reference-style** (reference upstream by ID/path, never copy baselines). Strict-gated artifacts submitted for review must contain no `PENDING`/`TODO`/`TBD` (confirm with user or append to `docs/product/open-questions.md`, which is append-only and closed only by the owner/user).
- Project baselines live under `docs/product/`, `docs/architecture/`, `docs/adr/`; Change artifacts live under `openspec/changes/<change-id>/` (`proposal.md`, `specs/<capability>/spec.md`, `design.md`, `tasks.md` with `- [ ]`/`- [x]`). Never bypass `openspec archive` with `-y`.
- Check scripts (`scripts/README.md`) are fail-closed; never forge results.
- English is the main language for toolkit files; project artifacts and replies follow the user's habitual language.
- **Never** auto-install dependencies, commit, modify CI, archive, release, overwrite existing `AGENTS.md`/config without approval, or approve undecided rules on behalf of owners. External tools (e.g., Figma MCP) are subject to actual accessible capability.
