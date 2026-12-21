#!/usr/bin/env python3
"""Validate project requirement-business artifacts or a Change's proposal-level US/AC.

CLI: ``python scripts/check-requirements.py [--change <change-id>] [--strict]``.

Without ``--change`` the project-level requirement business artifacts
(workflows, data objects, RD matrix, business rules) are checked.

With ``--change`` the legacy US/AC structure and project-ID reference checks
always run. The code-layout strategy decides which proposal/slice rules apply:

- ``none`` / missing layout: legacy checks only.
- ``footprint``: Scenario -> AC tracing, ``Slice position``, the
  ``Acceptance Walkthrough`` section (AC references must exist; covering all
  three Slice positions is advisory) and the AC budget exception.
- ``module-packages``: additionally the proposal ``New/Modified Capabilities``
  must exist in ``docs/product/capabilities.csv`` and agree with the Change's
  ``Primary Capability`` / ``Slice Type`` roadmap row (main table or an approved
  amendment).

Missing or unknown references are errors. ``--strict`` turns warnings into a
failure.
"""
from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
ERRORS: list[str] = []
WARNINGS: list[str] = []
# Advisory findings never fail the check, not even under --strict.
ADVISORIES: list[str] = []

CAPABILITIES_REL = "docs/product/capabilities.csv"
ROADMAP_REL = "docs/product/proposal-roadmap.md"
AMENDMENT_APPROVAL_FIELDS = ("Reason", "Requester", "Approver", "Date", "Baseline Impact")

SCENARIO_HEADING_RE = re.compile(r"^####\s+Scenario:\s*(.+?)\s*$", re.I)
AC_SECTION_RE = re.compile(r"^###\s+(AC-\d{3})\b")
SCENARIO_LINE_RE = re.compile(r"^-\s*Scenario:\s*(.+?)\s*$", re.I)
SLICE_POSITION_RE = re.compile(r"^-\s*Slice position:\s*(.+?)\s*$", re.I)
WALKTHROUGH_HEADING_RE = re.compile(
    r"^##\s+(Acceptance Walkthrough|验收走查)\s*$", re.I
)
DO_OPS_HEADING_RE = re.compile(
    r"^##\s+(Data Object Operations\s*&\s*Events|数据对象操作与事件)\s*$", re.I
)
DO_OPS_NA_RE = re.compile(
    r"^(?:-\s*)?N/?A\s*(?:[+—–:-]\s*\S+|\(.+\))", re.I
)
BUDGET_EXCEPTION_RE = re.compile(
    r"^(?:-\s*)?Budget exception:\s*(.+?)\s*$", re.I
)
BUDGET_SEPARATOR_RE = re.compile(r"^(.+?)\s+[—–-]\s+(.+)$")
PROPOSAL_CAP_BULLET_RE = re.compile(r"^-\s+`([^`]+)`")
HEADING_TITLE_RE = re.compile(r"^#+\s+(.*?)\s*$")

SLICE_POSITIONS = {"entry", "behavior", "result"}
# Milestone-aligned proposal budget (allows cohesive domain milestones of ~10-30 ACs;
# larger proposals require an explicit `Budget exception: <approver> — <reason>`).
AC_BUDGET = 30

PLATFORM_SECTION_RE = re.compile(
    r"^##\s+(?:[0-9]+\.\s*)?(Target Platforms(?:\s+and\s+Client\s+Forms)?|目标平台(?:与客户端形态)?)\s*$",
    re.I,
)
PROPOSAL_PLATFORM_HEADING_RE = re.compile(
    r"^##\s+(Target Platforms|目标平台)\s*$", re.I
)
TARGET_PLATFORM_LINE_RE = re.compile(
    r"^- (?:Target platforms|目标平台)[:：]\s*(.+?)\s*$", re.M | re.I
)
UI_MODE_LINE_RE = re.compile(
    r"^-\s*(?:UI\s*mode|UI\s*策略|界面策略)[:：]\s*(.+?)\s*$", re.M | re.I
)


def read_lines(path):
    if not path.is_file():
        ERRORS.append(f'Missing artifact: {path.relative_to(ROOT)}')
        return []
    return path.read_text(encoding='utf-8').splitlines()


def read_csv(path, required):
    if not path.is_file():
        ERRORS.append(f'Missing artifact: {path.relative_to(ROOT)}')
        return []
    with path.open(newline='', encoding='utf-8-sig') as f:
        reader = csv.DictReader(f)
        headers = reader.fieldnames or []
        missing = [h for h in required if h not in headers]
        if missing:
            ERRORS.append(f'{path.name}: missing columns: {", ".join(missing)}')
            return []
        rows = list(reader)
    if not rows:
        WARNINGS.append(f'{path.name}: header only; no rows yet')
    return rows


def ids_from(lines, pattern):
    rx = re.compile(pattern)
    out = []
    for n, line in enumerate(lines, 1):
        m = rx.search(line)
        if m:
            out.append((m.group(1), n))
    return out


def report_duplicates(pairs, label):
    seen = {}
    for value, line_no in pairs:
        if value in seen:
            ERRORS.append(f'{label}: duplicate ID {value} (first at line {seen[value]})')
        else:
            seen[value] = line_no
    return set(seen)


def placeholders(lines, label):
    if any(re.search(r'\bTODO\b|\bTBD\b|\[填充\]|PENDING', line) for line in lines):
        WARNINGS.append(f'{label}: unresolved template placeholders remain')


