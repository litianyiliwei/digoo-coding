#!/usr/bin/env python3
"""Print the next workflow stage from the authoritative DAG. Read-only.

The stage DAG is read from process/WORKFLOW-STAGES.json (the single source of
truth); this script never mutates state. In v2 state it prints one line per
project/Change lane; v1 state keeps the original single NEXT_STEP output.
After finishing a stage, run the stage checks, record evidence and call
request-review; approve and transition only after the user explicitly approves
the pending stage (any unambiguous wording counts). Do not edit
workflow-state.json.
"""
import json, sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
from digoo_workflow import state_store as _state_store  # noqa: E402
ROOT = _digoo_paths.project_root()
STATE = ROOT / "workflow-state.json"
STAGES = json.loads(_digoo_paths.toolkit_asset("process/WORKFLOW-STAGES.json").read_text(encoding="utf-8"))["stages"]
CONTRACTS = json.loads(_digoo_paths.toolkit_asset("process/STEP-ARTIFACT-CONTRACTS.json").read_text(encoding="utf-8"))
CONTRACT_BY_SKILL = {row["skill"]: row for row in CONTRACTS["steps"]}
SKILLS_DIR = ROOT / ".claude/skills" if (ROOT / ".claude/skills").is_dir() else ROOT / ".agents/skills"
BY_ID = {stage["id"]: stage for stage in STAGES}
PROJECT_STEPS = [stage["id"] for stage in STAGES if stage["scope"] == "project"]
CHANGE_STEPS = [stage["id"] for stage in STAGES if stage["scope"] == "change"]


def emit(stage, cid=None, *, verbose=False):
    sid = stage["id"]
    step_num = sid.split("-", 1)[0].zfill(2)
    s = SKILLS_DIR / stage["skill"] / "SKILL.md"
    if cid:
        print(f"CHANGE={cid}")
    print(f"NEXT_STEP={sid}")
    print(f"TITLE={stage['title']}")
    print(f"PROMPT={stage['prompt']}")
    print(f"SKILL={s.relative_to(ROOT) if s.is_file() else stage['skill']}")
    print(f"GOVERNANCE_PROFILE={gm.get_governance_profile(ROOT)}")
    ui_ctx = gm.resolve_ui_context(ROOT, cid)
    print(f"UI_MODE={ui_ctx['effective_ui_mode']}")
    if sid == "06-figma-design-review" and cid and not ui_ctx["has_visual_design"]:
        skip_mode = "requirements-direct" if ui_ctx["has_frontend_ui"] else "no-ui"
        skip_reason = (
            "UI built directly from requirements without Stage 06 visual design"
            if skip_mode == "requirements-direct"
            else "No user-facing UI in this Change"
        )
        print(
            f"SUGGESTED_SKIP_CMD=digoo workflow skip-stage --step 06-figma-design-review "
            f"--change-id {cid} --mode {skip_mode} --reason \"{skip_reason}\""
        )
    if sid == "08-implementation-orchestrator" and cid:
        print(f"ENTRY_CMD=digoo stage08-init {cid}")
    else:
        ce = f"digoo workflow check-entry --step {sid}" + (f" --change-id {cid}" if cid else "")
        ac = f"digoo agent-context --stage {step_num}" + (f" --change {cid}" if cid else "")
        print(f"CHECK_ENTRY_CMD={ce}")
        print(f"CONTEXT_CMD={ac}")
    finish_cmd = (
        f"digoo workflow finish-stage --step {sid}"
        + (f" --change-id {cid}" if cid else "")
        + ' --summary "<review summary>"'
    )
    print(f"FINISH_CMD={finish_cmd}")
    if verbose:
        contract = CONTRACT_BY_SKILL.get(stage["skill"])
        if contract:
            profile = (CONTRACTS.get("input_policy") or {}).get("stage_profiles", {}).get(contract["step"])
            if profile and profile.get("lean"):
                print("LEAN_INPUTS=" + " ; ".join(profile["lean"]))
            print("REQUIRED_INPUTS=" + " ; ".join(contract["inputs"]))
            print("EXPECTED_OUTPUTS=" + " ; ".join(contract["outputs"]))
            print("NEXT_STAGE_INPUTS=" + " ; ".join(contract["next_inputs"]))
            sg = contract.get("start_guidance")
            if isinstance(sg, dict):
                if sg.get("must_do"):
                    print("START_GUIDANCE_MUST_DO=" + " ; ".join(sg["must_do"]))
                if sg.get("avoid"):
                    print("START_GUIDANCE_AVOID=" + " ; ".join(sg["avoid"]))
    print(
        f"NOTE=End the turn after finish-stage/request-review. Only after explicit user approval of {sid} "
        f"run: digoo workflow approve --step {sid}"
        + (f" --change-id {cid}" if cid else "")
        + ' --approver "<user>" --transition'
    )
    return 0


