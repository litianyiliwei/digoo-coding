#!/usr/bin/env python3
"""Validate bundled Skills, rules, step contracts, and package integrity."""
from pathlib import Path
import json
import os
import re
import subprocess
import sys

from digoo_workflow import paths as _digoo_paths  # noqa: E402

TOOLKIT_ROOT = _digoo_paths.toolkit_root()
_SCRIPTS_DIR = Path(__file__).resolve().parent
skills_dir = _digoo_paths.toolkit_asset("skills")

errors = []
skill_paths = sorted(skills_dir.glob("*/SKILL.md"))
if not skill_paths:
    errors.append(f"No skills/*/SKILL.md found under {skills_dir}")

ids = set()
for p in skill_paths:
    body = p.read_text(encoding="utf-8")
    rel = p.relative_to(TOOLKIT_ROOT).as_posix()
    dirname = p.parent.name
    if not re.match(r"^[a-z0-9]+(-[a-z0-9]+)*$", dirname):
        errors.append(f"Invalid Skill directory name: {dirname}")
    if not body.startswith("---\n") and not body.startswith("---\r\n"):
        errors.append(f"Missing YAML frontmatter: {rel}")
        continue
    parts = body.split("---", 2)
    if len(parts) < 3:
        errors.append(f"Unclosed frontmatter: {rel}")
        continue
    fm = parts[1]
    name = re.search(r"(?m)^name:\s*([a-z0-9-]+)\s*$", fm)
    desc = re.search(r"(?m)^description:\s*(.+)$", fm)
    if not name:
        errors.append(f"Frontmatter name missing: {rel}")
    elif name.group(1) != dirname:
        errors.append(f"name != directory: {rel}")
    if not desc or not desc.group(1).strip():
        errors.append(f"Frontmatter description missing: {rel}")
    ids.add(dirname)
    if len(body.strip()) < 500:
        errors.append(f"Skill suspiciously short: {rel}")
    if "python scripts/" in body or "bash scripts/" in body:
        errors.append(f"Legacy script invocation found in Skill: {rel}")

# Validate bundled unified rules files exist.
for rule_rel in ("rules/workflow-rules.md", "rules/workflow-rules-zh.md"):
    rule_path = TOOLKIT_ROOT / rule_rel
    if not rule_path.is_file():
        errors.append(f"Missing bundled rule file: {rule_rel}")

# Verify Chinese stage I/O overview stays synced with the generated English master hash.
en_overview = TOOLKIT_ROOT / "process" / "STAGE-IO-OVERVIEW.md"
zh_overview = TOOLKIT_ROOT / "process" / "STAGE-IO-OVERVIEW-zh.md"
if en_overview.is_file() and zh_overview.is_file():
    en_sha = re.search(r"src-sha256:([0-9a-f]+)", en_overview.read_text(encoding="utf-8"))
    zh_sha = re.search(r"src-sha256:([0-9a-f]+)", zh_overview.read_text(encoding="utf-8"))
    if not en_sha or not zh_sha or en_sha.group(1) != zh_sha.group(1):
        errors.append(
            "STAGE-IO-OVERVIEW-zh.md src-sha256 does not match STAGE-IO-OVERVIEW.md "
            f"(en={en_sha.group(1) if en_sha else 'missing'}, "
            f"zh={zh_sha.group(1) if zh_sha else 'missing'})"
        )

# Run sub-checks via the unified digoo_workflow CLI entrypoint.
_env = os.environ.copy()
_subchecks = [
    ("Step artifact contract check", [sys.executable, "-m", "digoo_workflow", "check", "step-contracts"]),
    ("Output template matrix check", [sys.executable, "-m", "digoo_workflow", "check", "output-template-matrix"]),
    ("Stage I/O overview check", [sys.executable, "-m", "digoo_workflow", "stage-io-report", "--check"]),
    ("Output consumption check", [sys.executable, "-m", "digoo_workflow", "check", "output-consumption"]),
]
for label, cmd in _subchecks:
    r = subprocess.run(cmd, capture_output=True, text=True, env=_env)
    if r.returncode:
        detail = (r.stdout + r.stderr).strip().replace("\n", " | ")
        errors.append(f"{label} failed: {detail}")

# Python syntax-check bundled scripts without generating __pycache__ files.
for p in sorted(_SCRIPTS_DIR.glob("*.py")):
    try:
        compile(p.read_text(encoding="utf-8"), str(p), "exec")
    except SyntaxError as exc:
        errors.append(f"Python syntax error in {p.name}: {exc}")

METHOD_SKILLS = {
    "competitor-research",
    "opensource-reference-research",
    "existing-code-impact-analysis",
    "baseline-impact-classification",
}

contract_doc = json.loads(
    _digoo_paths.toolkit_asset("process/STEP-ARTIFACT-CONTRACTS.json").read_text(encoding="utf-8")
)
expected_steps = len(contract_doc["steps"])
required_methods = {
    str(requirement.get("skill") or "").strip()
    for rule in (contract_doc.get("method_policy") or {}).values()
    for requirement in (rule.get("required") or [])
}
for method in sorted(METHOD_SKILLS):
    if method not in required_methods:
        errors.append(f"Method Skill is not required by method_policy: {method}")

expected_total_skills = expected_steps + len(METHOD_SKILLS)
if len(skill_paths) < expected_total_skills:
    errors.append(
        f"Expected at least {expected_total_skills} Skills "
        f"({expected_steps} contract steps + {len(METHOD_SKILLS)} method skills); found {len(skill_paths)}"
    )

print(f"Skills: {len(skill_paths)}")
if errors:
    for e in errors:
        print("ERROR:", e)
    print(f"Package checks failed: {len(errors)} issue(s).")
    sys.exit(1)

print(
    "Package checks passed: Skill names/frontmatter/digoo CLI hygiene, bundled rules, "
    "step input/output contracts, stage I/O overview freshness, output consumption, "
    "template matrix, and Python syntax."
)