def project_context():
    consolidated_reqs = ROOT / 'docs/product/requirements.md'
    if consolidated_reqs.is_file():
        reqs = read_lines(consolidated_reqs)
        workflows = reqs
        rules = reqs
        do_path = ROOT / 'docs/product/domain-model.csv'
        if not do_path.is_file() and (ROOT / 'docs/product/data-objects.csv').is_file():
            do_path = ROOT / 'docs/product/data-objects.csv'
        objects = read_lines(do_path)
        rd_path = ROOT / 'docs/product/rd-matrix.csv'
        rd_optional_absent = not rd_path.is_file()
        rd = [] if rd_optional_absent else read_lines(rd_path)
        flow_label = 'requirements.md'
        rule_label = 'requirements.md'
    else:
        workflows = read_lines(ROOT / 'docs/product/workflows.md')
        do_path = ROOT / 'docs/product/data-objects.csv'
        objects = read_lines(do_path)
        rd_path = ROOT / 'docs/product/rd-matrix.csv'
        # rd-matrix.csv is opt-in under unified governance: validated strictly when present, skipped when absent.
        rd_optional_absent = not rd_path.is_file()
        rd = [] if rd_optional_absent else read_lines(rd_path)
        rules = read_lines(ROOT / 'docs/product/business-rules.md')
        reqs = read_lines(ROOT / 'docs/product/requirements-analysis.md')
        flow_label = 'workflows.md'
        rule_label = 'business-rules.md'
    flows = report_duplicates(ids_from(workflows, r'^#{2,3}\s+(FLOW-\d{3})\b'), flow_label)
    nodes = ids_from(workflows, r'^\|\s*(NODE-\d{3}-\d{2})\s*\|')
    node_ids = report_duplicates(nodes, flow_label)
    node_flow = {}
    for nid, _ in nodes:
        node_flow[nid] = 'FLOW-' + nid.split('-')[1]
    brs = report_duplicates(ids_from(rules, r'^\|\s*(BR-\d{3})\s*\|'), rule_label)
    ras = set(re.findall(r'RA-\d{3}', '\n'.join(reqs)))
    do_rows = read_csv(do_path, [
        'data_object_id', 'data_object_name', 'definition', 'key_attributes',
        'owner_role', 'source_nodes', 'consumer_nodes', 'status'])
    rd_rows = [] if rd_optional_absent else read_csv(rd_path, [
        'rd_id', 'requirement_id', 'requirement_type', 'flow_id', 'node_id', 'node_name',
        'role_ids', 'data_object_id', 'data_object_name', 'access_type',
        'business_rule_ids', 'acceptance_criteria', 'priority', 'status'])
    return workflows, objects, rd, flows, node_ids, node_flow, brs, ras, do_rows, rd_rows, rd_optional_absent


def _is_separator_row(cells: list[str]) -> bool:
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell.strip()) for cell in cells)


def _platform_cell_index(header: list[str], needles: tuple[str, ...]) -> int:
    for index, cell in enumerate(header):
        folded = cell.casefold()
        if any(needle in folded for needle in needles):
            return index
    return -1


def _check_project_platforms() -> None:
    """Stage 02 must name which delivery platforms the project develops (UI or non-UI)."""
    path = ROOT / "docs/product/requirements.md"
    if not path.is_file():
        path = ROOT / "docs/product/requirements-analysis.md"
    if not path.is_file():
        return
    label = path.name
    reqs = path.read_text(encoding="utf-8").splitlines()
    section = None
    for index, line in enumerate(reqs):
        if PLATFORM_SECTION_RE.match(line):
            body = []
            for inner in reqs[index + 1:]:
                if inner.startswith("## "):
                    break
                body.append(inner)
            section = (index + 1, body)
            break
    if section is None:
        ERRORS.append(
            f"{label}: missing ## Target Platforms and Client Forms "
            f"(目标平台与客户端形态); name target platform(s) ({'/'.join(sorted(gm.PLATFORMS))}) "
            "and whether each is in scope"
        )
        return
    line_no, body = section
    table = [
        [cell.strip() for cell in line.strip().strip("|").split("|")]
        for line in body
        if line.strip().startswith("|")
    ]
    if not table:
        # Concise `- In scope: web; app` (or `api; cli`) declaration is accepted under unified governance.
        in_scope_re = re.compile(r"^-\s*(?:In scope|Target platforms|目标平台|开发平台)[:：]\s*(.+)$", re.I)
        selected_concise: list[str] = []
        for raw in body:
            m = in_scope_re.match(raw.strip())
            if not m:
                continue
            val = re.sub(r"<!--.*?-->", "", m.group(1)).strip()
            known, unknown = gm.parse_platform_list(val)
            for u in unknown:
                ERRORS.append(f"{label}:{line_no}: unknown platform {u!r}; use {', '.join(sorted(gm.PLATFORMS))}")
            for k in known:
                if k not in selected_concise:
                    selected_concise.append(k)
        if not selected_concise:
            ERRORS.append(
                f"{label}:{line_no}: Target Platforms must declare at least one in-scope platform "
                "(e.g. `- In scope: web; app`, `- In scope: api`, or a Platform/In scope table)"
            )
        return
    header = table[0]
    platform_index = _platform_cell_index(header, ("platform", "平台"))
    scope_index = _platform_cell_index(header, ("in scope", "scope", "开发", "范围"))
    if platform_index < 0 or scope_index < 0:
        ERRORS.append(
            f"{label}:{line_no}: platform table needs Platform and "
            "In scope (是否开发) columns"
        )
        return
    selected: list[str] = []
    seen: set[str] = set()
    for cells in table[1:]:
        if _is_separator_row(cells) or not cells or not any(cells):
            continue
        if cells == header:
            continue
        raw_platform = cells[platform_index] if platform_index < len(cells) else ""
        platform = gm.normalize_platform(raw_platform)
        if not platform:
            ERRORS.append(
                f"{label}: unknown platform {raw_platform!r}; use "
                f"{', '.join(sorted(gm.PLATFORMS))}"
            )
            continue
        if platform in seen:
            ERRORS.append(
                f"{label}: duplicate platform row {platform!r}"
            )
            continue
        seen.add(platform)
        scope = (cells[scope_index] if scope_index < len(cells) else "").strip()
        scope_folded = scope.casefold()
        in_scope = scope_folded in {"yes", "y", "是", "开发", "in scope", "in-scope"}
        out_scope = scope_folded in {"no", "n", "否", "不开发", "out of scope", "out-of-scope"}
        if in_scope:
            selected.append(platform)
        elif out_scope:
            notes = [
                cell for index, cell in enumerate(cells)
                if index not in {platform_index, scope_index} and cell.strip()
            ]
            if not notes:
                ERRORS.append(
                    f"{label}: platform {platform!r} is out of scope but "
                    "has no reason/notes"
                )
        else:
            ERRORS.append(
                f"{label}: platform {platform!r} In scope value {scope!r} "
                "must be YES/NO (是/否)"
            )
    if not selected:
        ERRORS.append(
            f"{label}: Target Platforms must select at least one platform "
            f"to develop ({'/'.join(sorted(gm.PLATFORMS))})"
        )


