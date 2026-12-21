#!/usr/bin/env python3
"""Validate the Stage 06 UI/prototype handoff index & Requirements-UI consistency review.

Design-file internal structure (HTML tags, data-node-id attributes, CSS tokens,
CDN rules, MCP read logs, framework design code, and geometry tables) is
delegated to the design software / design Skill rather than enforced here.

Stage 06 enforces only:
1. Lightweight design source declaration and PAGE-### platform index
   (`design/figma-audit.md`), accepting any design or prototype format
   (HTML, Figma, Pencil, MasterGo, Axure, prototype link/file, etc.).
2. Bidirectional Requirements Coverage (`US-###`/`AC-###` <-> `PAGE-###`) across
   `design_first_platforms` so no requirement or page is silently dropped.
3. Mandatory 6-dimension Requirements-UI Consistency Check (`evidence/ui-review.md`
   or inline in `figma-audit.md`) plus recorded discrepancies (`UI-DIFF-###`)
   presented to and approved by the user reviewer (`APPROVED` / `APPROVED_WITH_DIFFS`).

`design/figma-layout.csv` is strictly opt-in (consumed as a Stage 09 advisory
visual reference check when present; omitting it never blocks Stage 06/07).
"""
from pathlib import Path
import csv, re, sys

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
USAGE_MSG = (
    "Usage: check-figma-audit.py --change <change-id> [--root <dir>] "
    "[--no-ui|--requirements-direct --reason <reason>] [--strict] [--require-framework]"
)
args = sys.argv[1:]
strict = "--strict" in args
require_framework = "--require-framework" in args
no_ui = "--no-ui" in args
requirements_direct = "--requirements-direct" in args
change = None
reason = None
if "--root" in args:
    ridx = args.index("--root")
    if ridx + 1 >= len(args):
        print(USAGE_MSG, file=sys.stderr)
        sys.exit(2)
    ROOT = Path(args[ridx + 1]).resolve()
    args = args[:ridx] + args[ridx + 2:]
if "--change" in args:
    idx = args.index("--change")
    if idx + 1 >= len(args):
        print(USAGE_MSG, file=sys.stderr)
        sys.exit(2)
    change = args[idx + 1]
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", change):
        print("Invalid change-id", file=sys.stderr)
        sys.exit(2)
    args = args[:idx] + args[idx + 2:]
if "--reason" in args:
    idx = args.index("--reason")
    if idx + 1 >= len(args):
        print("--reason requires a value", file=sys.stderr)
        sys.exit(2)
    reason = args[idx + 1]
    args = args[:idx] + args[idx + 2:]
args = [a for a in args if a not in {"--strict", "--no-ui", "--requirements-direct", "--require-framework"}]
if args or not change or (no_ui and requirements_direct):
    print(USAGE_MSG, file=sys.stderr)
    sys.exit(2)
if (no_ui or requirements_direct) and (not reason or not reason.strip()):
    flag = "--no-ui" if no_ui else "--requirements-direct"
    print(f"{flag} requires --reason <reason>", file=sys.stderr)
    sys.exit(2)

base = ROOT / "openspec/changes" / change / "design"
AUDIT = base / "figma-audit.md"
LAYOUT = base / "figma-layout.csv"
USER_STORIES = base / "user-stories.md"

LAYOUT_REQUIRED = [
    "page_id", "route", "element_id", "figma_node_id", "x", "y", "width", "height",
    "dom_selector", "assert_geometry", "assert_text", "tolerance_px",
    "text_content", "font_size", "font_weight", "notes",
]
PAGE_RE = re.compile(r"PAGE-\d{3}")
PLATFORMS = gm.PLATFORMS


def normalize_platform(value):
    return gm.normalize_platform(value)


def section(text, title):
    start = text.find(title)
    if start < 0:
        return ""
    end = text.find("\n## ", start + len(title))
    return text[start:end if end >= 0 else len(text)]


def section_any(text, *titles):
    for title in titles:
        found = section(text, title)
        if found:
            return found
    return ""


SOURCE_SEC = ("## 设计来源与选择", "## Design Source and Selection")
PAGE_SEC = ("## PAGE 与节点", "## PAGEs and Nodes", "## 页面索引", "## Page Index")
UI_SEC = ("## UI 评审", "## UI Review")
COVERAGE_SEC = ("## 需求覆盖", "## Requirements Coverage")
CONSISTENCY_SEC = ("## 需求与 UI 一致性检查", "## Requirements-UI Consistency Check")
DISCREPANCY_SEC = ("## 差异与评审决策", "## Discrepancies & Decisions")

