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

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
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


_API_ADVISORY_ANCHORS = (
    ("auth/data-scope", re.compile(r"auth|token|rbac|abac|permission|认证|鉴权|授权|权限|数据范围", re.I)),
    ("error/envelope", re.compile(r"error model|envelope|status code|错误|信封|响应", re.I)),
    ("shared-protocols (pagination/ID/time/currency/dict)", re.compile(r"pagination|timezone|currency|bigint|dict|enum|分页|时区|金额|精度|字典|枚举", re.I)),
    ("runtime-aspects/context/audit", re.compile(r"aspect|interceptor|filter|context|traceid|audit|masking|切面|拦截器|过滤器|上下文|审计|脱敏", re.I)),
    ("data-access/concurrency (soft-delete/lock/idempotency)", re.compile(r"soft[- ]?delete|optimistic|lock|idempoten|tenant|软删|乐观锁|分布式锁|幂等|多租户", re.I)),
    ("shared-contract/payload-evolution (tolerant-reader/discriminator)", re.compile(r"tolerant[- ]?reader|schema[-_]?version|discriminator|shared[- ]contract|payload[- ]evolution|多形态|判别字段|共享契约|载荷演进|向前兼容|向后兼容", re.I)),
    ("security/secrets", re.compile(r"cors|xss|csrf|ssrf|secret|security|安全|密钥|越权", re.I)),
)
_MIGRATION_ADVISORY_ANCHOR = (
    "db-migration/seed",
    re.compile(r"migrat|flyway|liquibase|alembic|prisma|seed|expand-contract|迁移|种子数据|初始化数据", re.I),
)
_FRONTEND_ADVISORY_ANCHORS = (
    ("frontend-state/cleanup", re.compile(r"state management|store|logout|multi-tab|url|状态管理|全局状态|登出|多\s*tab", re.I)),
    ("frontend-request/401", re.compile(r"request layer|http client|401|refresh|queue|请求层|无感刷新|并发队列", re.I)),
)


def _check_cross_cutting_advisories(root: Path, api_path: Path) -> list[str]:
    """Emit non-blocking warnings when key cross-cutting decision anchors are absent."""
    if not api_path.is_file():
        return []
    api_text = api_path.read_text(encoding="utf-8", errors="replace")
    is_consolidated = api_path.name == "conventions.md"
    fe_path = api_path if is_consolidated else root / "docs" / "architecture" / "frontend-conventions.md"
    fe_text = fe_path.read_text(encoding="utf-8", errors="replace") if fe_path.is_file() else ""
    deploy_path = root / "docs" / "architecture" / "containers-and-deployment.md"
    deploy_text = deploy_path.read_text(encoding="utf-8", errors="replace") if deploy_path.is_file() else ""
    arch_path = root / "docs" / "architecture" / "architecture.md"
    arch_text = arch_path.read_text(encoding="utf-8", errors="replace") if arch_path.is_file() else ""

    ui_mode = ""
    manifest = root / "docs" / "architecture" / "baseline-manifest.json"
    if manifest.is_file():
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                ui_mode = str(data.get("ui_mode") or "").strip().lower()
        except Exception:
            pass

    warnings: list[str] = []
    for label, rx in _API_ADVISORY_ANCHORS:
        if not rx.search(api_text):
            warnings.append(f"cross-cutting anchor missing in {api_path.name}: {label}")
    mig_label, mig_rx = _MIGRATION_ADVISORY_ANCHOR
    if not mig_rx.search("\n".join((api_text, deploy_text, arch_text))):
        warnings.append(f"cross-cutting anchor missing in {api_path.name}/containers-and-deployment.md: {mig_label}")
    if ui_mode != "no-ui" and fe_text:
        for label, rx in _FRONTEND_ADVISORY_ANCHORS:
            if not rx.search(fe_text):
                warnings.append(f"cross-cutting anchor missing in {fe_path.name}: {label}")
    return warnings


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--root", default=str(ROOT), help="Project root (defaults to this package)")
    ap.add_argument("--strict", action="store_true")
    args = ap.parse_args()
    root = Path(args.root).resolve()

    tech = root / "docs" / "architecture" / "technology-decisions.md"
    api = root / "docs" / "architecture" / "api-conventions.md"
    if not api.is_file() and (root / "docs" / "architecture" / "conventions.md").is_file():
        api = root / "docs" / "architecture" / "conventions.md"
    flows = root / "docs" / "architecture" / "data-flows.md"
    if not flows.is_file() and (root / "docs" / "architecture" / "architecture.md").is_file():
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
    if args.strict:
        strict_sections = [
            ("现有系统二开约束", existing),
            ("第三方接口依赖清单", third),
        ]
        if oss is not None:
            strict_sections.append(("开源参考项目 / Open-Source Reference Projects", oss))
        for name, body in strict_sections:
            if body and PLACEHOLDER_RE.search(body):
                errors.append(f"technology-decisions.md section {name} still contains placeholders")
    # Opt-in under unified governance: validate Open-Source Reference Projects strictly
    # whenever the section is present, and skip cleanly when omitted.
    if oss is not None:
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
    elif existing_active or third_active:
        errors.append(f"missing {registry}")
    if existing_active and not any(cid.upper().startswith("LEGACY-") for cid in constraints):
        errors.append("existing-system constraints missing: add LEGACY-* entries to constraint-registry.json")
    if third_active and not any(cid.upper().startswith("EXT-") for cid in constraints):
        errors.append("third-party constraints missing: add EXT-* entries to constraint-registry.json")

    warnings = _check_cross_cutting_advisories(root, api)
    for warning in warnings:
        print("WARN:", warning)
    for error in errors:
        print("ERROR:", error)
    if errors:
        print(f"Architecture baseline check failed: {len(errors)} error(s).")
        return 1
    print(f"Architecture baseline passed: existing-system={existing_active}, third-party={third_active}, "
          f"opensource-refs={oss_active}, constraints={len(constraints)}, advisories={len(warnings)}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