def _change_platform_line(lines: list[str]) -> tuple[list[str], list[str]] | None:
    text = "\n".join(lines)
    match = TARGET_PLATFORM_LINE_RE.search(text)
    if not match:
        return None
    return gm.parse_platform_list(match.group(1))


def _platforms_from_section(lines: list[str], heading_re) -> tuple[list[str], list[str]]:
    found = _find_section(lines, heading_re)
    if found is None:
        return [], []
    _, body = found
    known: list[str] = []
    unknown: list[str] = []
    for _, line in body:
        stripped = line.strip()
        if not stripped or stripped.startswith("<!--"):
            continue
        if stripped.startswith("|"):
            cells = [cell.strip() for cell in stripped.strip("|").split("|")]
            if _is_separator_row(cells):
                continue
            values = cells
        elif stripped.startswith("-") or re.match(r"[0-9]+\.", stripped):
            values = [stripped.lstrip("-0123456789. ").strip()]
        else:
            continue
        for value in values:
            candidate = re.split(r"[:：]", value, maxsplit=1)[0].strip().strip("`").strip()
            name = gm.normalize_platform(candidate)
            if name and name not in known:
                known.append(name)
            elif not name and candidate and re.search(
                r"端|app|web|android|ios|harmony|mini|api|backend|cli|service|worker|sdk",
                candidate,
                re.I,
            ):
                if candidate not in unknown:
                    unknown.append(candidate)
    return known, unknown


def _extract_ui_mode_decl(text: str) -> tuple[str, str]:
    """Return (raw_value, normalized_mode) if an explicit UI mode bullet is present."""
    m = UI_MODE_LINE_RE.search(text)
    if not m:
        return "", ""
    raw = re.sub(r"<!--.*?-->", "", m.group(1)).strip().strip("`").strip()
    if not raw or raw.casefold() in {"n/a", "inherit", "default", "沿用基线", "默认", "-"}:
        return "", ""
    return raw, gm.normalize_ui_mode(raw)


def _check_change_ui_mode(change: str, us_lines: list[str]) -> None:
    us_raw, us_mode = _extract_ui_mode_decl("\n".join(us_lines))
    if us_raw and not us_mode:
        ERRORS.append(
            f"user-stories.md: unsupported UI mode {us_raw!r}; use {', '.join(gm.UI_MODES)}"
        )
    proposal_path = ROOT / "openspec/changes" / change / "proposal.md"
    prop_raw, prop_mode = "", ""
    if proposal_path.is_file():
        prop_raw, prop_mode = _extract_ui_mode_decl(proposal_path.read_text(encoding="utf-8"))
        if prop_raw and not prop_mode:
            ERRORS.append(
                f"proposal.md: unsupported UI mode {prop_raw!r}; use {', '.join(gm.UI_MODES)}"
            )
    if us_mode and prop_mode and us_mode != prop_mode:
        ERRORS.append(
            f"proposal.md UI mode ({prop_mode}) disagrees with user-stories.md ({us_mode})"
        )


def _check_change_platforms(change: str, lines: list[str]) -> list[str]:
    declared_result = _change_platform_line(lines)
    if declared_result is None:
        ERRORS.append(
            "user-stories.md: missing '- Target platforms: <"
            + "|".join(sorted(gm.PLATFORMS))
            + "> ...'"
        )
        return []
    declared, declared_unknown = declared_result
    for token in declared_unknown:
        ERRORS.append(
            f"user-stories.md: unsupported target platform {token!r}; use "
            f"{', '.join(sorted(gm.PLATFORMS))}"
        )
    if not declared:
        ERRORS.append("user-stories.md: Target platforms declares no platform")
        return declared

    proposal_path = ROOT / "openspec/changes" / change / "proposal.md"
    if not proposal_path.is_file():
        ERRORS.append(f"Missing artifact: {proposal_path.relative_to(ROOT)}")
        return declared
    proposal_lines = proposal_path.read_text(encoding="utf-8").splitlines()
    proposal_known, proposal_unknown = _platforms_from_section(
        proposal_lines, PROPOSAL_PLATFORM_HEADING_RE
    )
    for token in proposal_unknown:
        ERRORS.append(
            f"proposal.md: unsupported target platform {token!r}; use "
            f"{', '.join(sorted(gm.PLATFORMS))}"
        )
    if not proposal_known:
        ERRORS.append(
            "proposal.md: missing '## Target Platforms' section naming the platforms "
            "this Change develops"
        )
    elif set(proposal_known) != set(declared):
        ERRORS.append(
            "proposal.md Target Platforms "
            f"({', '.join(sorted(proposal_known))}) disagree with user-stories.md "
            f"({', '.join(sorted(declared))})"
        )

    roadmap_path = ROOT / ROADMAP_REL
    if roadmap_path.is_file():
        try:
            roadmap = gm.parse_roadmap(root=ROOT)
        except RuntimeError:
            roadmap = None
        if roadmap is not None:
            row, _ = _roadmap_lookup(roadmap, change)
            raw = _cell(row, "Target Platforms") if row else ""
            if raw:
                row_known, row_unknown = gm.parse_platform_list(raw)
                for token in row_unknown:
                    ERRORS.append(
                        f"{ROADMAP_REL}: Change {change!r} Target Platforms has unsupported "
                        f"value {token!r}"
                    )
                if row_known and set(row_known) != set(declared):
                    ERRORS.append(
                        f"{ROADMAP_REL}: Change {change!r} Target Platforms "
                        f"({', '.join(sorted(row_known))}) disagree with user-stories.md "
                        f"({', '.join(sorted(declared))})"
                    )
    return declared


