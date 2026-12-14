# Superpowers Skill Mapping

> Language: English | [简体中文](SUPERPOWERS-MAPPING-zh.md)

This toolkit's built-in stage Skills and deterministic verification scripts are **self-contained**. External Superpowers plugins are **optional** and are **not** required to be installed or loaded (`using-superpowers` is not a prerequisite). Core high-value practices—structured clarification & trade-off comparison in Stages 02–03 (`brainstorming`) and fresh-command evidence in Stages 08–10 (`verification-before-completion`)—are internalized directly into the stage Skills and scripts to avoid duplicate prompt overhead and instruction conflicts.

| Stage / Activity | Authoritative Toolkit Mechanism | Optional External Superpowers Equivalent (not required) |
|---|---|---|
| 02 Requirements / 03 Architecture | Built-in `brainstorming` rules in Stage 02/03 Skills + local `competitor-research` / `opensource-reference-research` | `brainstorming` (only if user explicitly asks for a standalone design doc) |
| 04–06 Roadmap / Change Req / UI | Infer-first (`ASSUMED: <basis>`) + local `baseline-impact-classification` (05 hard); compare options only on genuine ambiguity or complex state machines | — |
| 07 Detailed Design | Unified `design.md` + `### Implementation Slice` + `tasks.md` + `test-cases.csv` + local `existing-code-impact-analysis` / `opensource-reference-research` | — (`writing-plans` is redundant with Stage 07 contracts) |
| 08 Implementation & Code Review | Stage 08 Skill + deterministic scripts (`verify-before-completion.py`, `check-test-execution.py`, `check-ui-wiring.py`, `check-code-review.py`) + red-first negative tests for auth/session/permission gates | `systematic-debugging` (optional for complex root-cause triage) |
| 09 Independent Verification / 10 Acceptance | Built-in `verification-before-completion` evidence principle (fresh command + real exit code) + local `baseline-impact-classification` (10 hard) + `check-independent-verification.py` | `systematic-debugging` (read-only root-cause reproduction) |

Do not claim to have invoked an external Superpowers skill that was not actually loaded; built-in stage methods may be recorded directly in `methods` with `mode=stage-scoped` or `mode=equivalent`.

## OpenSpec Participation Matrix

OpenSpec in this project is both a "specification and validation system" and an available "exploration/revision method." However, its `propose` generates proposal/specs/design/tasks in one pass, which conflicts with this project's staged gates for 05/06/07, so allowed and forbidden uses must be distinguished.

| Stage | Must Execute (real commands) | Allowed (with boundaries) | Forbidden |
|---|---|---|---|
| 02 Requirements Business Analysis | `openspec list --specs` and read related specs | `openspec-explore` read-only thinking (must not create a Change or write code) | `openspec new change`, `openspec-propose` |
| 03 Overall Architecture | `openspec list --specs`, `openspec list --changes` | `openspec-explore` read-only comparison of architecture/boundaries | `openspec new change`, `openspec-propose` |
| 04 Proposal Breakdown | `openspec list --specs`, `openspec list --changes` | `openspec-explore` read-only; after approval, run `openspec new change` one at a time | `openspec new change` before approval, `openspec-propose` |
| 05 Proposal Requirements | `openspec status --change`, `openspec list --specs`, `openspec instructions <artifact> --change --json`, `openspec validate --strict` | `openspec-explore` (within the current Change scope); `openspec-update-change` (requirement revision, requires re-review) | `openspec-propose`; skipping 05 and directly creating Change artifacts |
| 06 Figma | `openspec status --change`, read approved specs | `openspec-explore` read-only clarification of interactions | `openspec-propose`, `openspec-update-change` (requirement changes must go back to 05) |
| 07 Detailed Design | `openspec status --change`, `openspec instructions design --json`, `openspec validate --strict` | `openspec-explore` (when design is ambiguous); `openspec-update-change` (only for design decision consistency, requires re-review) | `openspec-propose`; using design to overwrite approved behavior in reverse |
| 08 Implementation | `openspec instructions apply --json`, `openspec status --change`, `openspec validate --strict` | Read tasks/specs/design; must not modify specs | `openspec-propose`, `openspec-update-change` (spec conflicts must pause and go back to 05/07) |
| 09 Independent Verification | `openspec status --change`, `openspec validate --strict` | Read-only specs/design/tasks | `openspec-propose`, `openspec-update-change`, `openspec-sync-specs` |
| 10 Acceptance and Archiving | `openspec validate --strict`; `openspec archive` after user approval | `openspec-sync-specs` (if the main specs need to be synced first) | `openspec archive -y`, unapproved archiving, `openspec-propose` |

## In-Stage Method Patterns (Built-In Stage-Scoped Clarification)

External Superpowers `brainstorming` requires writing a standalone design document and getting separate approval, which conflicts with this toolkit's stage carriers and adds unnecessary prompt overhead. Therefore, this toolkit **internalizes** the core clarification method directly into Stages 02 and 03 (and on demand in Stages 05/07 when genuine ambiguity exists):