CONSISTENCY_DIMENSIONS = (
    ("Scope & Entry", "范围与入口覆盖", ("scope", "entry", "范围", "入口")),
    ("Data & Fields", "字段与信息展示", ("data", "field", "字段", "信息展示")),
    ("Actions & Flow", "交互操作与流程跳转", ("action", "flow", "交互", "操作", "流程")),
    ("Business Rules & Boundaries", "业务规则与边界约束", ("business rule", "boundar", "业务规则", "边界", "规则")),
    ("States & Exceptions", "状态与异常覆盖", ("state", "exception", "状态", "异常")),
    ("Platform & Role", "角色权限与多端差异", ("platform", "role", "角色", "权限", "多端", "平台")),
)
CONSISTENCY_STATUSES = {"CONSISTENT", "PARTIAL", "INCONSISTENT", "N/A"}
CONSISTENCY_CONCLUSIONS = {"CONSISTENT", "CONSISTENT_WITH_DIFFS", "INCONSISTENT"}
PLACEHOLDER_VALUES = {"", "-", "—", "none", "n/a", "无", "pending", "todo", "tbd"}
LOCAL_DESIGN_FILE_RE = re.compile(
    r"^(?:(?:openspec|design|ui-html|prototype|prototypes|docs)/|\.?/)?[^\s`\"']+\.(?:html?|pen|fig|sketch|xd|rp|svg|png|jpe?g|webp|pdf)$",
    re.I,
)


def _is_placeholder_text(value: str) -> bool:
    cleaned = value.strip().strip("`").strip().casefold()
    if cleaned in PLACEHOLDER_VALUES:
        return True
    return bool(re.fullmatch(r"<[^>]+>", cleaned))


def _match_consistency_dimension(label: str) -> str:
    lowered = label.strip().strip("`").casefold()
    for en_name, zh_name, keywords in CONSISTENCY_DIMENSIONS:
        if lowered == en_name.casefold() or lowered == zh_name.casefold():
            return en_name
        if any(k in lowered for k in keywords):
            return en_name
    return ""


def table_rows(section_text, skip_first=()):
    rows = []
    for line in section_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        if re.match(r"^\|[\s:|-]+\|$", stripped):
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if cells and cells[0] in skip_first:
            continue
        rows.append(cells)
    return rows


def table_header(section_text):
    for line in section_text.splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        if re.match(r"^\|[\s:|-]+\|$", stripped):
            continue
        return [c.strip() for c in stripped.strip("|").split("|")]
    return []


def header_index(header, label):
    target = label.casefold()
    for index, cell in enumerate(header):
        if cell.casefold() == target or target in cell.casefold():
            return index
    return -1


def cell_at(row, index, default=""):
    if 0 <= index < len(row):
        return row[index]
    return default


def resolve_asset(path_value):
    raw = path_value.strip().strip("`").strip().split("#", 1)[0].split("?", 1)[0].strip()
    if not raw or re.match(r"^https?://", raw, re.I):
        return None
    candidates = [base / raw, ROOT / raw]
    if raw.startswith("design/"):
        candidates.append(base / raw[len("design/"):])
    if raw.startswith("ui-html/"):
        candidates.append(base / raw)
    return next((p for p in candidates if p.is_file()), None)


def _looks_like_local_file_ref(value: str) -> bool:
    cleaned = value.strip().strip("`").strip().split("#", 1)[0].split("?", 1)[0].strip()
    if not cleaned or re.match(r"^(?:https?|figma|mastergo|pencil)://", cleaned, re.I):
        return False
    return bool(LOCAL_DESIGN_FILE_RE.fullmatch(cleaned))