def check_project():
    _check_project_platforms()
    workflows, objects, rd, flows, node_ids, node_flow, brs, ras, do_rows, rd_rows, rd_optional_absent = project_context()
    for label, lines in (('workflows.md', workflows), ('data-objects.csv', objects), ('rd-matrix.csv', rd)):
        if lines:
            placeholders(lines, label)
    if not flows:
        ERRORS.append('workflows.md: no FLOW-xxx headings found')
    if not node_ids:
        ERRORS.append('workflows.md: no NODE-xxx-xx table rows found; every FLOW must be decomposed into executable nodes')
    for flow in flows:
        if not any(nid.startswith('NODE-' + flow.split('-')[1]) for nid in node_ids):
            ERRORS.append(f'workflows.md: {flow} has no node rows')
    # Node table must expose role / input object / output object columns.
    header = [l for l in workflows if 'node id' in l.lower()]
    for need, en, short in (
        ('执行角色', 'executing role', 'role'),
        ('输入数据对象', 'input data object', 'input do'),
        ('输出数据对象', 'output data object', 'output do'),
    ):
        if not any((need in l or en in l.lower() or short in l.lower()) for l in header):
            ERRORS.append(f'workflows.md: node table header missing column: {need} / {en}')
    do_ids = report_duplicates([(r['data_object_id'].strip(), n) for n, r in enumerate(do_rows, 2) if r.get('data_object_id')], 'data-objects.csv')
    for r in do_rows:
        doid = (r.get('data_object_id') or '').strip()
        if doid and not doid.startswith('DO-'):
            ERRORS.append(f'data-objects.csv: {doid} should use DO- prefix')
        for field in ('data_object_name', 'definition', 'key_attributes', 'owner_role', 'source_nodes', 'status'):
            if not (r.get(field) or '').strip():
                ERRORS.append(f'data-objects.csv: {doid or "row"}: {field} is required; use N/A + reason when not applicable')
    rd_ids = report_duplicates([(r['rd_id'].strip(), n) for n, r in enumerate(rd_rows, 2) if r.get('rd_id')], 'rd-matrix.csv')
    covered_nodes = set()
    for r in rd_rows:
        rid = (r.get('rd_id') or '').strip()
        if rid and not rid.startswith('RD-'):
            ERRORS.append(f'rd-matrix.csv: {rid} should use RD- prefix')
        node = (r.get('node_id') or '').strip()
        if node and node not in node_ids:
            ERRORS.append(f'rd-matrix.csv: {rid or "row"} references unknown node_id {node!r}')
        else:
            covered_nodes.add(node)
        flow = (r.get('flow_id') or '').strip()
        if flow and flow not in flows:
            ERRORS.append(f'rd-matrix.csv: {rid or "row"} references unknown flow_id {flow!r}')
        doid = (r.get('data_object_id') or '').strip()
        if doid and doid != 'N/A' and doid not in do_ids:
            ERRORS.append(f'rd-matrix.csv: {rid or "row"} references unknown data_object_id {doid!r}')
        req = (r.get('requirement_id') or '').strip()
        if req and req not in (flows | node_ids | brs | ras | do_ids) and req != 'N/A':
            WARNINGS.append(f'rd-matrix.csv: {rid or "row"} requirement_id {req!r} is not a declared FLOW/NODE/DO/BR/RA ID')
        for bid in [x.strip() for x in (r.get('business_rule_ids') or '').replace('；', ';').replace('，', ',').split(';') if x.strip()]:
            if bid != 'N/A' and bid not in brs:
                ERRORS.append(f'rd-matrix.csv: {rid or "row"} references unknown BR ID {bid!r}')
        for field in ('rd_id', 'requirement_id', 'requirement_type', 'flow_id', 'node_id', 'node_name',
                      'role_ids', 'data_object_id', 'access_type', 'status'):
            if not (r.get(field) or '').strip():
                ERRORS.append(f'rd-matrix.csv: {rid or "row"}: {field} is required; use N/A + reason when not applicable')
    if not rd_optional_absent:
        for nid in node_ids:
            if nid not in covered_nodes:
                ERRORS.append(f'rd-matrix.csv: node {nid} has no RD row; every node must declare its data objects and roles')
        for doid in do_ids:
            if not any((r.get('data_object_id') or '').strip() == doid for r in rd_rows):
                WARNINGS.append(f'data-objects.csv: {doid} is not referenced by any RD row')
    counts = f'FLOW={len(flows)}, NODE={len(node_ids)}, DO={len(do_ids)}, RD={len(rd_ids)}, BR={len(brs)}'
    return counts