1. Clarify blind spots first (infer unambiguous facts with `ASSUMED: <basis>` for review; ask only when genuinely uncertain), compare ≥2 concrete alternatives on key forks, and record trade-offs.
2. Write clarification questions, alternatives, decisions, and open items directly into the stage's existing artifacts (`technology-decisions.md`, `decisions.md`, `design.md` `### Key Decisions and Trade-offs`, `open-questions.md`, etc.)—never create out-of-band `docs/superpowers/specs/` files.
3. The stage's `request-review` + explicit user approval is the sole approval; no second approval set is added.
4. Only when the user explicitly requests a "standalone Superpowers design document" should the external `brainstorming` skill be invoked; in that case, note the out-of-band path in the handoff report while keeping stage artifacts authoritative.

## Per-Stage Communication Checklist (Infer When Clear, Confirm at Review)

> When the repository or provided inputs make an item unambiguous, the Agent may adopt it directly and mark `ASSUMED: <basis>` in the stage artifact and handoff report for confirmation at stage review; ask the user first only when it cannot be reliably inferred. Inaccessible code remains `BLOCKED`.

### 03 Overall Project Architecture

- System origin: new system, secondary development based on an existing system, or hybrid (infer from the repository/inputs with `ASSUMED: <basis>` when clear; otherwise ask first).
- If secondary development: require the code address (repository/local path/branch/commit), actually explore the code structure, technology stack, module boundaries, API/data models, build/test/release commands, existing conventions, and technical debt; write them into "Existing System Secondary-Development Constraints" in `technology-decisions.md`, and convert them into `LEGACY-*` constraints in `constraint-registry.json`; BLOCKED when the code is inaccessible.
- Third-party interfaces: list the provider, purpose, protocol, authentication, SLA/quota, sandbox/test account, approval, data sharing/privacy, errors/timeouts, owner; write them into the "Third-Party Interface Dependency List," the EXTERNAL data flows in `data-flows.md`, and "Third-Party Interface and Integration Conventions" in `api-conventions.md`; if none, write NONE + reason.

### 07 Detailed Design

- Change type: modifying existing feature code or new feature development (infer from the repository/inputs with `ASSUMED: <basis>` when clear; otherwise ask first).
- If modifying existing feature code: require the code address (repository/path/branch/commit), actually explore files/classes/functions/data structures/tests/migrations; write them into `### Existing Code Change Impact` in `design.md` (files/classes/functions/interfaces/tables/tests, modification strategy, compatibility, migration/rollback, risks, verification method); BLOCKED when the code is inaccessible.
- Third-party interfaces: cross-check with the 03 list; create a `THIRD_PARTY_API` row in `interface-catalog.csv` for each third-party interface, recording provider/protocol/authentication/input-output/errors/timeout retry idempotency/SLA/quota/sandbox/data sharing privacy/test_ids/owner; tests cover sandbox, simulator, or manual verification via `interface_ids`/`fakes_env` in `test-cases.csv`.

## Method Evidence

The stage evidence for 02-10 records a `methods` block (skill/mode/questions/alternatives/decisions/open_questions/artifact_section/evidence). The policy is in `method_policy` of `process/STEP-ARTIFACT-CONTRACTS.json` with per-skill `level: hard | advisory`; separate validation command:

```bash
python scripts/check-method-evidence.py --step <step-id> --evidence <evidence.json>
```

`workflow.py transition` automatically invokes the same validation; Section 4 of the handoff report shows key questions, alternatives, decisions, open items, and artifact locations. Only `level: hard` skills (05/10 `baseline-impact-classification`, 09/10 `verification-before-completion`) block advancement when missing or invalid; `level: advisory` skills emit non-blocking `WARN:` lines that `request-review` aggregates into the review packet's `warnings` field. Question/alternative/decision counts are not enforced.



## Must Execute, Not Merely Mention

- Each stage's Prompt must load its corresponding local project Skill (external Superpowers plugins are optional and never required).
- Stages 02 and 03 apply the internalized `brainstorming` clarification/trade-off method directly in their stage artifacts; Stages 04–07 default to infer-first (`ASSUMED: <basis>`) and only compare alternatives on genuine design forks.
- Stages 09 and 10 enforce the built-in `verification-before-completion` evidence principle (fresh command + real exit code); Stage 09 runs OpenSpec `status`/`validate` and independent checks without letting Stage 08 code review substitute for independent verification.
- Local method Skills are mandatory where `method_policy` requires them: `competitor-research` (02), `opensource-reference-research` (03/07/08), `baseline-impact-classification` (05/10 hard; on demand at 07), and `existing-code-impact-analysis` (07). Record each in `methods` with a real evidence path and artifact landing section when running in `standard` profile.
- OpenSpec-related stages must run the real CLI: use `openspec list/status/instructions/validate` to read status and rules; archive only after user approval and passing gates.
- If the Agent has no repository/terminal/Skill access, it must request files from the user or state that it cannot execute; it must not simulate tool results.
