#!/usr/bin/env python3
"""Fail-closed structural check for human acceptance evidence.

Human UI acceptance compares the running system directly with the UI design source (the HTML review entry by default, or the optional Figma file).
No screenshots are required or accepted as the primary evidence. The machine
geometry evidence (`figma-layout-check.json`) is still required from stage 08.
"""
from pathlib import Path
import argparse, json, re, sys

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("change_id", help="OpenSpec change-id")
parser.add_argument("--root", default=None, help="Project root (defaults to repository root)")
cli_args = parser.parse_args()
if cli_args.root:
    ROOT = Path(cli_args.root).resolve()
change_id = cli_args.change_id
profile = gm.get_governance_profile(ROOT)
if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", change_id):
    print("Invalid change-id; use lowercase kebab-case.", file=sys.stderr)
    sys.exit(2)
path = ROOT / "openspec/changes" / change_id / "design/evidence/acceptance.md"
if not path.is_file():
    print(f"MISSING: {path.relative_to(ROOT)}", file=sys.stderr)
    sys.exit(1)
text = path.read_text(encoding="utf-8")
errors = []
match = re.search(r"(?im)^-\s*Overall result:\s*(.+?)\s*$", text)
accepted = {"accepted", "accepted with approved deviations"}
if not match or match.group(1).strip().lower() not in accepted:
    errors.append("Overall result must be ACCEPTED or ACCEPTED WITH APPROVED DEVIATIONS.")
for marker in ("TODO", "TBD", "待确认", "Pending", "pending", "NOT ACCEPTED"):
    if marker in text:
        errors.append(f"Unresolved marker remains in acceptance evidence: {marker}")
rows = []
for line_no, line in enumerate(text.splitlines(), 1):
    s = line.strip()
    if not s.startswith("|") or "---" in s:
        continue
    cells = [x.strip() for x in s.strip("|").split("|")]
    if cells and cells[0].lower() == "ac id":
        continue
    if cells and re.fullmatch(r"AC-\d+", cells[0]):
        rows.append((line_no, cells))
if not rows:
    errors.append("At least one AC-### result row is required.")
allowed = {"pass", "passed", "accepted", "n/a", "approved deviation"}
for line_no, cells in rows:
    while len(cells) < 5:
        cells.append("")
    result = cells[1].lower()
    evidence = cells[2]
    reviewer = cells[4]
    if result not in allowed:
        errors.append(f"Line {line_no}: AC result {cells[1]!r} is not an accepted status.")
    if not evidence or evidence.lower() in {"todo", "tbd", "pending", "n/a"}:
        errors.append(f"Line {line_no}: AC evidence must identify an actual test/report/manual evidence.")
    if not reviewer or reviewer.lower() in {"todo", "tbd", "pending"}:
        errors.append(f"Line {line_no}: reviewer is required.")

# UI-bearing Changes require a signed per-PAGE live acceptance table across ALL
# frontend UI modes (design-first, requirements-direct, mixed).
base = ROOT / "openspec/changes" / change_id / "design"
ui_ctx = gm.resolve_ui_context(ROOT, change_id)
has_frontend_ui = bool(ui_ctx.get("has_frontend_ui"))
has_visual_fidelity_checks = bool(ui_ctx.get("has_visual_fidelity_checks", ui_ctx.get("has_visual_design")))
design_first_pages = set(ui_ctx.get("design_first_pages") or [])
direct_pages = set(ui_ctx.get("direct_pages") or [])
expected_all_pages = list(ui_ctx.get("all_pages") or [])

