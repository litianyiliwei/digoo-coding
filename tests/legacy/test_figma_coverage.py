#!/usr/bin/env python3
"""Regression tests for the stage 06 requirements-coverage gate."""
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import digoo_workflow

SCRIPTS_DIR = Path(digoo_workflow.__file__).resolve().parent / "scripts"

USER_STORIES = """# User Stories

- Target platforms: web

| US ID | User role | Story/value | Related FLOW/NODE/BR | AC IDs | Status | Source/approval |
|---|---|---|---|---|---|---|
| US-001 | operator | Sign in | FLOW-001 | AC-001 | APPROVED | product owner |

## Acceptance Criteria

### AC-001

- Given: a registered operator
- When: they sign in
- Then: the workspace opens
"""

AUDIT = """# UI Design Contract

## Design Source and Selection

- Design source status: APPROVED
- Design source: Design-to-HTML
- HTML provenance: AI-authored from requirements
- Target platforms: web
- PAGE list: PAGE-001
- Platform coverage: web: PAGE-001

## Design Inputs and Style References

| Item | Reference | Status |
|---|---|---|
| requirements and AC | design/user-stories.md | READ |
| design conventions | docs/architecture/frontend-conventions.md | READ |
| HTML design | design/ui-html/index.html | READ |

## Design Tokens (Actual Values)

| Variable | Type | Actual value | CSS mapping |
|---|---|---|---|
| --brand | COLOR | #0B5FFF | var(--brand) |
| --bg | COLOR | #FFFFFF | var(--bg) |
| --space | SPACING | 16px | var(--space) |

## Text Styles (Actual Values)

| Style | Font | Weight | Size | Line height | Letter spacing |
|---|---|---|---|---|---|
| Body | Noto Sans SC | 400 | 14px | 22px | 0 |
| Title | Noto Sans SC | 700 | 24px | 32px | 0 |
| Caption | Noto Sans SC | 400 | 12px | 18px | 0 |

## PAGEs and Nodes

| PAGE ID | Platform | Design source ref | Viewport/frame size | State |
|---|---|---|---|---|
| PAGE-001 Login (web) | web | `ui-html/web/PAGE-001.html` | 1440×900 | default |

## PAGE Key Specifications

### PAGE-001

- Frame: 1440×900

| Block | Element | X | Y | Width | Height |
|---|---|---|---|---|---|
| brand | PAGE-001-E01 | 0 | 0 | 600 | 900 |
| title | PAGE-001-E02 | 22 | 382 | 176 | 53 |
| form | PAGE-001-E03 | 22 | 460 | 320 | 200 |

## HTML Design Docs

- `design/ui-html/index.html`, `design/ui-html/web/PAGE-001.html`

## HTML Read Records

| Step/command | Target | Actual result | Time | Status |
|---|---|---|---|---|
| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-11-25 | Success |

## Design Code

- Target framework: Vue 3 + TypeScript + Element Plus
- Design code extension: .vue
- Source: `figma-code/README.md`; transcribed from `ui-html/`.

## Assertion Scope

- `figma-layout.csv`; `check-figma-layout.py`

## State Coverage

| PAGE ID | State | Design has frame | Notes/decision |
|---|---|---|---|
| PAGE-001 | default | Yes | — |

## Requirements Coverage

| Requirement | Type | Platform | PAGE / Block | States | Coverage | Evidence / notes |
|---|---|---|---|---|---|---|
| AC-001 | AC | web | PAGE-001/PAGE-001-E01 | default | FULL | `ui-html/web/PAGE-001.html` |
| US-001 | US | web | PAGE-001 | default | FULL | derived from AC-001 |

## Asset List

- Assets: none

## Differences and Pending Confirmation

- None

## UI Review

- UI review status: APPROVED
- Reviewer: Design owner
- Review date: 2026-11-25
- Coverage review status: APPROVED
- Coverage reviewed by: Design owner / 2026-11-25
- Review evidence: `workflow/evidence/06-figma-ui-review.md`
"""

LAYOUT = """page_id,platform,viewport,route,element_id,figma_node_id,x,y,width,height,dom_selector,assert_geometry,assert_text,tolerance_px,text_content,font_size,font_weight,notes
PAGE-001,web,1440x900,/login,PAGE-001-E01,login-brand,0,0,600,900,.brand-panel,Y,N,2,,44px,700,brand panel
"""

