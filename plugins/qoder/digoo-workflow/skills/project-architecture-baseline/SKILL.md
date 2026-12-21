---
name: project-architecture-baseline
description: Design and freeze the project-level architecture baseline, shared contracts, code layout, optional static quality gates, and constraint registry.
---

# Stage 03: Project Architecture Baseline

> **CLI prerequisite**: Requires the `digoo` CLI (`digoo version`). If `digoo` is not installed (`command not found`), stop and instruct the user to run `uv tool install "git+https://github.com/litianyiliwei/digoo-coding.git@v3.0.0"`. Never bypass workflow gates by writing ad-hoc scripts.

## Role
Conduct the technology and boundary interview with the user/tech lead, author the project architecture baseline, and prepare the frozen baseline manifest and constraint registry.

## Red Lines & On-Demand References
- **Never silently assume tech stacks, UI strategy, or system origin**: explicitly ask the user to confirm greenfield/secondary-dev/hybrid, per-platform tech stacks, **project UI strategy (`ui_mode`)** (record via `digoo workflow set-ui-mode --mode <mode> [--platform-mode <p>=<m>] --reason "<user confirmation>"`; never keep `REPLACE_WITH_UI_MODE` or silently default to `design-first`), `code-layout.json` strategy (`footprint` default, `module-packages`, or `none`), and `quality-gates.json` adoption via built-in `brainstorming` (compare ≥2 alternatives for major forks in `technology-decisions.md`; log open items in `docs/product/open-questions.md`).
- **Native 4 UI strategies (`ui_mode` in `baseline-manifest.json` / `digoo workflow set-ui-mode`)**:
  - `design-first`: Stage 06 single-file UI/prototype handoff & 6-dimension Requirements-UI consistency review + HARD behavioral UI wiring + Stage 09 non-blocking advisory visual checks.
  - `requirements-direct`: skip Stage 06 visual design & pixel/token gates; build UI directly from requirements + component library while keeping `ui-actions.csv`, `digoo check ui-wiring`, and Stage 10 functional UI acceptance HARD.
  - `mixed`: per-platform split via `ui_platform_modes` (default: foreground/mobile `app/mini-program/h5/android/ios/harmonyos` = `design-first`, back-office `web/desktop` = `requirements-direct`).
  - `no-ui`: pure backend/API/CLI/worker/SDK; `domains.frontend` may be set to `status: "N/A"` with empty `files`, and `frontend-conventions.md` is waived.
- **Infer-first cross-cutting decision matrix**: From Stage 02 outputs and the chosen stack, draft concrete defaults (in `conventions.md` or split `api-conventions.md`/`frontend-conventions.md`) for the **core groups** before asking the user to confirm only high-risk forks or exceptions (`N/A + reason` for inapplicable conditional rows): (1) AuthN/AuthZ, data-scope injection, multi-device/kick-out, account invalidation & anonymous/service-to-service signing; (2) Unified envelope, error codes & shared protocols (pagination/sort allowlist, ID `BigInt`/string JSON precision, timezone, currency/rounding, enum vs. dynamic dicts); (3) Runtime aspects (filter/interceptor order, `UserContext`/`TenantContext`/`TraceId` propagation & cleanup in async/MQ/jobs, tx rollback vs. no-swallow rules, audit log/diff & PII masking, soft-delete + unique-index conflicts, locking/idempotency/rate-limiting); (4) Frontend global skeleton (when `ui_mode != "no-ui"`: global vs. page/server-cache/URL state, dirty-form leave guard, logout & multi-tab sync cleanup, local-storage versioning, unified request layer & 401 refresh queue, route/button guards, global feedback shell); (5) DB migration tool, Expand-Contract compatibility & idempotent base seeds (separated from demo data); (6) Config/secrets, sandbox/mock toggles, security baseline (CORS/XSS/CSRF/SSRF/sort-allowlist/upload), and shared-module boundary. Activate conditional topics (multi-tenant isolation, `afterCommit`/Outbox & MQ DLQ, multi-instance job dedup, file authz & async import/export, notifications/SSE/WebSocket, offline sync & min client version/force-update) when Stage 02 signals require them. Stage 07 reuses these frozen decisions and backports omissions via `BASELINE_CHANGE_REQUIRED`.
- **Open-source research (opt-in)**: load the `opensource-reference-research` skill when helpful; if `## Open-Source Reference Projects` is written in `technology-decisions.md`, it must contain a real URL or `NONE + reason`.
- **Optional checklist**: pass `--checklist` to `digoo agent-context --stage 03` (or open `digoo doc show QUESTION-COVERAGE-CHECKLIST`) only when conducting full interview elicitation.

## Execution Flow
1. **Entry**: Run `digoo workflow check-entry --step 03-project-architecture-baseline` and `digoo agent-context --stage 03 [--extract-ids FLOW-xxx,DO-xxx,BR-xxx]`.
2. **Author Architecture Baseline** (reference-style without copying `docs/product/*`; unified governance accepts consolidated default OR legacy split files):
   - **Recommended consolidated layout (from `digoo template list` / `digoo template show project-baseline/lite/<file>`)**: author `docs/architecture/architecture.md` (system context, boundaries, containers, data flows, logical ERD), `docs/architecture/technology-decisions.md` (`LEGACY-*`/`EXT-*` or `N/A`/`NONE + reason`), `docs/architecture/conventions.md` (`## API Conventions`, `## Frontend Conventions` [omit/N/A if `no-ui`], `## Test Strategy`), `docs/architecture/code-layout.json`, optional `docs/architecture/quality-gates.json`, and `docs/architecture/baseline-manifest.json` (`governance_profile: "unified"`, explicitly confirmed `ui_mode` via `digoo workflow set-ui-mode` replacing `REPLACE_WITH_UI_MODE`, optional `ui_platform_modes`; `constraint-registry.json` is required only when `LEGACY-*`/`EXT-*` constraints exist).
   - **Opt-in audit / split artifacts**: split `docs/architecture/*` docs, `docs/adr/README.md`, `baseline-status.md` (`digoo baseline render-status`), and `docs/project/baseline-audit-report.md` are validated whenever present.
3. **Stage-End Finalize**: Run `digoo workflow finish-stage --step 03-project-architecture-baseline --summary "<summary>"` (runs `digoo check stage --step 03` → `digoo gen stage-evidence` → `request-review` → `digoo gen handoff`) and fix all reported issues until exit 0.

## Input/Output/Handoff Contract
- **Inputs**: `digoo agent-context --stage 03` (`BASELINE-BRIEF.md`, `toolchain-report.md`, `open-questions.md`, matched IDs via `--extract-ids`).
- **Outputs**: Core `docs/architecture/*` artifacts (`architecture.md`, `technology-decisions.md`, `conventions.md`, `code-layout.json`, `baseline-manifest.json`, conditional `quality-gates.json`; legacy split files, `constraint-registry.json`, `baseline-status.md`, `docs/adr/README.md`, and `baseline-audit-report.md` are opt-in).
- **Downstream Handoff**: Frozen architecture baseline, `baseline-manifest.json`, `code-layout.json`, and optional `constraint-registry.json` / `quality-gates.json` for Stage 04.
- **Review & Boundaries**:
  - Finalize via `digoo workflow finish-stage --step 03-project-architecture-baseline --summary "<summary>"`, fill `## Reviewer Focus`, and end the turn. After explicit user approval: run `digoo workflow approve`, then `digoo baseline freeze --promote-drafts`, then `digoo workflow transition`. Follow `AGENTS.md`.