def main(argv=None):
    flags = set(argv or [])
    verbose = ("--verbose" in flags) or ("--full" in flags)
    state_root = STATE.parent if STATE != (ROOT / "workflow-state.json") else ROOT
    if not _state_store.has_state(state_root):
        print(f"ERROR: missing workflow state ({_state_store.LEGACY_STATE_REL} or {_state_store.SPLIT_PROJECT_REL})", file=sys.stderr); return 2
    try:
        state = _state_store.load_state(state_root)
    except Exception as exc:
        print(f"ERROR: invalid workflow state: {exc}", file=sys.stderr); return 2
    if str(state.get("state_schema_version")) in ("2.0", "3.0") and isinstance(state.get("project"), dict) and isinstance(state.get("changes"), dict):
        return main_v2(state, verbose=verbose)
    approvals = state.get("pending_approvals", [])
    blockers = state.get("blocked_items", [])
    if approvals or blockers:
        print("BLOCKED: workflow cannot advance automatically.")
        if approvals:
            print("Pending approvals:")
            for item in approvals: print(f" - {item}")
        if blockers:
            print("Blockers:")
            for item in blockers: print(f" - {item}")
        return 3
    completed = set(state.get("completed_steps", []))
    for stage in STAGES:
        sid = stage["id"]
        if sid in completed: continue
        missing = [d for d in stage["dependencies"] if d not in completed]
        if missing:
            print(f"WARNING: prerequisite stages not marked complete: {', '.join(missing)}")
        return emit(stage, verbose=verbose)
    print("ALL_STEPS_MARKED_COMPLETE")
    print("Verify final acceptance and archived OpenSpec state manually; no state was changed.")
    return 0


def main_v2(state, *, verbose=False):
    project = state["project"]
    changes = state.get("changes") or {}
    project_pending = list(project.get("pending_approvals") or [])
    project_blocked = list(project.get("blocked_items") or [])
    if project_pending or project_blocked:
        print(f"PROJECT=BLOCKED CURRENT_STEP={project.get('current_step')}")
        for item in project_pending:
            print(f" - PROJECT PENDING {item}")
        for item in project_blocked:
            print(f" - PROJECT BLOCKED {item}")
        print("PROJECT_LANE_BLOCKS_ALL_CHANGES=true")
        return 3
    if project.get("current_step") in PROJECT_STEPS:
        return emit(BY_ID[project["current_step"]], verbose=verbose)

    any_lane = False
    for cid, lane in sorted(changes.items()):
        if str(lane.get("status", "")).upper() == "ABANDONED":
            continue
        any_lane = True
        current = lane.get("current_step")
        pending = list(lane.get("pending_approvals") or [])
        blocked = list(lane.get("blocked_items") or [])
        if pending or blocked:
            print(f"CHANGE={cid} STATUS=BLOCKED CURRENT_STEP={current}")
            for item in pending:
                print(f" - CHANGE={cid} PENDING {item}")
            for item in blocked:
                print(f" - CHANGE={cid} BLOCKED {item}")
            continue
        if str(lane.get("status", "")).upper() == "ACCEPTED" or current not in CHANGE_STEPS:
            print(f"CHANGE={cid} STATUS={lane.get('status')} CURRENT_STEP={current}")
            continue
        result = emit(BY_ID[current], cid, verbose=verbose)
        if result:
            return result
    lease = state.get("implementation_lease")
    if lease:
        print("IMPLEMENTATION_LEASE=" + json.dumps(lease, ensure_ascii=False))
    if not any_lane and project.get("current_step") in ("PROJECT_COMPLETE", "ALL_STEPS_COMPLETE"):
        print("NO_ACTIVE_LANES")
        print("Start a Change with: python scripts/workflow.py start-change --change-id <change-id>")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