if has_frontend_ui:
    if "## UI acceptance" not in text:
        errors.append("UI Change acceptance evidence missing section: ## UI acceptance")
    else:
        start = text.find("## UI acceptance")
        endsec = text.find("\n## ", start + len("## UI acceptance"))
        ui_section = text[start:endsec if endsec >= 0 else len(text)]
        ui_rows = []
        for line in ui_section.splitlines():
            s = line.strip()
            if not s.startswith("|") or "---" in s:
                continue
            cells = [x.strip() for x in s.strip("|").split("|")]
            if cells and cells[0].lower() == "page":
                continue
            if cells and re.fullmatch(r"PAGE-\d{3}", cells[0]):
                ui_rows.append(cells)
        if not ui_rows:
            errors.append("## UI acceptance must contain per-PAGE rows")
        allowed_ui = {"accepted", "approved", "pass", "passed", "approved deviation", "deviation approved", "deviation_approved"}
        allowed_methods = {
            "机器证据签收", "并排核对", "功能验收", "原型核对",
            "machine evidence sign-off", "side-by-side verification",
            "functional verification", "prototype review",
        }
        covered = set()
        for cells in ui_rows:
            while len(cells) < 7:
                cells.append("")
            pid = cells[0]
            covered.add(pid)
            if cells[1].lower() not in allowed_ui:
                errors.append(f"UI acceptance {pid}: result must be ACCEPTED/DEVIATION_APPROVED")
            if not cells[2] or cells[2].lower() in {"todo", "tbd", "pending"}:
                errors.append(f"UI acceptance {pid}: design/source reference (e.g. prototype ref, node ID, or requirements-direct) is required")
            if not cells[3] or cells[3].lower() in {"todo", "tbd", "pending"}:
                errors.append(f"UI acceptance {pid}: a live system entry (URL or route) is required")
            method = cells[5].strip()
            if method.lower() not in allowed_methods and method not in allowed_methods:
                errors.append(
                    f"UI acceptance {pid}: acceptance method must be one of "
                    "功能验收/并排核对/原型核对/机器证据签收 (functional verification / side-by-side verification / prototype review / machine evidence sign-off)"
                )
            deviation = cells[4].strip()
            if deviation and deviation.lower() not in {"-", "—", "无", "n/a", "none"}:
                if (
                    "审批" not in deviation
                    and "approver" not in deviation.lower()
                    and "approved by" not in deviation.lower()
                    and cells[1].lower() not in {"approved deviation", "deviation approved", "deviation_approved"}
                ):
                    errors.append(f"UI acceptance {pid}: recorded deviation must name the approver")
            if not cells[6] or cells[6].lower() in {"todo", "tbd", "pending"}:
                errors.append(f"UI acceptance {pid}: reviewer is required")
        for pid in expected_all_pages:
            if pid not in covered:
                errors.append(f"UI acceptance missing PAGE: {pid}")

    # Advisory visual geometry evidence from Stage 09 (non-blocking reference for human acceptance).
    advisories = []
    if has_visual_fidelity_checks:
        indep_layout = base / "evidence/independent-figma-layout-check.json"
        layout_check = indep_layout if indep_layout.is_file() else (base / "evidence/figma-layout-check.json")
        if layout_check.is_file():
            try:
                evidence = json.loads(layout_check.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                advisories.append(f"advisory {layout_check.name} is invalid JSON: {exc}")
                evidence = {}
            if evidence and evidence.get("result") != "PASS":
                advisories.append(
                    f"advisory {layout_check.name} reported result={evidence.get('result')!r} "
                    "(non-blocking; final sign-off belongs to human acceptance)"
                )

    # Behavioral UI wiring evidence MUST exist and PASS for ALL frontend UI Changes
    # (design-first, requirements-direct, and mixed).
    indep_wiring = base / "evidence/independent-ui-wiring-check.json"
    wiring_check = indep_wiring if indep_wiring.is_file() else (base / "evidence/ui-wiring-check.json")
    if not wiring_check.is_file():
        errors.append(
            "UI acceptance requires evidence/independent-ui-wiring-check.json "
            "(or evidence/ui-wiring-check.json) with verdict PASS for frontend UI pages"
        )
    else:
        try:
            wdoc = json.loads(wiring_check.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{wiring_check.name} is invalid JSON: {exc}")
            wdoc = {}
        if wdoc and wdoc.get("verdict") != "PASS":
            errors.append(f"{wiring_check.name} verdict is not PASS: {wdoc.get('verdict')!r}")

    for a in advisories:
        print("WARN (advisory):", a)

if errors:
    for e in errors:
        print("ERROR:", e)
    print(f"Acceptance check failed: {len(errors)} issue(s).")
    sys.exit(1)
print(f"Acceptance evidence structurally passed: {len(rows)} AC row(s). Human judgment is still required.")