HTML_PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><link rel="stylesheet" href="../tokens.css"></head>
<body><div class="brand-panel" data-node-id="login-brand"><h1 data-node-id="login-title">Sign in</h1></div></body></html>
"""

VUE_PAGE = """<template><div class="brand-panel" data-node-id="login-brand"><h1 data-node-id="login-title">Sign in</h1></div></template>
"""

UI_REVIEW_VALID = """# UI Review Report & Requirements-UI Consistency Check

- Change ID: demo
- Reviewer: Design owner
- Review date: 2026-11-25
- UI review status: APPROVED
- Overall consistency: CONSISTENT

## Requirements-UI Consistency Check

| Dimension | Requirement Ref | UI Ref | Status | Findings / Discrepancy |
|---|---|---|---|---|
| Scope & Entry | US-001, AC-001 | PAGE-001 | CONSISTENT | All declared platforms and ACs are covered |
| Data & Fields | AC-001 | PAGE-001 | CONSISTENT | Fields and copy match requirements |
| Actions & Flow | AC-001 | PAGE-001 | CONSISTENT | Sign-in action and transition match |
| Business Rules & Boundaries | AC-001 | PAGE-001 | CONSISTENT | Validation and boundaries match |
| States & Exceptions | AC-001 | PAGE-001 | CONSISTENT | Default state covered |
| Platform & Role | web | PAGE-001 | CONSISTENT | Operator role on web matches |

## Discrepancies & Decisions

- Discrepancies: None
"""


def build_fixture(root: Path, audit: str | None = None, review_doc: str | None = None) -> None:
    scripts = root / "scripts"
    scripts.mkdir(parents=True)
    for name in ("check-figma-audit.py", "gate_common.py"):
        shutil.copy(SCRIPTS_DIR / name, scripts / name)
    design = root / "openspec/changes/demo/design"
    (design / "ui-html/web").mkdir(parents=True)
    (design / "figma-code").mkdir(parents=True)
    (design / "figma-audit.md").write_text(audit or AUDIT, encoding="utf-8")
    (design / "user-stories.md").write_text(USER_STORIES, encoding="utf-8")
    (design / "figma-layout.csv").write_text(LAYOUT, encoding="utf-8")
    (design / "ui-html/README.md").write_text("# UI design\n", encoding="utf-8")
    (design / "ui-html/index.html").write_text("<html><body><a href='web/PAGE-001.html'>PAGE-001</a></body></html>", encoding="utf-8")
    (design / "ui-html/tokens.css").write_text(":root{--brand:#0B5FFF;--bg:#FFFFFF;--space:16px;}\n", encoding="utf-8")
    (design / "ui-html/web/PAGE-001.html").write_text(HTML_PAGE, encoding="utf-8")
    (design / "figma-code/README.md").write_text("# Design code\n", encoding="utf-8")
    (design / "figma-code/PAGE-001.vue").write_text(VUE_PAGE, encoding="utf-8")
    evidence = root / "workflow/evidence"
    evidence.mkdir(parents=True)
    (evidence / "06-figma-ui-review.md").write_text(
        UI_REVIEW_VALID if review_doc is None else review_doc,
        encoding="utf-8",
    )


def run(root: Path) -> tuple[int, str]:
    result = subprocess.run(
        [sys.executable, str(root / "scripts/check-figma-audit.py"),
         "--change", "demo", "--strict", "--require-framework"],
        cwd=str(root),
        capture_output=True, text=True,
    )
    return result.returncode, result.stdout + result.stderr


def main() -> int:
    failures = []
    root = Path(tempfile.mkdtemp())
    try:
        build_fixture(root)
        code, output = run(root)
        if code != 0 or "consistency=CONSISTENT" not in output:
            failures.append("valid fixture: expected pass with consistency=CONSISTENT, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = Path(tempfile.mkdtemp())
    try:
        audit = AUDIT.replace(
            "| AC-001 | AC | web | PAGE-001/PAGE-001-E01 | default | FULL | `ui-html/web/PAGE-001.html` |\n", ""
        )
        build_fixture(root, audit)
        code, output = run(root)
        if code == 0 or "AC-001 has no coverage row" not in output:
            failures.append("missing AC row: expected coverage failure")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    root = Path(tempfile.mkdtemp())
    try:
        audit = AUDIT.replace(
            "| AC-001 | AC | web | PAGE-001/PAGE-001-E01 | default | FULL | `ui-html/web/PAGE-001.html` |",
            "| AC-001 | AC | app | PAGE-001/PAGE-001-E01 | default | FULL | `ui-html/web/PAGE-001.html` |",
        )
        build_fixture(root, audit)
        code, output = run(root)
        if code == 0 or "does not match PAGE PAGE-001 platform" not in output:
            failures.append("platform mismatch: expected coverage failure")
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 4: missing consistency check section in review report
    root = Path(tempfile.mkdtemp())
    try:
        build_fixture(root, review_doc="UI reviewed\n")
        code, output = run(root)
        if code == 0 or "Requirements-UI Consistency Check" not in output:
            failures.append("missing consistency section: expected failure, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 5: missing dimension + N/A without reason
    root = Path(tempfile.mkdtemp())
    try:
        bad_review = UI_REVIEW_VALID.replace(
            "| States & Exceptions | AC-001 | PAGE-001 | CONSISTENT | Default state covered |\n",
            "| States & Exceptions | AC-001 | PAGE-001 | N/A | - |\n",
        ).replace(
            "| Platform & Role | web | PAGE-001 | CONSISTENT | Operator role on web matches |\n",
            "",
        )
        build_fixture(root, review_doc=bad_review)
        code, output = run(root)
        if code == 0 or "Platform & Role" not in output or "N/A" not in output:
            failures.append("missing dimension / N/A reason: expected failure, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 6: INCONSISTENT without documented discrepancy
    root = Path(tempfile.mkdtemp())
    try:
        bad_review = UI_REVIEW_VALID.replace(
            "- Overall consistency: CONSISTENT",
            "- Overall consistency: INCONSISTENT",
        ).replace(
            "| Data & Fields | AC-001 | PAGE-001 | CONSISTENT | Fields and copy match requirements |",
            "| Data & Fields | AC-001 | PAGE-001 | INCONSISTENT | - |",
        )
        build_fixture(root, review_doc=bad_review)
        code, output = run(root)
        if code == 0 or "discrepancy" not in output.lower():
            failures.append("inconsistent without discrepancy: expected failure, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 7: CONSISTENT_WITH_DIFFS with documented discrepancy + APPROVED -> PASS + advisory
    root = Path(tempfile.mkdtemp())
    try:
        diff_review = UI_REVIEW_VALID.replace(
            "- Overall consistency: CONSISTENT",
            "- Overall consistency: CONSISTENT_WITH_DIFFS",
        ).replace(
            "| Data & Fields | AC-001 | PAGE-001 | CONSISTENT | Fields and copy match requirements |",
            "| Data & Fields | AC-001 | PAGE-001 | PARTIAL | UI-DIFF-001: helper caption shortened; accepted by reviewer |",
        ).replace(
            "- Discrepancies: None",
            "| Diff ID | Dimension | Requirement vs UI | Impact | Decision / Disposition |\n"
            "|---|---|---|---|---|\n"
            "| UI-DIFF-001 | Data & Fields | Helper text shortened | Low | Accepted by reviewer |",
        )
        build_fixture(root, review_doc=diff_review)
        code, output = run(root)
        if code != 0 or "WARN (advisory):" not in output or "consistency=CONSISTENT_WITH_DIFFS" not in output:
            failures.append("documented diffs allowed approved: expected pass+advisory, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 8: Chinese headings, conclusion, and dimension names
    root = Path(tempfile.mkdtemp())
    try:
        zh_review = """# UI 评审报告与需求一致性检查

