# Prompt 06: UI Design and Review (HTML-First, Figma Optional)

- Stage ID: `06-figma-design-review` (Change-scoped, conditional)
- Authoritative Skill: `.claude/skills/figma-design-review/SKILL.md`

## User Input
- Change ID: `<change-id>`
- UI design source: `<User-provided HTML | AI-authored from requirements | Figma-to-HTML | Legacy direct Figma | N/A (no UI)>`
- User-provided HTML path or optional Figma URL: `<path / URL / N/A>`

## Entry Commands (Run First)
1. `python scripts/workflow.py check-entry --step 06-figma-design-review --change-id <change-id>`
2. `python scripts/agent-context.py --stage 06 --change <change-id>`

## Execution Rules
Follow `.claude/skills/figma-design-review/SKILL.md` (the single source of truth for HTML-first design, target-framework transcription, `figma-audit.md`, and the 6-dimension Requirements-vs-UI Consistency Check).
- **No-UI Change**: run `python scripts/workflow.py skip-stage --step 06-figma-design-review --change-id <change-id> --reason "<reason>"` (auto-generates N/A `design/figma-audit.md`, validates `--no-ui`, and writes skip evidence) and end the turn.
- **UI Change**: produce `design/ui-html/`, `design/figma-code/`, `design/figma-layout.csv`, `design/figma-audit.md`, and `workflow/evidence/<change-id>/06-figma-ui-review.md` covering every declared platform. Load `references/figma-source.md` only if Figma is explicitly chosen; never save screenshots.

## Mandatory Deliverable Handoff
- Run `python scripts/check-figma-audit.py --change <change-id> --strict --require-framework` and `python scripts/check-method-evidence.py --step 06-figma-design-review --evidence workflow/evidence/<change-id>/06-figma-design-review.json`.
- Run `python scripts/workflow.py request-review --step 06-figma-design-review --change-id <change-id> --evidence workflow/evidence/<change-id>/06-figma-design-review.json --summary "<summary>"`, present `templates/workflow/step-handoff-report.md` together with the 6-dimension consistency check table/conclusion in conversation, and end the turn.
- Under `standard` policy, run `python scripts/workflow.py approve` and `transition` only after the user explicitly approves this stage. Under `risk-based` policy (`STATUS=RISK_BASED_FAST_TRACK`), `transition` may run after gates pass. Never edit `workflow-state.json` directly.
