"""Single Source of Truth declarative workflow specification loader and deriver."""
from __future__ import annotations

import hashlib
import importlib.resources
import json
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from digoo.domain import ArtifactSpec, GateBinding, GuidanceSpec, InputSpec, SpecError, StageSpec, TrackSpec

VALID_INPUT_PRIORITIES: frozenset[str] = frozenset({"primary", "view", "on_demand"})
VALID_SESSION_BOUNDARIES: frozenset[str] = frozenset({"continue", "fresh_recommended", "fresh_required"})
VALID_APPROVAL_POLICIES: frozenset[str] = frozenset({"standard", "auto-low-risk"})


@dataclass(frozen=True)
class WorkflowSpec:
    """Loaded, validated, immutable declarative workflow specification."""

    spec_version: str
    raw_sha256: str
    volatile_artifacts: tuple[str, ...]
    tracks: dict[str, TrackSpec]
    stages: tuple[StageSpec, ...]
    stages_by_id: dict[str, StageSpec]
    stages_by_code: dict[str, StageSpec]

    def resolve_stage(self, token: str) -> StageSpec:
        raw = str(token or "").strip().lower()
        if raw in self.stages_by_id:
            return self.stages_by_id[raw]
        padded = raw.zfill(2) if raw.isdigit() else raw
        if padded in self.stages_by_code:
            return self.stages_by_code[padded]
        raise SpecError(f"Unknown workflow stage: {token!r}")

    def track(self, track_id: str) -> TrackSpec:
        tid = str(track_id or "full").strip().lower()
        if tid not in self.tracks:
            valid = ", ".join(sorted(self.tracks))
            raise SpecError(f"Unknown workflow track {track_id!r} (expected one of: {valid})")
        return self.tracks[tid]

    def track_dependencies(self, track_id: str, stage_id: str) -> tuple[str, ...]:
        """Compute effective predecessor stage(s) for `stage_id` within `track_id`.

        Because `standard` and `micro` tracks omit intermediate stages (e.g. Stage 02
        or Stage 06), the effective predecessor is the immediately preceding stage in
        that track's ordered lane (plus the last project stage for the first change stage).
        """
        t = self.track(track_id)
        if stage_id in t.project_stages:
            idx = t.project_stages.index(stage_id)
            return () if idx == 0 else (t.project_stages[idx - 1],)
        if stage_id in t.change_stages:
            idx = t.change_stages.index(stage_id)
            if idx == 0:
                return (t.project_stages[-1],) if t.project_stages else ()
            return (t.change_stages[idx - 1],)
        raise SpecError(f"Stage {stage_id!r} is not part of track {track_id!r}")

    def next_stage_in_track(self, track_id: str, stage_id: str) -> str | None:
        t = self.track(track_id)
        if stage_id in t.project_stages:
            idx = t.project_stages.index(stage_id)
            return t.project_stages[idx + 1] if idx + 1 < len(t.project_stages) else None
        if stage_id in t.change_stages:
            idx = t.change_stages.index(stage_id)
            return t.change_stages[idx + 1] if idx + 1 < len(t.change_stages) else None
        raise SpecError(f"Stage {stage_id!r} is not part of track {track_id!r}")

    def expand_path(self, template_path: str, change_id: str | None) -> str:
        if "<change-id>" not in template_path:
            return template_path
        if change_id:
            return template_path.replace("<change-id>", change_id)
        return template_path.split("<change-id>", 1)[0]

    def validate_io_closure(self) -> list[str]:
        """Verify track-aware producer & consumer I/O closure across the entire DAG.

        1. Producer closure: every InputSpec applicable to a track either has
           `source in ('init', 'external')` or matches an artifact (or alt_path)
           produced by a strictly earlier stage in that same track.
        2. Consumer closure: every artifact with `kind != 'view'` and
           `terminal == False` is consumed by at least one downstream stage input.
        """
        errors: list[str] = []
        consumed_paths: set[str] = set()

        for tid, track in self.tracks.items():
            ordered = track.all_stages
            first_change_stage = track.change_stages[0] if track.change_stages else ""
            produced_so_far: set[str] = set()
            for sid in ordered:
                st = self.stages_by_id[sid]
                for inp in st.inputs:
                    if inp.tracks and tid not in inp.tracks:
                        continue
                    consumed_paths.add(inp.path)
                    for alt in inp.alt_paths:
                        consumed_paths.add(alt)
                    if inp.source in ("init", "external"):
                        continue
                    # Change IR is scaffolded by `digoo workflow start-change` before the track's first Change stage
                    if sid == first_change_stage and inp.path == ".digoo/ir/changes/<change-id>.json":
                        continue
                    if inp.path not in produced_so_far:
                        errors.append(
                            f"[track={tid}] stage {sid}: input {inp.path!r} is not produced by any earlier stage in this track"
                        )
                for art in st.artifacts:
                    produced_so_far.add(art.path)
                    for alt in art.alt_paths:
                        produced_so_far.add(alt)

        for st in self.stages:
            for art in st.artifacts:
                if art.kind == "view" or art.terminal:
                    continue
                if art.path not in consumed_paths:
                    errors.append(
                        f"stage {st.id}: artifact {art.path!r} (kind={art.kind}) is never consumed by any downstream stage input"
                    )
        return errors

    def render_overview_markdown(self) -> str:
        """Deterministically derive the Stage I/O Overview document from the SSOT spec."""
        lines: list[str] = [
            f"# Digoo v{self.spec_version} — Workflow Stage & Gate Overview",
            "",
            f"> Auto-derived from `workflow.spec.json` (`sha256:{self.raw_sha256[:12]}`). Never hand-edit.",
            "",
            "## Adaptive Tracks",
            "",
            "| Track | AC Budget | Max Pages | Max UI Actions | Max Files | Project Stages | Change Stages |",
            "|---|---:|---:|---:|---:|---|---|",
        ]
        for tid, track in self.tracks.items():
            proj = " -> ".join(self.stages_by_id[s].code for s in track.project_stages)
            chg = " -> ".join(self.stages_by_id[s].code for s in track.change_stages)
            lines.append(
                f"| `{tid}` | {track.ac_budget} | {track.max_pages or '-'} | "
                f"{track.max_ui_actions or '-'} | {track.max_changed_files or '-'} | {proj} | {chg} |"
            )

        lines.extend(
            [
                "",
                "## Stage Contracts",
                "",
                "| Stage | Scope | Skill | Inputs | Artifacts | Declarative Gates |",
                "|---|---|---|---|---|---|",
            ]
        )
        for st in self.stages:
            ins = ", ".join(
                f"`{i.path}`"
                + (f" ({i.source})" if i.source != "stage" else "")
                + (" (opt)" if not i.required else "")
                + (f" [{i.when}]" if i.when else "")
                for i in st.inputs
            )
            arts = ", ".join(
                f"`{a.path}`"
                + (f" ({a.kind})" if a.kind != "contract" else "")
                + (" (opt)" if not a.required else "")
                + (f" [{a.when}]" if a.when else "")
                for a in st.artifacts
            )
            gates = ", ".join(
                f"`{g.gate_id}`" + (" (adv)" if g.advisory else "") + (f" [{g.when}]" if g.when else "")
                for g in st.gates
            )
            lines.append(f"| `{st.id}` — {st.title} | {st.scope} | `{st.role_skill}` | {ins} | {arts} | {gates} |")
        return "\n".join(lines) + "\n"