def validate_ui_review_consistency(
    review_path: Path, require_check: bool
) -> tuple[str, list[str], list[str]]:
    """Validate the 6-dimension Requirements-UI Consistency Check in the UI review report."""
    rev_errors: list[str] = []
    rev_advisories: list[str] = []
    review_text = review_path.read_text(encoding="utf-8", errors="replace")
    cons_section = section_any(review_text, *CONSISTENCY_SEC)
    if not cons_section:
        if require_check:
            rev_errors.append(
                f"UI review report ({review_path.name}) must include "
                "'## Requirements-UI Consistency Check' / '## 需求与 UI 一致性检查' "
                "(use templates/change-assets/evidence/ui-review.md)"
            )
        return "", rev_errors, rev_advisories

    m_overall = re.search(
        r"^- (?:总体一致性结论|Overall consistency)[:：]\s*`?([A-Za-z_]+)`?\s*$",
        review_text,
        re.M | re.I,
    )
    overall = m_overall.group(1).strip().upper() if m_overall else ""
    if not overall:
        rev_errors.append(
            f"UI review report ({review_path.name}) is missing "
            "'- Overall consistency: CONSISTENT | CONSISTENT_WITH_DIFFS | INCONSISTENT' / '- 总体一致性结论：'"
        )
    elif overall not in CONSISTENCY_CONCLUSIONS:
        rev_errors.append(
            f"UI review report ({review_path.name}): Overall consistency {overall!r} must be one of "
            f"{sorted(CONSISTENCY_CONCLUSIONS)}"
        )

    header = table_header(cons_section)
    rows = table_rows(cons_section, skip_first=("Dimension", "维度", "检查维度"))
    dim_i = header_index(header, "dimension") if header else -1
    if dim_i < 0 and header:
        dim_i = header_index(header, "维度")
    status_i = header_index(header, "status") if header else -1
    if status_i < 0 and header:
        status_i = header_index(header, "状态")
    find_i = header_index(header, "finding") if header else -1
    if find_i < 0 and header:
        find_i = header_index(header, "discrepancy")
    if find_i < 0 and header:
        find_i = header_index(header, "差异")
    if find_i < 0 and header:
        find_i = header_index(header, "发现")
    if find_i < 0 and header:
        find_i = header_index(header, "说明")

    if dim_i < 0 or status_i < 0 or find_i < 0:
        rev_errors.append(
            f"UI review report ({review_path.name}) Requirements-UI Consistency Check table must include "
            "Dimension, Status, and Findings / Discrepancy columns"
        )
        return overall, rev_errors, rev_advisories

    seen_dims: dict[str, tuple[str, str]] = {}
    flagged_dims: list[tuple[str, str, str]] = []
    for cells in rows:
        dim_raw = cell_at(cells, dim_i)
        dim_key = _match_consistency_dimension(dim_raw)
        if not dim_key:
            continue
        status = cell_at(cells, status_i).strip().strip("`").upper()
        findings = cell_at(cells, find_i).strip()
        seen_dims[dim_key] = (status, findings)
        if status not in CONSISTENCY_STATUSES:
            rev_errors.append(
                f"Requirements-UI Consistency Check ({dim_key}): invalid Status {status!r} "
                f"(allowed: {', '.join(sorted(CONSISTENCY_STATUSES))})"
            )
        elif status == "N/A" and _is_placeholder_text(findings):
            rev_errors.append(
                f"Requirements-UI Consistency Check ({dim_key}): N/A requires a concrete reason in Findings / Discrepancy"
            )
        elif status in {"PARTIAL", "INCONSISTENT"}:
            flagged_dims.append((dim_key, status, findings))

    for en_name, zh_name, _ in CONSISTENCY_DIMENSIONS:
        if en_name not in seen_dims:
            rev_errors.append(
                f"Requirements-UI Consistency Check is missing required dimension: {en_name} ({zh_name})"
            )

    disc_section = section_any(review_text, *DISCREPANCY_SEC)
    disc_rows = [
        r for r in table_rows(disc_section, skip_first=("Diff ID", "差异 ID", "差异编号"))
        if any(not _is_placeholder_text(c) for c in r)
    ]

    if flagged_dims and overall == "CONSISTENT":
        rev_errors.append(
            "Requirements-UI Consistency Check: Overall consistency cannot be CONSISTENT when "
            "dimension(s) are PARTIAL or INCONSISTENT: "
            + ", ".join(f"{d}={s}" for d, s, _ in flagged_dims)
        )

    needs_discrepancy = bool(flagged_dims) or overall in {"CONSISTENT_WITH_DIFFS", "INCONSISTENT"}
    if needs_discrepancy:
        missing_notes = [d for d, _, f in flagged_dims if _is_placeholder_text(f)]
        if missing_notes and not disc_rows:
            rev_errors.append(
                "Requirements-UI Consistency Check: PARTIAL/INCONSISTENT dimension(s) must document "
                "a concrete discrepancy in Findings / Discrepancy or Discrepancies & Decisions: "
                + ", ".join(missing_notes)
            )
        elif not flagged_dims and not disc_rows:
            rev_errors.append(
                f"Requirements-UI Consistency Check: Overall consistency is {overall} but no discrepancy is documented"
            )
        else:
            rev_advisories.append(
                f"Requirements-UI consistency is {overall} with documented discrepancies "
                "(allowed to proceed when reviewer approves)."
            )

    return overall, rev_errors, rev_advisories


