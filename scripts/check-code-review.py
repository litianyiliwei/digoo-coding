#!/usr/bin/env python3
"""Validate code-review evidence content for stage 08.

UI Changes are gated by machine-readable runtime geometry evidence
(`design/evidence/figma-layout-check.json`), not by screenshots. The
`## UI fidelity` table is the human summary of that evidence.
"""
from pathlib import Path
import csv, json, re, sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_common

ROOT = Path(__file__).resolve().parents[1]
GATES_REL = "docs/architecture/quality-gates.json"
USAGE = "Usage: check-code-review.py --change <change-id> [--root <project-root>] [--strict]"
args = sys.argv[1:]
strict = "--strict" in args
change = None
root_arg = None
if "--change" in args:
    idx = args.index("--change")
    if idx + 1 >= len(args):
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    change = args[idx + 1]
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", change):
        print("Invalid change-id", file=sys.stderr)
        sys.exit(2)
    args = args[:idx] + args[idx + 2:]
if "--root" in args:
    idx = args.index("--root")
    if idx + 1 >= len(args):
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    root_arg = args[idx + 1]
    args = args[:idx] + args[idx + 2:]
args = [a for a in args if a != "--strict"]
if args or not change:
    print(USAGE, file=sys.stderr)
    sys.exit(2)

root = Path(root_arg).resolve() if root_arg else ROOT
profile = gate_common.get_governance_profile(root)

path = root / "openspec/changes" / change / "design/evidence/code-review.md"
if not path.is_file() or not path.stat().st_size:
    print(f"ERROR: missing code-review evidence: openspec/changes/{change}/design/evidence/code-review.md")
    print("Stage 09 (Independent Review & Verification) must record the independent code review in design/evidence/code-review.md.")
    sys.exit(1)

base = root / "openspec/changes" / change / "design"
indep_layout_check_path = base / "evidence/independent-figma-layout-check.json"
layout_check_path = indep_layout_check_path if indep_layout_check_path.is_file() else (base / "evidence/figma-layout-check.json")


def resolve_artifact(raw):
    value = raw.strip().strip("`").strip().split("#", 1)[0]
    candidates = [base / value, root / value]
    if value.startswith("design/"):
        candidates.append(base / value[len("design/"):])
    return next((p for p in candidates if p.is_file()), None)


def ui_change():
    audit = base / "figma-audit.md"
    if not audit.is_file():
        return False
    text = audit.read_text(encoding="utf-8")
    return not re.search(r"^- (?:设计来源状态|Design source status)[:：]\s*N/A\s*$", text, re.M)


STATIC_EXIT_RE = re.compile(r"exit\s+0(?![0-9])", re.I)


def static_table_cells(line):
    """Return the trimmed cells of a Markdown table row, else an empty list."""
    stripped = line.strip()
    if not stripped.startswith("|"):
        return []
    return [cell.strip().strip("`").strip() for cell in stripped.strip("|").split("|")]


def identifier_in_line(line, identifier):
    """Match a stack/tool id as a whole table cell or on a word boundary.

    Substring matching would let ``app-web`` satisfy the ``app`` gate and
    ``lint-strict`` satisfy ``lint``; nested ids must never cross-satisfy.
    """
    cells = static_table_cells(line)
    if cells:
        return any(cell == identifier for cell in cells)
    pattern = r"(?<![A-Za-z0-9_-])" + re.escape(identifier) + r"(?![A-Za-z0-9_-])"
    return re.search(pattern, line) is not None


def static_line_reports(line, stack_id, tool_id):
    """True when one line reports the stack/tool gate with a literal ``exit 0``."""
    return (STATIC_EXIT_RE.search(line) is not None
            and identifier_in_line(line, stack_id)
            and identifier_in_line(line, tool_id))


def page_ids():
    audit = base / "figma-audit.md"
    if not audit.is_file():
        return []
    text = audit.read_text(encoding="utf-8")
    start = text.find("## PAGE 与节点")
    if start < 0:
        start = text.find("## PAGEs and Nodes")
    if start < 0:
        start = text.find("## 页面覆盖")
    end = text.find("\n## ", start + 1) if start >= 0 else -1
    scope = text[start:end if end >= 0 else len(text)] if start >= 0 else text
    return sorted(set(re.findall(r"PAGE-\d{3}", scope)))