- 变更 ID：demo
- 评审人：设计负责人
- 评审日期：2026-11-25
- UI 评审状态：APPROVED
- 总体一致性结论：CONSISTENT

## 需求与 UI 一致性检查

| 维度 | 需求依据 | UI 位置 | 状态 | 检查发现 / 差异说明 |
|---|---|---|---|---|
| 范围与入口覆盖 | US-001, AC-001 | PAGE-001 | CONSISTENT | 覆盖完整 |
| 字段与信息展示 | AC-001 | PAGE-001 | CONSISTENT | 字段一致 |
| 交互操作与流程跳转 | AC-001 | PAGE-001 | CONSISTENT | 交互一致 |
| 业务规则与边界约束 | AC-001 | PAGE-001 | CONSISTENT | 规则一致 |
| 状态与异常覆盖 | AC-001 | PAGE-001 | CONSISTENT | 状态一致 |
| 角色权限与多端差异 | web | PAGE-001 | CONSISTENT | 角色与平台一致 |

## 差异与评审决策

- 差异：无
"""
        build_fixture(root, review_doc=zh_review)
        code, output = run(root)
        if code != 0 or "consistency=CONSISTENT" not in output:
            failures.append("chinese review report: expected pass, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 9: Design-MCP-to-HTML with Pencil (.pen)
    root = Path(tempfile.mkdtemp())
    try:
        pencil_audit = AUDIT.replace(
            "- HTML provenance: AI-authored from requirements",
            "- HTML provenance: Design-MCP-to-HTML\n- Design tool: Pencil\n- Design source input: design-files/app.pen (frame-login-web)",
        ).replace(
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-11-25 | Success |",
            "| Pencil MCP read + HTML convert | `design-files/app.pen#frame-login-web` | converted to `ui-html/web/PAGE-001.html` | 2026-12-17 | Success |\n"
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-12-17 | Success |",
        )
        build_fixture(root, audit=pencil_audit)
        code, output = run(root)
        if code != 0:
            failures.append("Pencil Design-MCP-to-HTML: expected pass, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 10: Design-MCP-to-HTML with MasterGo
    root = Path(tempfile.mkdtemp())
    try:
        mastergo_audit = AUDIT.replace(
            "- HTML provenance: AI-authored from requirements",
            "- HTML provenance: Design-MCP-to-HTML\n- Design tool: MasterGo\n- Design source input: https://mastergo.com/file/123456?layer_id=88:12",
        ).replace(
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-11-25 | Success |",
            "| MasterGo MCP get_dsl + HTML convert | `fileId=123456 layerId=88:12` | converted to `ui-html/web/PAGE-001.html` | 2026-12-17 | Success |\n"
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-12-17 | Success |",
        )
        build_fixture(root, audit=mastergo_audit)
        code, output = run(root)
        if code != 0:
            failures.append("MasterGo Design-MCP-to-HTML: expected pass, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 11: Design-MCP-to-HTML with generic custom design tool (Pixso)
    root = Path(tempfile.mkdtemp())
    try:
        pixso_audit = AUDIT.replace(
            "- HTML provenance: AI-authored from requirements",
            "- HTML provenance: Design-MCP-to-HTML\n- Design tool: Pixso\n- Design source input: https://pixso.cn/app/design/abc999",
        ).replace(
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-11-25 | Success |",
            "| Pixso MCP read + convert to HTML | `https://pixso.cn/app/design/abc999` | converted to `ui-html/web/PAGE-001.html` | 2026-12-17 | Success |\n"
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-12-17 | Success |",
        )
        build_fixture(root, audit=pixso_audit)
        code, output = run(root)
        if code != 0:
            failures.append("Generic Pixso Design-MCP-to-HTML: expected pass, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 12: Design-tool-agnostic prototype (Axure/Figma URL) with ZERO ui-html/, tokens.css,
    # figma-code/, figma-layout.csv, or read logs -> PASSES as long as PAGE index + Requirements Coverage
    # + 6-dimension Requirements-UI Consistency Check + User Review sign-off are present!
    root = Path(tempfile.mkdtemp())
    try:
        lightweight_audit = """# UI / Prototype Handoff