def load_csv(path, required, label):
    if not path.is_file():
        return None
    with path.open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = set(reader.fieldnames or [])
        missing = [c for c in required if c not in fields]
        if missing:
            return [{"__error__": f"{label} missing columns: {', '.join(missing)}"}]
        return [{(k or ""): (v or "").strip() for k, v in row.items()} for row in reader]


def numeric(value):
    try:
        float(str(value).strip())
        return True
    except ValueError:
        return False


def page_ids_from_rows(rows):
    ids = []
    for cells in rows:
        if not cells:
            continue
        match = re.search(r"PAGE-\d{3}", cells[0])
        if match and match.group(0) not in ids:
            ids.append(match.group(0))
    return ids


def declared_platforms():
    """Read the Change-level '<platforms>' declaration from user-stories.md."""
    if not USER_STORIES.is_file():
        return None
    text = USER_STORIES.read_text(encoding="utf-8")
    match = re.search(
        r"^- (?:目标平台|Target platforms)[:：]\s*(.+)$", text, re.M | re.I
    )
    if not match:
        return None
    known, _ = gm.parse_platform_list(match.group(1))
    return known


def count_pages_by_platform(page_platforms):
    counts = {}
    for platform in page_platforms:
        if platform:
            counts[platform] = counts.get(platform, 0) + 1
    return counts


# --- Fast-path skip modes (no-ui / requirements-direct) ---
if no_ui:
    if AUDIT.is_file() and AUDIT.stat().st_size:
        text = AUDIT.read_text(encoding="utf-8")
        if not re.search(r"^- (?:设计来源状态|Design source status)[:：]\s*N/A\s*$", section_any(text, *SOURCE_SEC), re.M):
            print("ERROR: --no-ui declared but design/figma-audit.md does not declare Design source status: N/A (设计来源状态：N/A); update it or drop --no-ui")
            sys.exit(1)
    print(f"UI design audit check passed: this Change explicitly has no UI. Reason: {reason}")
    sys.exit(0)

if requirements_direct:
    if AUDIT.is_file() and AUDIT.stat().st_size:
        text = AUDIT.read_text(encoding="utf-8")
        if not re.search(r"^- (?:设计来源状态|Design source status)[:：]\s*DIRECT_FROM_REQUIREMENTS\s*$", section_any(text, *SOURCE_SEC), re.M | re.I):
            print(
                "ERROR: --requirements-direct declared but design/figma-audit.md does not declare "
                "Design source status: DIRECT_FROM_REQUIREMENTS (设计来源状态：DIRECT_FROM_REQUIREMENTS); "
                "update it or drop --requirements-direct"
            )
            sys.exit(1)
    print(
        "UI design audit check passed: this Change uses requirements-direct "
        f"(Stage 06 visual design skipped; UI actions & wiring remain HARD). Reason: {reason}"
    )
    sys.exit(0)

if not AUDIT.is_file() or not AUDIT.stat().st_size:
    print(f"ERROR: missing UI design handoff contract: {AUDIT.relative_to(ROOT)}")
    print("UI/prototype Changes must record PAGE index, Requirements Coverage, and Requirements-UI Consistency Review.")
    sys.exit(1)

text = AUDIT.read_text(encoding="utf-8")
source_section = section_any(text, *SOURCE_SEC)
if re.search(r"^- (?:设计来源状态|Design source status)[:：]\s*N/A\s*$", source_section, re.M):
    if not re.search(r"^- (?:无 UI 理由|Reason for no UI)[:：]\s*\S", source_section, re.M):
        print("ERROR: a no-UI Change must write '- 无 UI 理由：<原因>' / '- Reason for no UI: <reason>' under Design Source and Selection")
        sys.exit(1)
    print("UI design audit check passed: this Change declares no UI in figma-audit.md.")
    sys.exit(0)
if re.search(r"^- (?:设计来源状态|Design source status)[:：]\s*DIRECT_FROM_REQUIREMENTS\s*$", source_section, re.M | re.I):
    if not re.search(
        r"^- (?:跳过 UI 设计理由|直出理由|Reason for skipping UI design|Reason for requirements-direct|Reason|理由)[:：]\s*\S",
        source_section,
        re.M | re.I,
    ):
        print(
            "ERROR: a requirements-direct Change must write "
            "'- Reason for skipping UI design: <reason>' / '- 跳过 UI 设计理由：<原因>' under Design Source and Selection"
        )
        sys.exit(1)
    print(
        "UI design audit check passed: this Change declares requirements-direct in figma-audit.md "
        "(Stage 06 visual design skipped; UI actions & wiring remain HARD)."
    )
    sys.exit(0)