# -- Change-mode helpers ------------------------------------------------------
def _norm(value) -> str:
    return " ".join(str(value or "").strip().casefold().split())


def _cell(row: dict, label: str) -> str:
    target = _norm(label)
    for key, value in row.items():
        if _norm(key) == target:
            return str(value or "").strip()
    return ""


def _is_blank(value: str) -> bool:
    value = str(value or "").strip()
    upper = value.upper()
    return not value or upper.startswith("N/A") or upper == "PENDING"


def _row_change_id(row: dict) -> str:
    for key, value in row.items():
        if _norm(key) in gm.CHANGE_ID_KEYS:
            return str(value or "").strip()
    return ""


def _roadmap_lookup(roadmap: dict, change: str) -> tuple[dict | None, str]:
    if not gm.registered_change(roadmap, change):
        return None, ""
    row = gm.find_change(roadmap, change)
    in_main = any(
        _row_change_id(candidate) == change for candidate in roadmap.get("rows", [])
    )
    return row, "main" if in_main else "amendment"


def _amendment_approval_gap(row: dict) -> str:
    for label in AMENDMENT_APPROVAL_FIELDS:
        value = _cell(row, label)
        if _is_blank(value) or "TODO" in value.upper() or (
            value.startswith("<") and value.endswith(">")
        ):
            return label
    return ""


def _scenario_title(value: str) -> str:
    return value.strip().strip("`").strip()


def _proposal_capabilities(path: Path) -> dict:
    result = {
        "new": [],
        "modified": [],
        "new_heading": False,
        "modified_heading": False,
    }
    current = None
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        heading = HEADING_TITLE_RE.match(stripped)
        if heading:
            title = _norm(heading.group(1))
            if title == "new capabilities":
                current = "new"
                result["new_heading"] = True
            elif title == "modified capabilities":
                current = "modified"
                result["modified_heading"] = True
            else:
                current = None
            continue
        if current is None:
            continue
        match = PROPOSAL_CAP_BULLET_RE.match(stripped)
        if match:
            slug = match.group(1).strip()
            if slug and slug not in result[current]:
                result[current].append(slug)
    return result


def _check_proposal(change: str) -> None:
    change_dir = ROOT / "openspec/changes" / change
    proposal_path = change_dir / "proposal.md"
    if not proposal_path.is_file():
        ERRORS.append(
            "Missing artifact: "
            + proposal_path.relative_to(ROOT).as_posix()
            + " (required by strategy module-packages)"
        )
        proposal = {"new": [], "modified": []}
    else:
        proposal = _proposal_capabilities(proposal_path)

    registry_path = ROOT / CAPABILITIES_REL
    registered: set[str] = set()
    if not registry_path.is_file():
        ERRORS.append(
            f"{CAPABILITIES_REL}: missing capability registry "
            "(required by strategy module-packages)"
        )
    else:
        try:
            rows = gm.load_capabilities(root=ROOT)
        except RuntimeError as exc:
            ERRORS.append(str(exc))
            rows = []
        registered = {
            slug
            for row in rows
            for slug in [(row.get("capability_slug") or "").strip()]
            if slug
            and slug.upper() != "PENDING"
            and not (slug.startswith("<") and slug.endswith(">"))
        }

    for kind, label in (("new", "New Capabilities"), ("modified", "Modified Capabilities")):
        for slug in proposal[kind]:
            if slug not in registered:
                ERRORS.append(
                    f"proposal.md: {label} capability {slug!r} not found in "
                    f"{CAPABILITIES_REL}"
                )

    roadmap_path = ROOT / ROADMAP_REL
    if not roadmap_path.is_file():
        ERRORS.append(f"Missing artifact: {ROADMAP_REL}")
        return
    try:
        roadmap = gm.parse_roadmap(root=ROOT)
    except RuntimeError as exc:
        ERRORS.append(str(exc))
        return

    row, source = _roadmap_lookup(roadmap, change)
    if row is None:
        ERRORS.append(
            f"proposal.md: Change {change!r} is not registered in {ROADMAP_REL}; "
            "a Change absent from the main table requires an approved amendment row"
        )
        return

    if source == "amendment":
        gap = _amendment_approval_gap(row)
        if gap:
            ERRORS.append(
                f"{ROADMAP_REL}: amendment for Change {change!r} is not approved; "
                f"{gap} is blank or a placeholder"
            )

    primary = _cell(row, "Primary Capability")
    slice_type = _cell(row, "Slice Type")
    if _is_blank(primary):
        ERRORS.append(
            f"{ROADMAP_REL}: Change {change!r} has a blank Primary Capability"
        )
    elif primary not in registered:
        ERRORS.append(
            f"{ROADMAP_REL}: Change {change!r} Primary Capability {primary!r} not "
            f"found in {CAPABILITIES_REL}"
        )

    normalized_type = slice_type.casefold()
    if normalized_type == "initial":
        if primary and primary not in proposal["new"]:
            ERRORS.append(
                f"proposal.md: roadmap Primary Capability {primary!r} for initial "
                "Change must be listed under ### New Capabilities"
            )
    elif normalized_type == "extend":
        if primary and primary not in proposal["modified"]:
            ERRORS.append(
                f"proposal.md: roadmap Primary Capability {primary!r} for extend "
                "Change must be listed under ### Modified Capabilities"
            )
    else:
        ERRORS.append(
            f"{ROADMAP_REL}: Change {change!r} has invalid or missing Slice Type "
            f"{slice_type!r}; expected initial|extend, so capability consistency "
            "cannot be verified"
        )


