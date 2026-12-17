# Prompt 06: UI Design and Review (HTML-First, Multi-Tool MCP & User HTML)

- Stage: `06-figma-design-review` | Skill: `.claude/skills/figma-design-review/SKILL.md`
- Change ID & UI source: `<change-id; User-provided HTML (file/dir/zip) | AI-authored | Design-MCP-to-HTML (Figma/Pencil/MasterGo/...) | N/A (no UI)>`

## Entry
1. No-UI Change: `python scripts/workflow.py skip-stage --step 06-figma-design-review --change-id <change-id> --reason "<reason>"`
2. UI Change: `python scripts/workflow.py check-entry --step 06-figma-design-review --change-id <change-id>` and `python scripts/agent-context.py --stage 06 --change <change-id>`

Follow `.claude/skills/figma-design-review/SKILL.md` (`figma-code/` and `figma-layout.csv` are optional in `lite`; never save screenshots).

## Mandatory Deliverable Handoff
- Run `check-figma-audit.py --change <change-id> --strict --require-framework`, generate evidence (`gen-stage-evidence.py`), run `workflow.py request-review`, render handoff via `render-handoff.py` alongside the 6-dimension consistency table/conclusion, and end the turn.
- Run `workflow.py approve` and `transition` only after the user explicitly approves (or under `risk-based` fast-track).