errors, warnings = [], []
advisories: list[str] = []

# --- 1. Minimal required sections (design-tool internal structure is delegated to design Skills) ---
required_sections = [
    SOURCE_SEC,
    PAGE_SEC,
    UI_SEC,
]
for aliases in required_sections:
    if not section_any(text, *aliases):
        errors.append(f"missing section: {' / '.join(aliases[:2])}")

source_line = re.search(
    r"^- (?:设计来源|Design source(?: selection)?)[:：]\s*(.+)$",
    source_section,
    re.M | re.I,
)
source_value = source_line.group(1).strip() if source_line else ""
if not source_value or _is_placeholder_text(source_value):
    errors.append(
        "Design Source and Selection must state a concrete '- Design source: <HTML / Figma / Pencil / MasterGo / Prototype / ...>' / '- 设计来源：'"
    )
if not re.search(r"^- (?:设计来源状态|Design source status)[:：]\s*APPROVED\s*$", source_section, re.M):
    errors.append("Design Source and Selection must mark '- 设计来源状态：APPROVED' / '- Design source status: APPROVED'")

# --- 2. Target platform declaration (Change-level) ---
ui_ctx = gm.resolve_ui_context(ROOT, change)
target_platforms = declared_platforms()
if require_framework:
    if target_platforms is None:
        errors.append(
            "design/user-stories.md must declare '- Target platforms: <"
            + "|".join(sorted(PLATFORMS))
            + "> ...'"
        )
    elif not target_platforms:
        errors.append("design/user-stories.md Target platforms declares no usable platform")
    else:
        unknown = [p for p in target_platforms if p not in PLATFORMS]
        if unknown:
            errors.append(
                "design/user-stories.md Target platforms contains unsupported value(s): "
                + ", ".join(unknown)
                + f" (allowed: {', '.join(sorted(PLATFORMS))})"
            )

# --- 3. Lightweight PAGE index (no internal HTML/token/node-tag inspection) ---
page_section = section_any(text, *PAGE_SEC)
page_rows = table_rows(page_section, skip_first=("PAGE ID", "页面 ID"))
page_header = table_header(page_section)
platform_index = header_index(page_header, "platform") if page_header else -1
if platform_index < 0 and page_header:
    platform_index = header_index(page_header, "平台")
ref_index = -1
if page_header:
    for col_name in ("design source ref", "source ref", "prototype", "link", "file", "node", "原型", "设计稿", "链接", "节点", "路径"):
        ref_index = header_index(page_header, col_name)
        if ref_index >= 0:
            break

pages = page_ids_from_rows(page_rows)
if not pages:
    errors.append("PAGEs and Nodes must declare at least one PAGE-###; use Design source status: N/A or DIRECT_FROM_REQUIREMENTS when Stage 06 visual design is not used.")

page_platforms = []
if require_framework and platform_index < 0:
    errors.append("PAGEs and Nodes table must carry a Platform column (web/app/android/ios/harmonyos/mini-program/h5/desktop/pda)")

for pid in pages:
    row = next((r for r in page_rows if r and pid in r[0]), None)
    if not row or len(row) < 2:
        errors.append(f"{pid}: PAGEs and Nodes row incomplete (expected PAGE ID + platform/design reference)")
        continue
    platform = normalize_platform(cell_at(row, platform_index)) if platform_index >= 0 else ""
    if require_framework and not platform:
        errors.append(
            f"{pid}: Platform must be a canonical value ({', '.join(sorted(PLATFORMS))})"
        )
    elif platform and platform not in PLATFORMS:
        errors.append(f"{pid}: unknown platform {cell_at(row, platform_index)!r}")
    page_platforms.append(platform)

    # Verify a non-empty design/prototype reference (URL, node ID, or local path).
    # If a local file path is specified, check file existence ONLY (no internal tag/token audit).
    ref_val = cell_at(row, ref_index) if ref_index >= 0 else (row[2] if len(row) > 2 else row[1])
    if _is_placeholder_text(ref_val):
        errors.append(f"{pid}: missing design/prototype reference (URL, node/frame ID, or file path)")
    elif _looks_like_local_file_ref(ref_val) and not resolve_asset(ref_val):
        errors.append(f"{pid}: referenced local design file does not exist: {ref_val}")