def _spec_scenarios(change: str) -> tuple[set[str], int]:
    specs_dir = ROOT / "openspec/changes" / change / "specs"
    titles: set[str] = set()
    files = 0
    if not specs_dir.is_dir():
        return titles, files
    for path in sorted(specs_dir.glob("*/spec.md")):
        files += 1
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            ERRORS.append(
                f"{path.relative_to(ROOT).as_posix()}: cannot read spec: {exc}"
            )
            continue
        for line in lines:
            match = SCENARIO_HEADING_RE.match(line)
            if match:
                title = _scenario_title(match.group(1))
                if title:
                    titles.add(title)
    return titles, files


def _ac_sections(lines: list[str]) -> list[dict]:
    sections: list[dict] = []
    current: dict | None = None
    for number, line in enumerate(lines, 1):
        match = AC_SECTION_RE.match(line)
        if match:
            current = {"id": match.group(1), "line": number, "body": []}
            sections.append(current)
            continue
        if line.startswith("#"):
            current = None
            continue
        if current is not None:
            current["body"].append((number, line))
    return sections


def _ac_table_entries(lines: list[str]) -> list[dict]:
    """Parse compact Markdown AC index tables (`| AC-001 | <Scenario> | ... |`).

    Only tables outside Acceptance Walkthrough / Data Object Operations sections
    whose header starts with an AC column are recognized so walkthrough tables
    are never mistaken for AC definitions.
    """
    entries: list[dict] = []
    in_excluded_section = False
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.startswith("## "):
            in_excluded_section = bool(
                WALKTHROUGH_HEADING_RE.match(line) or DO_OPS_HEADING_RE.match(line)
            )
            i += 1
            continue
        if in_excluded_section:
            i += 1
            continue
        stripped = line.strip()
        if stripped.startswith("|") and i + 1 < len(lines):
            next_cells = [c.strip() for c in lines[i + 1].strip().strip("|").split("|")]
            if lines[i + 1].strip().startswith("|") and _is_separator_row(next_cells):
                header = [c.strip() for c in stripped.strip("|").split("|")]
                first_col = _norm(header[0]) if header else ""
                if first_col in {"ac", "ac id", "ac编号", "ac 编号", "验收标准"} or first_col.startswith("ac "):
                    scen_i = -1
                    pos_i = -1
                    for idx, col in enumerate(header):
                        low = _norm(col)
                        if scen_i < 0 and ("scenario" in low or "场景" in low):
                            scen_i = idx
                        if pos_i < 0 and ("slice position" in low or "切片位置" in low):
                            pos_i = idx
                    j = i + 2
                    while j < len(lines) and lines[j].strip().startswith("|"):
                        cells = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                        if cells:
                            m = re.match(r"^(AC-\d{3})\b", cells[0].strip().strip("`"))
                            if m:
                                scen_vals: list[tuple[int, str]] = []
                                if 0 <= scen_i < len(cells):
                                    raw_scen = cells[scen_i].strip()
                                    for part in re.split(r"[;；]", raw_scen):
                                        title = _scenario_title(part)
                                        if title:
                                            scen_vals.append((j + 1, title))
                                pos_val = None
                                if 0 <= pos_i < len(cells):
                                    raw_pos = cells[pos_i].strip().strip("`").strip()
                                    if raw_pos and raw_pos not in {"-", "—", "–"} and not raw_pos.upper().startswith("N/A"):
                                        pos_val = (j + 1, raw_pos)
                                entries.append({
                                    "id": m.group(1),
                                    "line": j + 1,
                                    "scenarios": scen_vals,
                                    "position": pos_val,
                                })
                        j += 1
                    i = j
                    continue
        i += 1
    return entries


def _find_section(lines: list[str], heading_re) -> tuple[int, list[str]] | None:
    for index, line in enumerate(lines):
        if heading_re.match(line):
            body = []
            for number, inner in enumerate(lines[index + 1:], index + 2):
                if inner.startswith("## "):
                    break
                body.append((number, inner))
            return index + 1, body
    return None


def _check_walkthrough(
    lines: list[str], positions: dict[str, str], ac_ids: set[str]
) -> None:
    found = _find_section(lines, WALKTHROUGH_HEADING_RE)
    if found is None:
        ERRORS.append(
            "user-stories.md: missing ## Acceptance Walkthrough / ## 验收走查 section"
        )
        return
    line_no, body = found
    listed: list[str] = []
    for _, line in body:
        listed.extend(re.findall(r"AC-\d{3}", line))
    if not listed:
        ERRORS.append(
            f"user-stories.md:{line_no}: Acceptance Walkthrough lists no AC IDs"
        )
        return
    for ac in sorted(set(listed)):
        if ac not in ac_ids:
            ERRORS.append(
                f"user-stories.md:{line_no}: Acceptance Walkthrough references "
                f"undefined {ac}"
            )
    if positions:
        covered = {positions[ac] for ac in listed if ac in positions}
        missing = SLICE_POSITIONS - covered
        if missing:
            # Advisory: small, backend-only or fix Changes may legitimately lack a
            # position. Recommend coverage and a one-line reason; do not fail.
            reason_given = any(
                re.search(r"(理由|原因|reason|not applicable|N/A)", line, re.I)
                for _, line in body
            )
            if not reason_given:
                ADVISORIES.append(
                    f"user-stories.md:{line_no}: Acceptance Walkthrough does not cover Slice "
                    "position(s) " + ", ".join(sorted(missing))
                    + "; cover them or add a one-line reason (理由 / Reason)"
                )