## Design Source and Selection

- Design source status: APPROVED
- Design source: Axure Interactive Prototype
- Design source input: https://prototype.example.com/demo/login

## PAGEs and Nodes

| PAGE ID | Platform | Design source ref | Notes |
|---|---|---|---|
| PAGE-001 Login | web | https://prototype.example.com/demo/login#page-1 | default, error |

## Requirements Coverage

| Requirement | Type | Platform | PAGE / Block | Coverage | Evidence / notes |
|---|---|---|---|---|---|
| AC-001 | AC | web | PAGE-001 | FULL | Prototype login screen |
| US-001 | US | web | PAGE-001 | FULL | derived from AC-001 |

## UI Review

- UI review status: APPROVED_WITH_DIFFS
- Reviewer: Product owner
- Review date: 2026-12-18
- Coverage review status: APPROVED
- Coverage reviewed by: Product owner / 2026-12-18
- Review evidence: `workflow/evidence/06-figma-ui-review.md`
"""
        build_fixture(root, audit=lightweight_audit)
        shutil.rmtree(root / "openspec/changes/demo/design/ui-html")
        shutil.rmtree(root / "openspec/changes/demo/design/figma-code")
        (root / "openspec/changes/demo/design/figma-layout.csv").unlink()
        code, output = run(root)
        if code != 0 or "consistency=CONSISTENT" not in output:
            failures.append("Lightweight prototype without HTML/layout CSV: expected pass, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 13: Missing Design source or broken local design file path -> FAIL
    root = Path(tempfile.mkdtemp())
    try:
        broken_ref_audit = AUDIT.replace(
            "| PAGE-001 Login (web) | web | `ui-html/web/PAGE-001.html` | 1440×900 | default |",
            "| PAGE-001 Login (web) | web | `ui-html/web/DOES-NOT-EXIST.html` | 1440×900 | default |",
        )
        build_fixture(root, audit=broken_ref_audit)
        code, output = run(root)
        if code == 0 or "does not exist" not in output.lower():
            failures.append("Broken local design file reference: expected failure, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 14: Legacy Figma-to-HTML without explicit Design tool -> PASS (backward compatible)
    root = Path(tempfile.mkdtemp())
    try:
        legacy_figma_audit = AUDIT.replace(
            "- HTML provenance: AI-authored from requirements",
            "- HTML provenance: Figma-to-HTML (AI conversion)\n- Figma input: https://www.figma.com/design/abc123/Login?node-id=1-2",
        ).replace(
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-11-25 | Success |",
            "| Figma MCP convert to HTML | `fileKey=abc123` | converted to `ui-html/web/PAGE-001.html` | 2026-12-17 | Success |\n"
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-12-17 | Success |",
        )
        build_fixture(root, audit=legacy_figma_audit)
        code, output = run(root)
        if code != 0:
            failures.append("Legacy Figma-to-HTML: expected pass, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 15: Direct Design MCP (non-Figma: Pencil) without ui-html/ -> PASS
    root = Path(tempfile.mkdtemp())
    try:
        direct_pencil_audit = (
            AUDIT.replace(
                "- Design source: Design-to-HTML\n- HTML provenance: AI-authored from requirements",
                "- Design source: Design MCP (direct)\n- Design tool: Pencil\n- Design source input: design-files/app.pen (frame-login-web)",
            )
            .replace(
                "| HTML design | design/ui-html/index.html | READ |",
                "| Design MCP | Pencil MCP (`design-files/app.pen`) | READ |",
            )
            .replace(
                "| PAGE-001 Login (web) | web | `ui-html/web/PAGE-001.html` | 1440×900 | default |",
                "| PAGE-001 Login (web) | web | `frame-login-web` | 1440×900 | default |",
            )
            .replace(
                "## HTML Design Docs\n\n- `design/ui-html/index.html`, `design/ui-html/web/PAGE-001.html`\n\n"
                "## HTML Read Records\n\n"
                "| Step/command | Target | Actual result | Time | Status |\n"
                "|---|---|---|---|---|\n"
                "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-11-25 | Success |",
                "## MCP Read Records\n\n"
                "| Tool/Command | Target | Actual result | Time | Status |\n"
                "|---|---|---|---|---|\n"
                "| Pencil MCP batch_get | `design-files/app.pen#frame-login-web` | nodes and geometry read | 2026-12-17 | Success |\n"
                "| Pencil MCP get_variables | `design-files/app.pen` | color and spacing tokens read | 2026-12-17 | Success |",
            )
            .replace(
                "- Source: `figma-code/README.md`; transcribed from `ui-html/`.",
                "- Source: `figma-code/README.md`; transcribed from Pencil MCP read output.",
            )
        )
        build_fixture(root, audit=direct_pencil_audit)
        shutil.rmtree(root / "openspec/changes/demo/design/ui-html")
        code, output = run(root)
        if code != 0:
            failures.append("Direct Pencil MCP: expected pass, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    # Case 16: User-provided HTML normalized from archive -> PASS
    root = Path(tempfile.mkdtemp())
    try:
        user_html_audit = AUDIT.replace(
            "- HTML provenance: AI-authored from requirements",
            "- HTML provenance: User-provided HTML\n- Design tool: N/A\n- Design source input: raw-exports/login-prototype.zip",
        ).replace(
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-11-25 | Success |",
            "| User HTML normalize | `raw-exports/login-prototype.zip` | unpacked & normalized to `ui-html/web/PAGE-001.html` with tokens & data-node-id | 2026-12-17 | Success |\n"
            "| Headless render + DOM measure | `ui-html/web/PAGE-001.html` @ 1440×900 | geometry/text/font extracted for 2 assertion rows | 2026-12-17 | Success |",
        )
        build_fixture(root, audit=user_html_audit)
        code, output = run(root)
        if code != 0:
            failures.append("User-provided HTML normalized: expected pass, got exit %d: %s" % (code, output))
    finally:
        shutil.rmtree(root, ignore_errors=True)

    if failures:
        print("FIGMA_COVERAGE_FAILED")
        for failure in failures:
            print(" - " + failure)
        return 1
    print("FIGMA_COVERAGE_PASSED (16 cases)")
    return 0


def test_main() -> None:
    assert main() == 0


if __name__ == "__main__":
    raise SystemExit(main())