# --- 4. Platform coverage (scoped to design_first_platforms in mixed mode) ---
expected_design_platforms = list(ui_ctx.get("design_first_platforms") or [])
if target_platforms:
    declared_ui = [p for p in target_platforms if p in gm.UI_PLATFORMS]
    required_design = expected_design_platforms if ui_ctx.get("declared_platforms") else declared_ui
    present = count_pages_by_platform(page_platforms)
    if require_framework:
        for platform in required_design:
            if present.get(platform, 0) < 1:
                errors.append(
                    f"target platform {platform!r} declared in design/user-stories.md has no PAGE"
                )
    extra = sorted(set(present) - set(declared_ui)) if declared_ui else []
    if extra:
        errors.append(
            "PAGEs use platform(s) not declared in design/user-stories.md: " + ", ".join(extra)
        )

# --- 5. Opt-in figma-layout.csv (advisory sanity check only; never required) ---
layout_pairs = set()
if LAYOUT.is_file() and LAYOUT.stat().st_size:
    layout = load_csv(LAYOUT, LAYOUT_REQUIRED, "figma-layout.csv")
    if layout and "__error__" in layout[0]:
        advisories.append(f"opt-in figma-layout.csv structure issue (Stage 09 advisory check may skip): {layout[0]['__error__']}")
    elif layout:
        for row in layout:
            pid = row.get("page_id", "")
            element_id = row.get("element_id", "")
            if not PAGE_RE.fullmatch(pid):
                advisories.append(f"opt-in figma-layout.csv: invalid page_id {pid!r}")
                continue
            if element_id:
                layout_pairs.add((pid, element_id))
            for field in ("x", "y", "width", "height"):
                if row.get(field, "") and not numeric(row.get(field, "")):
                    advisories.append(f"opt-in figma-layout.csv: {pid}/{element_id} {field} is not numeric")
            tol = row.get("tolerance_px", "")
            if tol and (not numeric(tol) or float(tol) <= 0):
                advisories.append(f"opt-in figma-layout.csv: {pid}/{element_id} tolerance_px must be > 0")

# --- 6. Requirements coverage: completeness + consistency ---
coverage_section = section_any(text, *COVERAGE_SEC)
coverage_header = table_header(coverage_section)
coverage_rows = table_rows(coverage_section, skip_first=("Requirement", "需求", "Requirement ID", "需求 ID"))


def cov_col(*names):
    for name in names:
        idx = header_index(coverage_header, name)
        if idx >= 0:
            return idx
    return -1


if not coverage_section:
    if require_framework:
        errors.append(
            "UI design must include '## Requirements Coverage' / '## 需求覆盖': every AC and US maps to PAGE(s) per declared platform, and every PAGE maps back to at least one requirement."
        )