def _check_budget(lines: list[str], ac_count: int) -> None:
    if ac_count <= AC_BUDGET:
        return
    approved = False
    for line in lines:
        match = BUDGET_EXCEPTION_RE.match(line.strip())
        if not match:
            continue
        value = match.group(1).strip()
        if _is_blank(value):
            continue
        if "TODO" in value.upper() or (
            value.startswith("<") and value.endswith(">")
        ):
            continue
        if BUDGET_SEPARATOR_RE.match(value):
            approved = True
    if not approved:
        ERRORS.append(
            f"user-stories.md: AC count {ac_count} exceeds {AC_BUDGET}; add a line "
            '"Budget exception: <approver> — <reason>"'
        )


def _check_stories_and_scenarios(change: str, lines: list[str]) -> None:
    sections = _ac_sections(lines)
    table_entries = _ac_table_entries(lines)
    scenario_titles, spec_files = _spec_scenarios(change)
    norm_scenarios = {_norm(title): title for title in scenario_titles}
    matched_titles: set[str] = set()
    positions: dict[str, str] = {}
    all_ac_ids: set[str] = set()

    def _validate_ac_item(
        ac: str,
        line_no: int,
        scenario_values: list[tuple[int, str]],
        position_value: tuple[int, str] | None,
    ) -> None:
        all_ac_ids.add(ac)
        if not scenario_values:
            ERRORS.append(
                f'user-stories.md:{line_no}: {ac} is missing '
                '"- Scenario: <spec Scenario title>" (or Scenario column)'
            )
        for number, value in scenario_values:
            if not value:
                ERRORS.append(
                    f"user-stories.md:{number}: {ac} has a blank Scenario reference"
                )
                continue
            key = _norm(value)
            if key in norm_scenarios:
                matched_titles.add(norm_scenarios[key])
            elif spec_files:
                ERRORS.append(
                    f"user-stories.md:{number}: {ac} references unknown spec "
                    f"Scenario {value!r}"
                )
        # Slice position is optional; validate strictly when present.
        if position_value is not None:
            value = position_value[1].casefold()
            if value not in SLICE_POSITIONS:
                ERRORS.append(
                    f"user-stories.md:{position_value[0]}: {ac} has invalid Slice "
                    f"position {position_value[1]!r}; expected entry|behavior|result"
                )
            else:
                positions[ac] = value

    for section in sections:
        scenario_values = []
        position_value = None
        for number, line in section["body"]:
            match = SCENARIO_LINE_RE.match(line)
            if match:
                scenario_values.append((number, _scenario_title(match.group(1))))
            match = SLICE_POSITION_RE.match(line)
            if match:
                position_value = (number, match.group(1).strip())
        _validate_ac_item(section["id"], section["line"], scenario_values, position_value)

    for entry in table_entries:
        _validate_ac_item(
            entry["id"], entry["line"], entry["scenarios"], entry["position"]
        )

    for title in sorted(scenario_titles - matched_titles):
        ERRORS.append(
            f"spec Scenario {title!r} is not referenced by any AC - Scenario: line"
        )

    _check_walkthrough(lines, positions, all_ac_ids)
    _check_budget(lines, len(sections) + len(table_entries))


def _load_project_do_ids() -> set[str]:
    path = ROOT / "docs/product/domain-model.csv"
    if not path.is_file():
        path = ROOT / "docs/product/data-objects.csv"
    if not path.is_file():
        return set()
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or "data_object_id" not in reader.fieldnames:
            return set()
        return {
            (row.get("data_object_id") or "").strip()
            for row in reader
            if (row.get("data_object_id") or "").strip()
        }


def _check_do_operations(lines: list[str], ac_ids: set[str]) -> None:
    found = _find_section(lines, DO_OPS_HEADING_RE)
    if found is None:
        ADVISORIES.append(
            "user-stories.md: missing ## Data Object Operations & Events / "
            "## 数据对象操作与事件 section; add per-DO CRUD/source/destination/"
            "events inventory or mark N/A + reason"
        )
        return
    line_no, body = found
    content_lines = [
        (num, line.strip())
        for num, line in body
        if line.strip() and not line.lstrip().startswith(">")
    ]
    if any(
        not text.startswith("|") and DO_OPS_NA_RE.match(text)
        for _, text in content_lines
    ):
        return

    table_lines = [(num, text) for num, text in content_lines if text.startswith("|")]
    data_rows: list[tuple[int, str]] = []
    seen_separator = False
    for num, text in table_lines:
        stripped = text.strip("|").replace(" ", "").replace("-", "").replace(":", "").replace("|", "")
        if not stripped:
            seen_separator = True
            continue
        if seen_separator:
            data_rows.append((num, text))

    if not data_rows:
        ERRORS.append(
            f"user-stories.md:{line_no}: Data Object Operations & Events has no "
            "table rows and no 'N/A + reason'"
        )
        return

    known_dos = _load_project_do_ids()
    for row_num, raw in data_rows:
        cells = [c.strip() for c in raw.strip().strip("|").split("|")]
        if len(cells) < 9:
            ERRORS.append(
                f"user-stories.md:{row_num}: Data Object Operations & Events row "
                f"has {len(cells)} column(s); expected at least 9"
            )
        if any(not c for c in cells) or not cells[0] or cells[0] in {"-", "—", "–"}:
            ERRORS.append(
                f"user-stories.md:{row_num}: Data Object Operations & Events row "
                "has blank cell(s); fill AC-xxx, '-', or 'N/A'"
            )
        if known_dos:
            for do_ref in sorted(set(re.findall(r"DO-\d{3}", raw))):
                if do_ref not in known_dos:
                    ERRORS.append(
                        f"user-stories.md:{row_num}: Data Object Operations & Events "
                        f"references unknown {do_ref}"
                    )
        for ac_ref in sorted(set(re.findall(r"AC-\d{3}", raw))):
            if ac_ref not in ac_ids:
                ERRORS.append(
                    f"user-stories.md:{row_num}: Data Object Operations & Events "
                    f"references undefined {ac_ref}"
                )


