#!/usr/bin/env python3
"""Validate stage 03 existing-system and third-party baseline sections.

The stage 03 interview must answer whether the project is a new system or a
secondary development on an existing system, and which third-party interfaces
it depends on. This checker verifies that the answers are actually written into
the architecture baseline and that existing-system constraints / third-party
constraints are registered in the machine constraint registry.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))
import gate_common as gm  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

EXISTING_RE = re.compile(r"(?m)^(?:##|###)\s*(?:[0-9]+\.?\s*)?(?:现有系统二开约束|Existing System Secondary-Development Constraints).*$")
THIRD_RE = re.compile(r"(?m)^(?:##|###)\s*(?:[0-9]+\.?\s*)?(?:第三方接口依赖清单|Third-Party Interface Dependency List).*$")
OSS_RE = re.compile(r"(?m)^(?:##|###)\s*(?:[0-9]+\.?\s*)?(?:开源参考项目|开源项目参考|Open-Source Reference Projects).*$", re.I)
API_THIRD_RE = re.compile(r"(?m)^(?:##|###)\s*(?:[0-9]+\.?\s*)?(?:第三方接口与集成约定|Third-Party Interface and Integration Conventions).*$")
PLACEHOLDER_RE = re.compile(r"TODO|TBD|PENDING|待确认|待补充|\[填充\]", re.I)
NONE_RE = re.compile(r"^(?:-\s*)?(N/A|NONE|无|不适用|none)\b", re.I)
URL_RE = re.compile(r"https?://[^\s|\])>]+")


def section_body(text: str, pattern: re.Pattern[str]) -> str | None:
    match = pattern.search(text)
    if not match:
        return None
    start = match.end()
    next_heading = re.search(r"(?m)^(?:##|###)\s", text[start:])
    return (text[start:start + next_heading.start()] if next_heading else text[start:]).strip()


def strip_quotes(body: str) -> str:
    lines = [line for line in body.splitlines() if not line.lstrip().startswith(">")]
    return "\n".join(lines).strip()


def is_none(body: str) -> bool:
    return bool(NONE_RE.match(strip_quotes(body)))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(ROOT), help="Project root (defaults to this package)")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()
    profile = gm.get_governance_profile(root)

    tech = root / "docs" / "architecture" / "technology-decisions.md"
    api = root / "docs" / "architecture" / "api-conventions.md"
    if not api.is_file() and profile == "lite" and (root / "docs" / "architecture" / "conventions.md").is_file():
        api = root / "docs" / "architecture" / "conventions.md"
    flows = root / "docs" / "architecture" / "data-flows.md"
    if not flows.is_file() and profile == "lite" and (root / "docs" / "architecture" / "architecture.md").is_file():
        flows = root / "docs" / "architecture" / "architecture.md"
    registry = root / "docs" / "architecture" / "constraint-registry.json"

    errors: list[str] = []
    if not tech.is_file():
        errors.append(f"missing {tech}")
        tech_text = ""
    else:
        tech_text = tech.read_text(encoding="utf-8", errors="replace")

    existing = section_body(tech_text, EXISTING_RE)
    third = section_body(tech_text, THIRD_RE)
    oss = section_body(tech_text, OSS_RE)
    if existing is None:
        errors.append("technology-decisions.md missing heading: 现有系统二开约束")
    if third is None:
        errors.append("technology-decisions.md missing heading: 第三方接口依赖清单")
    if profile != "lite" and oss is None:
        errors.append("technology-decisions.md missing heading: 开源参考项目 / Open-Source Reference Projects")
    if args.strict:
        strict_sections = [
            ("现有系统二开约束", existing),
            ("第三方接口依赖清单", third),
        ]
        if profile != "lite":
            strict_sections.append(("开源参考项目 / Open-Source Reference Projects", oss))
        for name, body in strict_sections:
            if body and PLACEHOLDER_RE.search(body):
                errors.append(f"technology-decisions.md section {name} still contains placeholders")
    if profile != "lite" and oss is not None:
        oss_content = strip_quotes(oss)
        if not oss_content:
            errors.append(
                "technology-decisions.md section 开源参考项目 / Open-Source Reference Projects is empty; "
                "record real repository URLs or NONE + reason"
            )
        elif is_none(oss_content):
            reason_tail = NONE_RE.sub("", oss_content, count=1).strip(" :：-—+＋()（）\n\t")
            if not reason_tail:
                errors.append(
                    "technology-decisions.md section 开源参考项目 / Open-Source Reference Projects "
                    "uses NONE/N/A without a reason"
                )
        elif not URL_RE.search(oss_content):
            errors.append(
                "technology-decisions.md section 开源参考项目 / Open-Source Reference Projects "
                "must include at least one real https?:// repository URL or write NONE + reason"
            )
    if existing and is_none(existing):
        existing_active = False
    else:
        existing_active = bool(existing)
    third_active = bool(third) and not is_none(third)
    oss_active = bool(oss) and not is_none(oss)

    if existing_active:
        if not any(keyword in existing for keyword in ("代码地址", "仓库", "commit", "分支", "code address", "repository", "branch")):
            errors.append("现有系统二开约束 / Existing System Secondary-Development Constraints must record code access (code address/repository/branch/commit)")
    if third_active:
        if not api.is_file():
            errors.append(f"missing {api}")
        else:
            api_text = api.read_text(encoding="utf-8", errors="replace")
            if not API_THIRD_RE.search(api_text):
                errors.append("api-conventions.md missing heading: 第三方接口与集成约定")
        if not flows.is_file():
            errors.append(f"missing {flows}")
        else:
            flow_text = flows.read_text(encoding="utf-8", errors="replace")
            if not re.search(r"第三方|EXTERNAL|third-party", flow_text, re.I):
                errors.append("data-flows.md does not mention third-party / EXTERNAL data flow")

    constraints: list[str] = []
    if registry.is_file():
        try:
            data = json.loads(registry.read_text(encoding="utf-8"))
            constraints = [str(c.get("id", "")) for c in data.get("constraints", []) if c.get("id")]
        except json.JSONDecodeError as exc:
            errors.append(f"constraint-registry.json invalid JSON: {exc}")
    elif profile != "lite" or existing_active or third_active:
        errors.append(f"missing {registry}")
    if existing_active and not any(cid.upper().startswith("LEGACY-") for cid in constraints):
        errors.append("existing-system constraints missing: add LEGACY-* entries to constraint-registry.json")
    if third_active and not any(cid.upper().startswith("EXT-") for cid in constraints):
        errors.append("third-party constraints missing: add EXT-* entries to constraint-registry.json")

    for error in errors:
        print("ERROR:", error)
    if errors:
        print(f"Architecture baseline check failed: {len(errors)} error(s).")
        return 1
    print(f"Architecture baseline passed: existing-system={existing_active}, third-party={third_active}, "
          f"opensource-refs={oss_active}, constraints={len(constraints)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