else:
    req_i = cov_col("Requirement", "需求", "Requirement ID", "需求 ID")
    type_i = cov_col("Type", "类型")
    plat_i = cov_col("Platform", "平台")
    page_i = cov_col("PAGE / Block", "PAGE/Block", "PAGE", "页面/区块")
    cov_i = cov_col("Coverage", "覆盖")
    note_i = cov_col("Evidence / notes", "Evidence/notes", "Notes", "证据/说明", "证据")
    missing_cols = [
        name for name, idx in (
            ("Requirement", req_i), ("Type", type_i), ("Platform", plat_i),
            ("PAGE / Block", page_i), ("Coverage", cov_i), ("Evidence / notes", note_i),
        ) if idx < 0
    ]
    if missing_cols:
        errors.append("Requirements Coverage table is missing columns: " + ", ".join(missing_cols))
    elif not coverage_rows:
        errors.append("Requirements Coverage table must contain at least one row")
    else:
        stories_text = USER_STORIES.read_text(encoding="utf-8") if USER_STORIES.is_file() else ""
        us_ids = set(re.findall(r"US-\d{3}", stories_text))
        ac_ids = set(re.findall(r"AC-\d{3}", stories_text))
        if not us_ids or not ac_ids:
            errors.append("design/user-stories.md must declare US-### and AC-### IDs so coverage can be verified")
        declared = set(target_platforms or [])
        required_cov_platforms = set(expected_design_platforms) if ui_ctx.get("declared_platforms") else {
            p for p in declared if p in gm.UI_PLATFORMS
        }
        page_platform = {pid: (page_platforms[i] if i < len(page_platforms) else "") for i, pid in enumerate(pages)}
        covered_pages = set()
        req_rows = {}
        allowed_types = {"AC", "US", "FLOW", "NODE", "DO", "BR", "ROLE", "CAP", "OTHER"}
        reqs_consolidated = ROOT / "docs/product/requirements.md"
        wf_src = ROOT / "docs/product/workflows.md"
        if not wf_src.is_file() and reqs_consolidated.is_file():
            wf_src = reqs_consolidated
        br_src = ROOT / "docs/product/business-rules.md"
        if not br_src.is_file() and reqs_consolidated.is_file():
            br_src = reqs_consolidated
        do_src = ROOT / "docs/product/domain-model.csv"
        if not do_src.is_file():
            do_src = ROOT / "docs/product/data-objects.csv"
        source_ids = {
            "FLOW": (wf_src, r"FLOW-\d{3}"),
            "NODE": (wf_src, r"NODE-\d{3}-\d+"),
            "DO": (do_src, r"DO-\d{3}"),
            "BR": (br_src, r"BR-\d{3}"),
        }
        for cells in coverage_rows:
            req = cell_at(cells, req_i).strip().strip("`")
            rtype = cell_at(cells, type_i).strip().upper()
            plat_raw = cell_at(cells, plat_i).strip()
            plat = "all" if plat_raw.casefold() in {"all", "全部", "通用"} else normalize_platform(plat_raw)
            page_cell = cell_at(cells, page_i)
            cov = cell_at(cells, cov_i).strip().upper()
            notes = cell_at(cells, note_i).strip()
            if not req:
                errors.append(f"Requirements Coverage row has an empty requirement: {cells}")
                continue
            if rtype not in allowed_types:
                errors.append(f"Requirements Coverage {req}: Type must be one of {sorted(allowed_types)}")
            prefix = req.split("-")[0]
            expected_type = {"AC": "AC", "US": "US", "FLOW": "FLOW", "NODE": "NODE", "DO": "DO", "BR": "BR"}.get(prefix)
            if expected_type and rtype != expected_type:
                errors.append(f"Requirements Coverage {req}: Type {rtype!r} does not match the ID prefix")
            if req.startswith("AC-") and req not in ac_ids:
                errors.append(f"Requirements Coverage: unknown AC {req} (not in design/user-stories.md)")
            elif req.startswith("US-") and req not in us_ids:
                errors.append(f"Requirements Coverage: unknown US {req} (not in design/user-stories.md)")
            elif expected_type in source_ids:
                src, pattern = source_ids[expected_type]
                if src.is_file():
                    known = set(re.findall(pattern, src.read_text(encoding="utf-8", errors="replace")))
                    if known and req not in known:
                        errors.append(f"Requirements Coverage: unknown {expected_type} {req} (not in {src.relative_to(ROOT)})")
            if cov not in {"FULL", "PARTIAL", "N/A"}:
                errors.append(f"Requirements Coverage {req}: Coverage must be FULL/PARTIAL/N/A")
            if cov == "N/A":
                if not notes or notes.casefold() in {"-", "—", "none", "n/a"}:
                    errors.append(f"Requirements Coverage {req}: N/A requires a reason in Evidence / notes")
                if PAGE_RE.search(page_cell):
                    errors.append(f"Requirements Coverage {req}: N/A rows must not reference a PAGE")
            elif not PAGE_RE.search(page_cell):
                errors.append(f"Requirements Coverage {req}: {cov} coverage requires at least one PAGE reference")
            if cov == "PARTIAL" and not re.search(r"approv|审批|批准", notes, re.I):
                errors.append(f"Requirements Coverage {req}: PARTIAL requires an approver note; complete it or mark N/A with a reason")
            if plat not in {"all"} and declared and plat not in declared:
                errors.append(f"Requirements Coverage {req}: platform {plat_raw!r} is not declared in design/user-stories.md")
            refs = PAGE_RE.findall(page_cell)
            for pid in refs:
                if pid not in pages:
                    errors.append(f"Requirements Coverage {req}: PAGE {pid} does not exist in the PAGE list")
                    continue
                covered_pages.add(pid)
                page_plat = page_platform.get(pid, "")
                if plat != "all" and page_plat and plat != page_plat:
                    errors.append(f"Requirements Coverage {req}: platform {plat!r} does not match PAGE {pid} platform {page_plat!r}")
                if layout_pairs:
                    for eid in re.findall(r"PAGE-\d{3}-E\d+", page_cell):
                        if eid.rsplit("-", 1)[0] == pid and (pid, eid) not in layout_pairs:
                            advisories.append(f"Requirements Coverage {req}: block {eid} is not listed in opt-in figma-layout.csv")
            req_rows.setdefault(req, []).append((plat, cov, notes))
        for req in sorted(us_ids | ac_ids):
            rows_for = req_rows.get(req, [])
            if not rows_for:
                errors.append(f"Requirements Coverage: {req} has no coverage row")
                continue
            if required_cov_platforms:
                for platform in sorted(required_cov_platforms):
                    candidates = [r for r in rows_for if r[0] in {platform, "all"}]
                    if not any(r[1] in {"FULL", "N/A"} for r in candidates):
                        errors.append(f"Requirements Coverage: {req} has no FULL or N/A row for platform {platform}")
        for pid in pages:
            if pid not in covered_pages:
                errors.append(f"Requirements Coverage: PAGE {pid} maps back to no requirement")