def check_change(change):
    base = ROOT / 'openspec/changes' / change / 'design'
    us_lines = read_lines(base / 'user-stories.md')
    placeholders(us_lines, 'user-stories.md')
    uss = report_duplicates(ids_from(us_lines, r'^\|\s*(US-\d{3})\s*\|'), 'user-stories.md')
    ac_pairs = ids_from(us_lines, r'^###\s+(AC-\d{3})\b') + [
        (entry["id"], entry["line"]) for entry in _ac_table_entries(us_lines)
    ]
    acs = report_duplicates(ac_pairs, 'user-stories.md')
    if not uss:
        ERRORS.append('user-stories.md: no US-xxx table rows found')
    if not acs:
        ERRORS.append('user-stories.md: no AC-xxx sections or AC index table rows found')
    # US rows are markdown tables, not CSV; parse AC references directly.
    for n, line in enumerate(us_lines, 1):
        m = re.match(r'^\|\s*(US-\d{3})\s*\|', line)
        if not m:
            continue
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        refs = re.findall(r'AC-\d{3}', line)
        if not refs:
            ERRORS.append(f'user-stories.md:{n}: {m.group(1)} has no AC reference')
        for ac in refs:
            if ac not in acs:
                ERRORS.append(f'user-stories.md:{n}: {m.group(1)} references undefined {ac}')
        if len(cells) < 6:
            WARNINGS.append(f'user-stories.md:{n}: {m.group(1)} row has fewer than 6 columns')
    # Cross-check project IDs referenced by the proposal-level artifacts.
    consolidated_reqs = ROOT / 'docs/product/requirements.md'
    wf_path = ROOT / 'docs/product/workflows.md'
    if not wf_path.is_file() and consolidated_reqs.is_file():
        wf_path = consolidated_reqs
    workflows = read_lines(wf_path)
    flows = set(re.findall(r'^#{2,3}\s+(FLOW-\d{3})\b', '\n'.join(workflows), re.M))
    nodes = set(re.findall(r'NODE-\d{3}-\d{2}', '\n'.join(workflows)))
    br_path = ROOT / 'docs/product/business-rules.md'
    if not br_path.is_file() and consolidated_reqs.is_file():
        br_path = consolidated_reqs
    rules = read_lines(br_path)
    brs = set(re.findall(r'BR-\d{3}', '\n'.join(rules)))
    for ref in set(re.findall(r'FLOW-\d{3}', '\n'.join(us_lines))):
        if flows and ref not in flows:
            ERRORS.append(f'user-stories.md: references unknown {ref}')
    for ref in set(re.findall(r'NODE-\d{3}-\d{2}', '\n'.join(us_lines))):
        if nodes and ref not in nodes:
            ERRORS.append(f'user-stories.md: references unknown {ref}')
    for ref in set(re.findall(r'BR-\d{3}', '\n'.join(us_lines))):
        if brs and ref not in brs:
            ERRORS.append(f'user-stories.md: references unknown {ref}')

    _check_change_ui_mode(change, us_lines)
    try:
        strategy = gm.strategy(root=ROOT)
    except RuntimeError as exc:
        ERRORS.append(str(exc))
        strategy = 'none'
    if strategy != 'none':
        _check_change_platforms(change, us_lines)
        if strategy == 'module-packages':
            _check_proposal(change)
        _check_stories_and_scenarios(change, us_lines)
        _check_do_operations(us_lines, acs)
    return f'US={len(uss)}, AC={len(acs)}'


def _parse_args(argv):
    global ROOT
    args = list(sys.argv[1:] if argv is None else argv)
    strict = '--strict' in args
    args = [a for a in args if a != '--strict']
    change = None
    if '--root' in args:
        ridx = args.index('--root')
        if ridx + 1 >= len(args):
            print('Usage: check-requirements.py [--change <change-id>] [--root <dir>] [--strict]', file=sys.stderr)
            return None, strict, 2
        ROOT = Path(args[ridx + 1]).resolve()
        args = args[:ridx] + args[ridx + 2:]
    if '--change' in args:
        idx = args.index('--change')
        if idx + 1 >= len(args):
            print('Usage: check-requirements.py [--change <change-id>] [--root <dir>] [--strict]', file=sys.stderr)
            return None, strict, 2
        change = args[idx + 1]
        if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', change):
            print('Invalid change-id', file=sys.stderr)
            return None, strict, 2
        args = args[:idx] + args[idx + 2:]
    if args:
        print('Usage: check-requirements.py [--change <change-id>] [--root <dir>] [--strict]', file=sys.stderr)
        return None, strict, 2
    return change, strict, 0


def main(argv=None):
    global ERRORS, WARNINGS, ADVISORIES
    ERRORS = []
    WARNINGS = []
    ADVISORIES = []
    change, strict, code = _parse_args(argv)
    if code:
        return code
    counts = check_change(change) if change else check_project()
    for w in WARNINGS:
        print('WARN:', w)
    for a in ADVISORIES:
        print('WARN (advisory):', a)
    for e in ERRORS:
        print('ERROR:', e)
    if ERRORS or (strict and WARNINGS):
        print(f'Requirements check failed: {len(ERRORS)} error(s), {len(WARNINGS)} warning(s).')
        return 1
    scope = f'Change {change}' if change else 'project requirement business'
    print(f'Declared IDs: {counts}')
    print(f'Requirements artifact structure check passed ({scope}).')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