def validate_raw_spec(data: dict[str, Any]) -> list[str]:
    """Validate structural and referential integrity of a raw workflow spec dict."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["workflow.spec.json top level must be a JSON object"]
    stages = data.get("stages")
    if not isinstance(stages, list) or not stages:
        errors.append("stages must be a non-empty list")
        return errors

    seen_ids: set[str] = set()
    seen_codes: set[str] = set()
    for st in stages:
        if not isinstance(st, dict):
            errors.append("stage entry must be an object")
            continue
        sid = str(st.get("id") or "").strip()
        code = str(st.get("code") or "").strip()
        if not sid or sid in seen_ids:
            errors.append(f"invalid or duplicate stage id: {sid!r}")
        seen_ids.add(sid)
        if not code or code in seen_codes:
            errors.append(f"invalid or duplicate stage code: {code!r}")
        seen_codes.add(code)
        if st.get("scope") not in ("project", "change"):
            errors.append(f"stage {sid}: invalid scope {st.get('scope')!r}")
        sb = str(st.get("session_boundary", "continue"))
        if sb not in VALID_SESSION_BOUNDARIES:
            errors.append(f"stage {sid}: invalid session_boundary {sb!r}")
        for inp in st.get("inputs") or []:
            if not isinstance(inp, dict) or not str(inp.get("path") or "").strip():
                errors.append(f"stage {sid}: input entry must be an object with non-empty path")
            else:
                if inp.get("source", "stage") not in ("stage", "init", "external"):
                    errors.append(f"stage {sid}: invalid input source {inp.get('source')!r}")
                prio = str(inp.get("priority", "primary"))
                if prio not in VALID_INPUT_PRIORITIES:
                    errors.append(f"stage {sid}: input {inp.get('path')!r} has invalid priority {prio!r}")
        for art in st.get("artifacts") or []:
            if not isinstance(art, dict) or not str(art.get("path") or "").strip():
                errors.append(f"stage {sid}: artifact missing typed path")
            elif art.get("kind", "contract") not in ("ir", "contract", "evidence", "view"):
                errors.append(f"stage {sid}: invalid artifact kind {art.get('kind')!r}")
        for gate in st.get("gates") or []:
            if not isinstance(gate, dict) or not str(gate.get("gate_id") or "").strip():
                errors.append(f"stage {sid}: gate binding missing gate_id")

    tracks = data.get("tracks")
    valid_track_ids: set[str] = set(tracks.keys()) if isinstance(tracks, dict) else set()
    stage_scopes: dict[str, str] = {
        str(st.get("id") or ""): str(st.get("scope") or "")
        for st in stages
        if isinstance(st, dict)
    }
    known_conditions = {"has_frontend_ui", "has_api", "has_quality_gates", "has_governance_ir"}

    for st in stages:
        if not isinstance(st, dict):
            continue
        sid = str(st.get("id") or "")
        for dep in st.get("dependencies") or []:
            if dep not in seen_ids:
                errors.append(f"stage {sid}: unknown dependency {dep!r}")
        for inp in st.get("inputs") or []:
            if not isinstance(inp, dict):
                continue
            w = str(inp.get("when") or "").strip()
            if w and w not in known_conditions:
                errors.append(f"stage {sid}: input {inp.get('path')!r} uses unknown condition when={w!r}")
            for tid in inp.get("tracks") or []:
                if valid_track_ids and str(tid) not in valid_track_ids:
                    errors.append(f"stage {sid}: input {inp.get('path')!r} references unknown track {tid!r}")
        for art in st.get("artifacts") or []:
            if not isinstance(art, dict):
                continue
            w = str(art.get("when") or "").strip()
            if w and w not in known_conditions:
                errors.append(f"stage {sid}: artifact {art.get('path')!r} uses unknown condition when={w!r}")
        for gate in st.get("gates") or []:
            if not isinstance(gate, dict):
                continue
            w = str(gate.get("when") or "").strip()
            if w and w not in known_conditions:
                errors.append(f"stage {sid}: gate {gate.get('gate_id')!r} uses unknown condition when={w!r}")
        for idx, g_item in enumerate(st.get("guidance") or [], start=1):
            if isinstance(g_item, str):
                if not g_item.strip():
                    errors.append(f"stage {sid}: guidance[{idx}] must be non-empty")
                continue
            if not isinstance(g_item, dict) or not str(g_item.get("text") or "").strip():
                errors.append(f"stage {sid}: guidance[{idx}] must be a non-empty string or object with non-empty text")
                continue
            w = str(g_item.get("when") or "").strip()
            if w and w not in known_conditions:
                errors.append(f"stage {sid}: guidance[{idx}] uses unknown condition when={w!r}")
            for tid in g_item.get("tracks") or []:
                if valid_track_ids and str(tid) not in valid_track_ids:
                    errors.append(f"stage {sid}: guidance[{idx}] references unknown track {tid!r}")

    if not isinstance(tracks, dict) or not tracks:
        errors.append("tracks must be a non-empty mapping")
    else:
        for tid, cfg in tracks.items():
            if not isinstance(cfg, dict):
                errors.append(f"track {tid}: must be an object")
                continue
            ap = str(cfg.get("approval_policy", "standard"))
            if ap not in VALID_APPROVAL_POLICIES:
                errors.append(f"track {tid}: invalid approval_policy {ap!r}")
            for key, expected_scope in (("project_stages", "project"), ("change_stages", "change")):
                for sid in cfg.get(key) or []:
                    if sid not in seen_ids:
                        errors.append(f"track {tid}: unknown stage {sid!r} in {key}")
                    elif stage_scopes.get(sid) != expected_scope:
                        errors.append(
                            f"track {tid}: stage {sid!r} has scope={stage_scopes.get(sid)!r} and cannot appear in {key}"
                        )
    return errors


@lru_cache(maxsize=1)
def load_workflow_spec() -> WorkflowSpec:
    """Load and validate the bundled single-source-of-truth workflow specification."""
    raw_bytes = importlib.resources.files("digoo.spec").joinpath("data/workflow.spec.json").read_bytes()
    raw_sha = hashlib.sha256(raw_bytes).hexdigest()
    data = json.loads(raw_bytes.decode("utf-8"))
    errors = validate_raw_spec(data)
    if errors:
        raise SpecError("Invalid bundled workflow.spec.json:\n - " + "\n - ".join(errors))

    stages: list[StageSpec] = []
    for row in data["stages"]:
        inputs = tuple(
            InputSpec(
                path=str(i["path"]),
                required=bool(i.get("required", True)),
                when=str(i.get("when", "")),
                source=str(i.get("source", "stage")),
                tracks=tuple(str(t) for t in (i.get("tracks") or ())),
                alt_paths=tuple(str(p) for p in (i.get("alt_paths") or ())),
                description=str(i.get("description", "")),
                priority=str(i.get("priority", "primary")),
            )
            for i in (row.get("inputs") or [])
        )
        artifacts = tuple(
            ArtifactSpec(
                path=str(a["path"]),
                required=bool(a.get("required", True)),
                volatile=bool(a.get("volatile", False)),
                mutable_by_design=bool(a.get("mutable_by_design", False)),
                ir_backed=bool(a.get("ir_backed", False)),
                kind=str(a.get("kind", "contract")),
                terminal=bool(a.get("terminal", False)),
                alt_paths=tuple(str(p) for p in (a.get("alt_paths") or ())),
                when=str(a.get("when", "")),
                description=str(a.get("description", "")),
            )
            for a in (row.get("artifacts") or [])
        )
        gates = tuple(
            GateBinding(
                gate_id=str(g["gate_id"]),
                when=str(g.get("when", "")),
                advisory=bool(g.get("advisory", False)),
            )
            for g in (row.get("gates") or [])
        )
        guidance_items_list: list[GuidanceSpec] = []
        for g_raw in row.get("guidance") or []:
            if isinstance(g_raw, dict):
                guidance_items_list.append(
                    GuidanceSpec(
                        text=str(g_raw["text"]),
                        when=str(g_raw.get("when", "")),
                        tracks=tuple(str(t) for t in (g_raw.get("tracks") or ())),
                    )
                )
            else:
                guidance_items_list.append(GuidanceSpec(text=str(g_raw)))
        guidance_items = tuple(guidance_items_list)
        stages.append(
            StageSpec(
                id=str(row["id"]),
                code=str(row["code"]),
                title=str(row["title"]),
                scope=str(row["scope"]),
                role_skill=str(row["role_skill"]),
                dependencies=tuple(str(d) for d in (row.get("dependencies") or [])),
                conditional=bool(row.get("conditional", False)),
                human_approval_required=bool(row.get("human_approval_required", True)),
                risk_level=str(row.get("risk_level", "high")),
                independent_session_required=bool(row.get("independent_session_required", False)),
                session_boundary=str(
                    row.get(
                        "session_boundary",
                        "fresh_required" if bool(row.get("independent_session_required", False)) else "continue",
                    )
                ),
                inputs=inputs,
                artifacts=artifacts,
                gates=gates,
                guidance=tuple(g.text for g in guidance_items),
                guidance_items=guidance_items,
            )
        )

    tracks: dict[str, TrackSpec] = {}
    for tid, cfg in data["tracks"].items():
        tracks[str(tid)] = TrackSpec(
            id=str(tid),
            title=str(cfg["title"]),
            description=str(cfg.get("description", "")),
            project_stages=tuple(str(s) for s in cfg.get("project_stages") or []),
            change_stages=tuple(str(s) for s in cfg.get("change_stages") or []),
            ac_budget=int(cfg.get("ac_budget", 30)),
            max_pages=int(cfg.get("max_pages", 0)),
            max_ui_actions=int(cfg.get("max_ui_actions", 0)),
            max_changed_files=int(cfg.get("max_changed_files", 0)),
            approval_policy=str(cfg.get("approval_policy", "standard")),
        )

    stages_tuple = tuple(stages)
    derived_volatile: list[str] = [
        ".digoo/state/project.json",
        ".digoo/state/changes/<change-id>.json",
    ]
    for st in stages_tuple:
        for art in st.artifacts:
            if art.volatile and art.path not in derived_volatile:
                derived_volatile.append(art.path)
    return WorkflowSpec(
        spec_version=str(data["spec_version"]),
        raw_sha256=raw_sha,
        volatile_artifacts=tuple(derived_volatile),
        tracks=tracks,
        stages=stages_tuple,
        stages_by_id={s.id: s for s in stages_tuple},
        stages_by_code={s.code: s for s in stages_tuple},
    )