# --- 7. Mandatory Requirements-UI Consistency Check & User Review Sign-off ---
ui_section = section_any(text, *UI_SEC)
consistency_conclusion = ""
if not re.search(r"^- (?:UI 评审状态|UI review status)[:：]\s*(?:APPROVED|APPROVED_WITH_DIFFS)\s*$", ui_section, re.M):
    errors.append("UI Review must mark '- UI 评审状态：APPROVED' / '- UI review status: APPROVED' (or APPROVED_WITH_DIFFS)")
if not re.search(r"^- (?:评审人|Reviewer)[:：]\s*.+$", ui_section, re.M):
    errors.append("UI Review is missing '- 评审人：' / '- Reviewer: '")

m = re.search(r"^- (?:评审证据|Review evidence)[:：]\s*(.+)$", ui_section, re.M)
has_inline_consistency = bool(section_any(text, *CONSISTENCY_SEC))
default_review = base / "evidence" / "ui-review.md"
require_consistency = bool(require_framework or strict)

if not m:
    if has_inline_consistency:
        consistency_conclusion, rev_errors, rev_advisories = validate_ui_review_consistency(
            AUDIT, require_check=require_consistency
        )
        errors.extend(rev_errors)
        advisories.extend(rev_advisories)
    elif default_review.is_file():
        consistency_conclusion, rev_errors, rev_advisories = validate_ui_review_consistency(
            default_review, require_check=require_consistency
        )
        errors.extend(rev_errors)
        advisories.extend(rev_advisories)
    else:
        errors.append("UI Review is missing '- 评审证据：' / '- Review evidence: ' (or inline ## Requirements-UI Consistency Check)")
else:
    ev = m.group(1).strip()
    ev_clean = ev.split("(", 1)[0].strip().strip("`").strip()
    if ev_clean.lower() in {"inline", "self"} or ev_clean.endswith("figma-audit.md"):
        review_path = AUDIT
    else:
        review_path = resolve_asset(ev) or (
            (base / ev_clean) if (base / ev_clean).is_file() else (
                (ROOT / ev_clean) if (ROOT / ev_clean).is_file() else None
            )
        )
        if not review_path and has_inline_consistency:
            review_path = AUDIT
    if not review_path:
        errors.append(f"UI review evidence file does not exist: {ev}")
    else:
        consistency_conclusion, rev_errors, rev_advisories = validate_ui_review_consistency(
            review_path, require_check=require_consistency
        )
        errors.extend(rev_errors)
        advisories.extend(rev_advisories)

if coverage_section and not re.search(r"^- (?:覆盖评审状态|Coverage review status)[:：]\s*(?:APPROVED|APPROVED_WITH_DIFFS)\s*$", ui_section, re.M):
    errors.append("UI Review must mark '- 覆盖评审状态：APPROVED' / '- Coverage review status: APPROVED' after the owner confirms requirement coverage")
if coverage_section and not re.search(r"^- (?:覆盖评审人|Coverage reviewed by)[:：]\s*.+$", ui_section, re.M):
    errors.append("UI Review is missing '- 覆盖评审人：' / '- Coverage reviewed by: '")

for line_no, line in enumerate(text.splitlines(), 1):
    if line.lstrip().startswith("#"):
        continue
    if re.search(r"PENDING|TODO|TBD|\[填充\]|<实际值>|<\.\.\.>", line, re.I):
        warnings.append(f"{AUDIT.relative_to(ROOT)}:{line_no}: unresolved placeholder remains")

if errors:
    for e in errors:
        print("ERROR:", e)
for w in warnings:
    print("WARN:", w)
for a in advisories:
    print("WARN (advisory):", a)
if errors or (strict and warnings):
    print(f"UI design contract check failed: {len(errors)} error(s), {len(warnings)} warning(s).")
    sys.exit(1)

consistency_suffix = f", consistency={consistency_conclusion}" if consistency_conclusion else ""
layout_suffix = f", opt-in layout_rows={len(layout_pairs)}" if layout_pairs else ""
print(
    f"UI design contract passed ({source_value}): {len(pages)} PAGE(s), "
    f"{len(set(p for p in page_platforms if p))} platform(s){layout_suffix}{consistency_suffix}."
)