def requires_session_lifecycle_review():
    """Return True when the Change touches protected/auth APIs or session/journey tests."""
    openapi_path = root / "openspec/changes" / change / "api/openapi.yaml"
    if openapi_path.is_file():
        try:
            openapi_text = openapi_path.read_text(encoding="utf-8")
        except OSError:
            openapi_text = ""
        if re.search(r"(?m)^\s*x-(?:permission|auth-state|transitions-to)\s*:", openapi_text):
            return True
    test_cases_path = base / "test-cases.csv"
    if test_cases_path.is_file():
        try:
            with test_cases_path.open(newline="", encoding="utf-8-sig") as handle:
                for row in csv.DictReader(handle):
                    status = (row.get("status") or "").strip().lower()
                    if status == "n/a":
                        continue
                    level = (row.get("level") or "").strip().lower()
                    if re.search(r"(?:^|[-_\s/])(?:journey|session)(?:$|[-_\s/])", level):
                        return True
        except OSError:
            pass
    return False


SESSION_REVIEW_EVIDENCE_RE = re.compile(
    r"token|令牌|session|会话|identity|身份|activate|激活|auth|鉴权|登录",
    re.IGNORECASE,
)


HEADER_PLACEHOLDERS = {"TODO", "TBD", "PENDING", "N/A", "待确认", "待补充"}
SPEC_PLACEHOLDERS = {"todo", "tbd", "pending", "n/a", "无", "-"}


