# Prompt 06: UI Design and Review (HTML-First, Figma Optional)

- Stage ID: `06-figma-design-review` (Change-scoped, conditional)
- Skill: `.claude/skills/figma-design-review/SKILL.md`
- Required method skills: `brainstorming`

## User Input
- Change ID: `<change-id>`
- UI design source: `<User-provided HTML | AI-authored from requirements | Figma-to-HTML | Legacy direct Figma | N/A (no UI)>`
- User-provided HTML path or optional Figma URL: `<path / URL / N/A>`

## Entry Commands (Run First)
1. `python scripts/workflow.py check-entry --step 06-figma-design-review --change-id <change-id>`
2. `python scripts/agent-context.py --stage 06 --change <change-id>`

## Execution Rules
Follow `.claude/skills/figma-design-review/SKILL.md`.
- **No-UI Change**: record `- Design source status: N/A` + `- Reason for no UI: <reason>` in `design/figma-audit.md`, run `check-figma-audit.py --change <change-id> --strict --no-ui --reason "<reason>"`, and use `workflow.py skip-stage`.
- **UI Change (HTML-first default)**: if `design/ui-html/` does not exist yet (and no UI path or source was specified), ask the user for any existing UI document directory first; back-office/admin management UI may proceed directly to designing HTML, whereas user-facing/front-end UI (e.g., App, mini-program, H5) must ask the user whether to use Figma, HTML, or another channel. Produce `design/ui-html/`, `design/figma-code/`, `design/figma-layout.csv`, `design/figma-audit.md`, and the UI review report (`workflow/evidence/06-figma-ui-review.md` from `templates/change-assets/evidence/ui-review.md`) covering every declared platform in `design/user-stories.md`. Mandatory: run the 6-dimension Requirements-vs-UI Consistency Check (Scope & Entry, Data & Fields, Actions & Flow, Business Rules & Boundaries, States & Exceptions, Platform & Role) — inspecting only the authored/project UI artifacts and never reading referenced third-party files or dependency directories (such as `node_modules/`, `vendor/`, `dist/`, or external libraries) — write the results and overall conclusion into the UI review report, and present them directly in the conversation (documented discrepancies do not block user approval). Load `.claude/skills/figma-design-review/references/figma-source.md` only if Figma is explicitly chosen, and confirm the target Figma file with the user before reading Figma UI. Never save screenshots.

## Mandatory Deliverable Handoff
- Write all declared outputs to disk and run: `python scripts/check-figma-audit.py --change <change-id> --strict --require-framework` and `python scripts/check-method-evidence.py --step 06-figma-design-review --evidence workflow/evidence/<change-id>/06-figma-design-review.json`.
- Run `python scripts/workflow.py request-review --step 06-figma-design-review --change-id <change-id> --evidence workflow/evidence/<change-id>/06-figma-design-review.json --summary "<summary>"`, present `templates/workflow/step-handoff-report.md` together with the 6-dimension Requirements-vs-UI consistency check table, discrepancies, and overall conclusion in the conversation, and end the turn.
- Under `standard` policy, run `python scripts/workflow.py approve` and `transition` only after the user explicitly approves this stage. Under `risk-based` policy (`STATUS=RISK_BASED_FAST_TRACK`), `transition` may run after gates pass. Never edit `workflow-state.json` directly.