def validate_machine_evidence(evidence_path, filename, change_id, review_text, errors):
    if not evidence_path.is_file() or not evidence_path.stat().st_size:
        errors.append(
            f"missing or empty {filename}: "
            f"openspec/changes/{change_id}/design/evidence/{filename}"
        )
    else:
        try:
            doc = json.loads(evidence_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append(f"{filename} is invalid JSON: {exc}")
            doc = None
        if doc is not None:
            if not isinstance(doc, dict):
                errors.append(f"{filename} must be a JSON object")
            else:
                if doc.get("change_id") != change_id:
                    errors.append(
                        f"{filename} change_id {doc.get('change_id')!r} != {change_id!r}"
                    )
                if doc.get("verdict") != "PASS":
                    errors.append(
                        f"{filename} verdict is not PASS: {doc.get('verdict')!r}"
                    )
    non_quote_text = "\n".join(
        line for line in review_text.splitlines() if not line.lstrip().startswith(">")
    )
    if filename not in non_quote_text:
        errors.append(f"code-review.md must reference {filename}")


def _stack_has_test_report(stack):
    test_cfg = stack.get("test") if isinstance(stack, dict) else None
    return isinstance(test_cfg, dict) and bool(str(test_cfg.get("report_format") or "").strip())


def _stack_has_smoke(stack):
    smoke_cfg = stack.get("smoke") if isinstance(stack, dict) else None
    return isinstance(smoke_cfg, dict) and bool(str(smoke_cfg.get("command") or "").strip())


text = path.read_text(encoding="utf-8")
errors = []
ascii_markers = ("TODO", "TBD", "PENDING")
for marker in ascii_markers:
    # Match standalone placeholder tokens so camelCase identifiers (e.g.
    # findPendingInvitations) do not trigger false positives.
    if re.search(rf"(?<![A-Za-z0-9_]){re.escape(marker)}(?![A-Za-z0-9_])", text, re.I):
        errors.append(f"unresolved marker remains: {marker}")
for marker in ("待确认", "待补充"):
    if marker in text:
        errors.append(f"unresolved marker remains: {marker}")

header_values = {}
for field in ("Change ID", "Reviewer/tool", "Review date/commit"):
    m = re.search(rf"^-\s*{re.escape(field)}\s*[:：]\s*(.+?)\s*$", text, re.M)
    val = m.group(1).strip() if m else ""
    if not val or val.upper() in HEADER_PLACEHOLDERS:
        errors.append(f"{field} must be filled with a real value")
    else:
        header_values[field] = val
reviewer_identity = header_values.get("Reviewer/tool", "")

static_evidence_path = base / "evidence/static-analysis.json"
static_evidence_exists = static_evidence_path.is_file()
static_evidence_preloaded = None
if static_evidence_exists and static_evidence_path.stat().st_size:
    try:
        parsed_static = json.loads(static_evidence_path.read_text(encoding="utf-8"))
        if isinstance(parsed_static, dict):
            static_evidence_preloaded = parsed_static
    except (OSError, ValueError):
        static_evidence_preloaded = None

builder_match = re.search(r"^-\s*Builder identity\s*[:：]\s*(.+?)\s*$", text, re.M | re.I)
builder_raw = builder_match.group(1).strip() if builder_match else ""
builder_is_real = bool(builder_raw) and builder_raw.upper() not in HEADER_PLACEHOLDERS
builder_required = strict or static_evidence_exists
if builder_required and not builder_is_real:
    errors.append("Builder identity must be filled with a real value")
elif not builder_required and not builder_match:
    print(
        "WARN: Builder identity is omitted; add '- Builder identity: <id>' "
        "to prove independent review"
    )
if builder_is_real and reviewer_identity and reviewer_identity.casefold() == builder_raw.casefold():
    errors.append(
        f"Reviewer/tool ({reviewer_identity!r}) must not match Builder identity "
        f"({builder_raw!r}): builder self-review is forbidden"
    )
if static_evidence_preloaded is not None:
    raw_static_builder = static_evidence_preloaded.get("builder_identity")
    static_builder = raw_static_builder.strip() if isinstance(raw_static_builder, str) else ""
    if static_builder and reviewer_identity and reviewer_identity.casefold() == static_builder.casefold():
        errors.append(
            f"Reviewer/tool ({reviewer_identity!r}) matches static-analysis.json "
            f"builder_identity ({static_builder!r}): builder self-review is forbidden"
        )

conclusion = re.search(r"^-\s*Review conclusion\s*[:：]\s*(.+?)\s*$", text, re.M)
allowed_conclusions = {"pass", "passed", "approved", "no blocking findings", "no-blocking-findings", "no_blocking_findings"}
if not conclusion or conclusion.group(1).strip().lower() not in allowed_conclusions:
    errors.append("Review conclusion must be PASS/APPROVED/NO_BLOCKING_FINDINGS; unresolved findings block stage 08")

required_sections = ["## Findings by severity", "## Spec compliance, security, data consistency, failure paths"]
for section in required_sections:
    if section not in text:
        errors.append(f"missing section: {section}")

spec_heading_match = re.search(
    r"(?m)^##\s+Spec compliance, security, data consistency, failure paths\s*$",
    text,
)
if spec_heading_match:
    spec_start = spec_heading_match.end()
    next_h2 = re.search(r"(?m)^##\s+", text[spec_start:])
    spec_raw = text[spec_start:spec_start + next_h2.start()] if next_h2 else text[spec_start:]
    spec_lines = [
        line.strip()
        for line in spec_raw.splitlines()
        if line.strip() and not line.lstrip().startswith(">")
    ]
    if not spec_lines or all(line.casefold() in SPEC_PLACEHOLDERS for line in spec_lines):
        errors.append(
            "## Spec compliance, security, data consistency, failure paths "
            "must contain substantive review content (not empty or placeholder)"
        )
    elif requires_session_lifecycle_review():
        spec_body = "\n".join(spec_lines)
        if not SESSION_REVIEW_EVIDENCE_RE.search(spec_body):
            errors.append(
                "Change involves protected/auth APIs or session/journey tests; "
                "'## Spec compliance, security, data consistency, failure paths' "
                "must include a substantive Session State & Token Lifecycle walkthrough"
            )

findings_section = ""
start = text.find("## Findings by severity")
if start >= 0:
    end = text.find("\n## ", start + len("## Findings by severity"))
    findings_section = text[start:end if end >= 0 else len(text)]
rows = [line.strip() for line in findings_section.splitlines()
        if line.strip().startswith("|")
        and "Severity" not in line
        and not re.match(r"^\|[\s:|-]+\|$", line.strip())]
no_findings = re.search(r"^-\s*Findings\s*[:：]\s*(none|no findings|无)\s*$", text, re.M | re.I)
if not rows and not no_findings:
    errors.append('Findings must list at least one row, or declare "- Findings: none"')

allowed_status = {"fixed", "resolved", "closed", "accepted", "risk-accepted", "n/a", "none"}
for row in rows:
    cells = [c.strip() for c in row.strip("|").split("|")]
    if len(cells) < 5 or any(not c for c in cells[:5]):
        errors.append(f"finding row is incomplete: {row}")
        continue
    status = cells[4].lower()
    if status not in allowed_status:
        errors.append(f"finding status must be one of {sorted(allowed_status)}; got {cells[4]!r}")
    if any(c.lower() in {"todo", "tbd", "pending", "open"} for c in cells):
        errors.append(f"finding row contains unresolved placeholder: {row}")

# UI Changes must carry machine-readable runtime geometry evidence and a human summary.
if ui_change():
    expected_pages = page_ids()
    # Machine UI geometry fidelity (figma-layout-check.json) is ALWAYS HARD for UI Changes
    # (both lite and standard). Only the hand-copied Markdown ## UI fidelity table is optional
    # in lite (validated if written).
    require_ui_table = (profile != "lite") or ("## UI fidelity" in text)
    if require_ui_table and "## UI fidelity" not in text:
        errors.append("UI Change must include a ## UI fidelity section in code-review.md")
    elif require_ui_table:
        start_ui = text.find("## UI fidelity")
        end_ui = text.find("\n## ", start_ui + len("## UI fidelity"))
        ui_section = text[start_ui:end_ui if end_ui >= 0 else len(text)]
        ui_rows = []
        for line in ui_section.splitlines():
            stripped = line.strip()
            if not stripped.startswith("|"):
                continue
            if re.match(r"^\|[\s:|-]+\|$", stripped):
                continue
            head = [c.strip() for c in stripped.strip("|").split("|")]
            if head and head[0] == "PAGE":
                continue
            ui_rows.append(stripped)
        allowed_ui_status = {"pass", "fixed", "approved", "deviation_approved", "accepted"}
        covered = set()
        for row in ui_rows:
            cells = [c.strip() for c in row.strip("|").split("|")]
            if len(cells) < 6 or any(not c for c in cells[:6]):
                errors.append(f"UI fidelity row is incomplete: {row}")
                continue
            page = re.search(r"PAGE-\d{3}", cells[0])
            if not page:
                errors.append(f"UI fidelity row missing PAGE id: {row}")
                continue
            pid = page.group(0)
            if expected_pages and pid not in expected_pages:
                errors.append(f"UI fidelity row references unknown PAGE: {pid}")
            covered.add(pid)
            if not re.search(r"\d+\s*:\s*\d+|[A-Za-z_][A-Za-z0-9_.:-]+", cells[1]):
                errors.append(f"UI fidelity row missing design source reference (HTML data-node-id or Figma node): {row}")
            if "figma-layout-check.json" not in cells[3] or not resolve_artifact(
                    (re.findall(r"`([^`]+)`", cells[3]) or [cells[3]])[0]):
                errors.append(f"UI fidelity row missing existing figma-layout-check.json evidence: {row}")
            status = cells[5].lower()
            if status not in allowed_ui_status:
                errors.append(f"UI fidelity conclusion must be PASS/FIXED/APPROVED/DEVIATION_APPROVED; got {cells[5]!r}")
            differences = cells[4].strip()
            benign = {"", "-", "—", "无", "n/a", "none"}
            if differences.lower() not in benign and status != "deviation_approved":
                errors.append(f"UI fidelity row records a difference but is not DEVIATION_APPROVED: {row}")
            if status == "deviation_approved":
                approver = cells[6] if len(cells) > 6 else ""
                if not approver and "审批人" not in cells[4] and "approver" not in cells[4].lower():
                    errors.append(f"DEVIATION_APPROVED row must name the approver: {row}")
            if any(c.lower() in {"todo", "tbd", "pending", "open"} for c in cells):
                errors.append(f"UI fidelity row contains unresolved placeholder: {row}")
        if expected_pages:
            for pid in expected_pages:
                if pid not in covered:
                    errors.append(f"UI fidelity missing PAGE row: {pid}")

    # Primary machine gate: runtime geometry evidence MUST exist and PASS for every UI Change.
    if not layout_check_path.is_file():
        errors.append("UI Change requires design/evidence/figma-layout-check.json "
                      "(run scripts/check-figma-layout.py; mandatory in both lite and standard)")
    else:
        try:
            evidence = json.loads(layout_check_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"figma-layout-check.json is invalid JSON: {exc}")
            evidence = {}
        if evidence:
            if evidence.get("change_id") != change:
                errors.append(f"figma-layout-check.json change_id {evidence.get('change_id')!r} != {change!r}")
            if evidence.get("result") != "PASS":
                errors.append("figma-layout-check.json result is not PASS")
            evidence_pages = {p.get("page_id"): p for p in evidence.get("pages", [])}
            for pid in expected_pages:
                page = evidence_pages.get(pid)
                if not page:
                    errors.append(f"figma-layout-check.json covers no PAGE {pid}")
                    continue
                if page.get("result") != "PASS":
                    errors.append(f"{pid}: figma-layout-check.json result is not PASS")
                if page.get("missing_elements"):
                    errors.append(f"{pid}: missing asserted elements: {page['missing_elements']}")
                max_delta = page.get("max_delta_px")
                tolerance = page.get("tolerance_px")
                if not isinstance(max_delta, (int, float)) or not isinstance(tolerance, (int, float)):
                    errors.append(f"{pid}: figma-layout-check.json needs numeric max_delta_px/tolerance_px")
                elif max_delta > tolerance:
                    errors.append(f"{pid}: max geometry delta {max_delta}px exceeds tolerance {tolerance}px")
                if not page.get("element_count"):
                    errors.append(f"{pid}: figma-layout-check.json asserted zero elements")

    if not (base / "ui-actions.csv").is_file():
        errors.append(
            f"UI Change requires design/ui-actions.csv: openspec/changes/{change}/design/ui-actions.csv"
        )
    validate_machine_evidence(
        base / "evidence/ui-wiring-check.json",
        "ui-wiring-check.json",
        change,
        text,
        errors,
    )

# Cross-layer field consistency evidence (DB <-> Backend <-> OpenAPI <-> Frontend):
# when generated by verify-before-completion.py, a FAIL verdict must block code review.
fc_path = base / "evidence/field-consistency-check.json"
if fc_path.is_file():
    try:
        fc_doc = json.loads(fc_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"field-consistency-check.json is invalid JSON: {exc}")
    else:
        if fc_doc.get("change_id") != change:
            errors.append(f"field-consistency-check.json change_id {fc_doc.get('change_id')!r} != {change!r}")
        if fc_doc.get("verdict") not in {"PASS", "N/A"}:
            errors.append(
                f"field-consistency-check.json verdict must be PASS or N/A (got {fc_doc.get('verdict')!r}); "
                "re-run scripts/check-field-consistency.py and fix DB/Backend/Frontend field mismatches"
            )

# Static-analysis evidence is mandatory once the project adopts quality gates.
gates_path = root / GATES_REL
gates_doc = None
if gates_path.is_file():
    evidence_path = base / "evidence/static-analysis.json"
    blocking = None
    try:
        gates_doc = json.loads(gates_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        errors.append(f"{GATES_REL} is unreadable: {exc}")
    else:
        stacks = gates_doc.get("stacks") if isinstance(gates_doc, dict) else None
        if not isinstance(stacks, list):
            errors.append(f"{GATES_REL} must contain a stacks list")
        else:
            blocking = set()
            for stack in stacks:
                if not isinstance(stack, dict) or not isinstance(stack.get("id"), str):
                    continue
                tools = stack.get("tools")
                for tool in tools if isinstance(tools, list) else []:
                    if (isinstance(tool, dict)
                            and isinstance(tool.get("id"), str)
                            and tool.get("mode") == "blocking"):
                        blocking.add((stack["id"], tool["id"]))

    if profile != "lite" and "## Static analysis" not in text:
        errors.append(f"{GATES_REL} exists but code-review.md is missing the ## Static analysis section")
        section = ""
    elif "## Static analysis" in text:
        start_static = text.find("## Static analysis")
        end_static = text.find("\n## ", start_static + len("## Static analysis"))
        section = text[start_static:end_static if end_static >= 0 else len(text)]
    else:
        section = ""

    if not evidence_path.is_file() or not evidence_path.stat().st_size:
        errors.append("docs/architecture/quality-gates.json exists but "
                      "design/evidence/static-analysis.json is missing or empty")
    else:
        try:
            static_evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append(f"static-analysis.json is invalid JSON: {exc}")
            static_evidence = None
        if static_evidence is not None:
            if static_evidence.get("verdict") != "PASS":
                errors.append(
                    f"static-analysis.json verdict is not PASS: "
                    f"{static_evidence.get('verdict')!r}"
                )
            results = static_evidence.get("results")
            if not isinstance(results, list) or not results:
                errors.append("static-analysis.json results must be a non-empty list")
                results = []
            if blocking is not None:
                section_lines = section.splitlines()
                for stack_id, tool_id in sorted(blocking):
                    matching = [
                        result for result in results
                        if isinstance(result, dict)
                        and result.get("stack_id") == stack_id
                        and result.get("tool") == tool_id
                    ]
                    if not matching:
                        errors.append(
                            f"static-analysis.json has no result for blocking gate "
                            f"{stack_id}/{tool_id}"
                        )
                        continue
                    for result in matching:
                        if result.get("exit_code") != 0:
                            errors.append(
                                f"blocking gate {stack_id}/{tool_id}: evidence exit_code is "
                                f"{result.get('exit_code')!r}, expected 0"
                            )
                    if profile != "lite" and not any(
                        static_line_reports(line, stack_id, tool_id)
                        for line in section_lines
                    ):
                        errors.append(
                            f"## Static analysis must list a line with stack {stack_id!r}, "
                            f"tool {tool_id!r}, and exit 0"
                        )

affected_stacks = []
if isinstance(gates_doc, dict):
    affected_stacks, _, _ = gate_common.resolve_affected_stacks(root, change, gates_doc)

test_exec_path = base / "evidence/test-execution-check.json"
if test_exec_path.is_file() or any(_stack_has_test_report(s) for s in affected_stacks):
    validate_machine_evidence(
        test_exec_path,
        "test-execution-check.json",
        change,
        text,
        errors,
    )

smoke_path = base / "evidence/smoke-check.json"
if any(_stack_has_smoke(s) for s in affected_stacks):
    validate_machine_evidence(
        smoke_path,
        "smoke-check.json",
        change,
        text,
        errors,
    )

OSS_HEADING_RE = re.compile(
    r"(?m)^##\s+(?:开源实现参考|开源参考项目|Open-Source Implementation References|Open-Source Reference Projects)\s*$",
    re.I,
)
OSS_NONE_RE = re.compile(r"^(?:-\s*)?(?:N/A|NONE|无|不适用)\b", re.I)
OSS_URL_RE = re.compile(r"https?://[^\s|\])>]+")

oss_match = OSS_HEADING_RE.search(text)
if profile != "lite":
    if not oss_match:
        errors.append("missing section: ## Open-Source Implementation References / ## 开源实现参考")
    else:
        oss_start = oss_match.end()
        next_h2 = re.search(r"(?m)^##\s+", text[oss_start:])
        oss_raw = text[oss_start:oss_start + next_h2.start()] if next_h2 else text[oss_start:]
        oss_body = "\n".join(line for line in oss_raw.splitlines() if not line.lstrip().startswith(">")).strip()
        if not oss_body:
            errors.append("## Open-Source Implementation References is empty; record real https?:// repository URLs or NONE + reason")
        elif OSS_NONE_RE.match(oss_body):
            reason_tail = OSS_NONE_RE.sub("", oss_body, count=1).strip(" :：-—+＋()（）\n\t")
            if not reason_tail:
                errors.append("## Open-Source Implementation References uses NONE/N/A without a reason")
        elif not OSS_URL_RE.search(oss_body):
            errors.append("## Open-Source Implementation References must include at least one real https?:// repository URL or write NONE + reason")

if errors:
    for e in errors:
        print("ERROR:", e)
    print(f"Code review check failed: {len(errors)} issue(s).")
    sys.exit(1)
print(f"Code review check passed: {len(rows)} finding row(s), conclusion approved.")
