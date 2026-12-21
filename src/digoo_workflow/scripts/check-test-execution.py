#!/usr/bin/env python3
"""Stage 08/09 Test Execution Closure Gate.

Parses machine-readable test reports (JUnit XML, Vitest JSON, Playwright JSON),
reconciles executed test results against ``openspec/changes/<change-id>/design/test-cases.csv``,
and writes structured closure evidence JSON.

Exit codes: 0 = PASS, 1 = FAIL, 2 = usage/configuration error.
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import gate_common

from digoo_workflow import paths as _digoo_paths  # noqa: E402
ROOT = _digoo_paths.project_root()
GATES_REL = "docs/architecture/quality-gates.json"
CHANGE_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TEST_ID_RE = re.compile(r"(?<![A-Za-z0-9])TEST[-_](\d{3,})(?![A-Za-z0-9])", re.IGNORECASE)
AC_ID_RE = re.compile(r"\bAC-\d{3}\b")
REPORT_FORMATS = ("junit", "vitest-json", "playwright-json")
JOURNEY_E2E_LEVEL_RE = re.compile(
    r"(?:^|[-_\s/])(?:e2e|end-to-end|journey|session)(?:$|[-_\s/])",
    re.IGNORECASE,
)
JOURNEY_E2E_REPORT_FORMATS = ("playwright-json", "junit")
FORBIDDEN_JOURNEY_MOCK_RE = re.compile(
    r"\b(?:mock[-_\s]?request|mock[-_\s]?api|stub[-_\s]?api|vi\.mock|jest\.mock)\b",
    re.IGNORECASE,
)


def is_journey_or_e2e_level(level: str) -> bool:
    """Return True when a test-cases.csv level requires real E2E/integration execution."""
    return bool(JOURNEY_E2E_LEVEL_RE.search((level or "").strip()))


class ConfigError(Exception):
    """Usage or configuration error; maps to exit code 2."""


def normalize_test_ids(text: str) -> list[str]:
    """Extract and normalize TEST IDs from arbitrary text as ``TEST-<digits>``."""
    if not text:
        return []
    found: list[str] = []
    seen: set[str] = set()
    for match in TEST_ID_RE.finditer(text):
        tid = f"TEST-{match.group(1)}"
        if tid not in seen:
            seen.add(tid)
            found.append(tid)
    return found


def normalize_single_test_id(raw: str) -> str | None:
    """Normalize a single CSV test_id value, or return None if invalid."""
    ids = normalize_test_ids(raw.strip())
    return ids[0] if len(ids) == 1 else None


def to_posix_rel(path: Path, root: Path) -> str:
    """Return a POSIX-normalized path relative to ``root`` when inside it."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return str(path).replace("\\", "/")


def parse_iso8601_utc(value: str) -> float | None:
    """Parse an ISO-8601 timestamp string into a UTC epoch float."""
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_junit(path: Path) -> tuple[list[tuple[list[str], str]], int, int, int]:
    """Parse a JUnit XML report. Returns (outcomes, executed, passed, failed)."""
    try:
        tree = ET.parse(path)
    except (OSError, ET.ParseError) as exc:
        raise ValueError(f"invalid JUnit XML: {exc}") from exc

    root_elem = tree.getroot()
    root_tag = _local_tag(root_elem.tag)
    if root_tag not in ("testsuite", "testsuites"):
        raise ValueError(f"unexpected JUnit root element <{root_tag}>")

    outcomes: list[tuple[list[str], str]] = []
    executed = 0
    passed = 0
    failed = 0

    def walk(elem: ET.Element, suite_names: list[str]) -> None:
        nonlocal executed, passed, failed
        tag = _local_tag(elem.tag)
        if tag == "testsuite":
            name = (elem.get("name") or "").strip()
            next_suites = suite_names + ([name] if name else [])
            for child in elem:
                walk(child, next_suites)
        elif tag == "testsuites":
            for child in elem:
                walk(child, suite_names)
        elif tag == "testcase":
            parts = suite_names + [
                elem.get("classname") or "",
                elem.get("name") or "",
            ]
            tids = normalize_test_ids(" ".join(parts))
            child_tags = {_local_tag(c.tag) for c in elem}
            if "failure" in child_tags or "error" in child_tags:
                status = "FAIL"
                executed += 1
                failed += 1
            elif "skipped" in child_tags:
                status = "SKIPPED"
            else:
                status = "PASS"
                executed += 1
                passed += 1
            outcomes.append((tids, status))

    walk(root_elem, [])
    return outcomes, executed, passed, failed


def parse_vitest_json(path: Path) -> tuple[list[tuple[list[str], str]], int, int, int]:
    """Parse a Vitest JSON report. Returns (outcomes, executed, passed, failed)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid Vitest JSON: {exc}") from exc

    if not isinstance(data, dict) or not isinstance(data.get("testResults"), list):
        raise ValueError("Vitest JSON must be an object with a 'testResults' list")

    outcomes: list[tuple[list[str], str]] = []
    executed = 0
    passed = 0
    failed = 0

    for suite in data.get("testResults", []):
        if not isinstance(suite, dict):
            continue
        assertions = suite.get("assertionResults", [])
        if not isinstance(assertions, list):
            continue
        for assertion in assertions:
            if not isinstance(assertion, dict):
                continue
            ancestors = assertion.get("ancestorTitles")
            ancestor_text = (
                " ".join(str(a) for a in ancestors if isinstance(a, str))
                if isinstance(ancestors, list)
                else ""
            )
            text = " ".join([
                ancestor_text,
                str(assertion.get("fullName") or ""),
                str(assertion.get("title") or ""),
            ])
            tids = normalize_test_ids(text)
            raw_status = str(assertion.get("status") or "").strip().lower()
            if raw_status == "passed":
                status = "PASS"
                executed += 1
                passed += 1
            elif raw_status in ("pending", "skipped", "todo", "disabled"):
                status = "SKIPPED"
            else:
                status = "FAIL"
                executed += 1
                failed += 1
            outcomes.append((tids, status))

    return outcomes, executed, passed, failed


def parse_playwright_json(path: Path) -> tuple[list[tuple[list[str], str]], int, int, int]:
    """Parse a Playwright JSON report. Returns (outcomes, executed, passed, failed)."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid Playwright JSON: {exc}") from exc

    if not isinstance(data, dict) or not isinstance(data.get("suites"), list):
        raise ValueError("Playwright JSON must be an object with a 'suites' list")

    outcomes: list[tuple[list[str], str]] = []
    executed = 0
    passed = 0
    failed = 0

    def walk_suites(suites: list, parent_titles: list[str]) -> None:
        nonlocal executed, passed, failed
        for suite in suites:
            if not isinstance(suite, dict):
                continue
            title = str(suite.get("title") or "").strip()
            titles = parent_titles + ([title] if title else [])
            nested = suite.get("suites", [])
            if isinstance(nested, list):
                walk_suites(nested, titles)
            specs = suite.get("specs", [])
            if not isinstance(specs, list):
                continue
            for spec in specs:
                if not isinstance(spec, dict):
                    continue
                spec_title = str(spec.get("title") or "").strip()
                tids = normalize_test_ids(" ".join(titles + ([spec_title] if spec_title else [])))
                tests = spec.get("tests", [])
                if not isinstance(tests, list):
                    continue
                for test in tests:
                    if not isinstance(test, dict):
                        continue
                    test_status = str(test.get("status") or "").strip().lower()
                    results = test.get("results", [])
                    if isinstance(results, list) and results:
                        last_result = results[-1] if isinstance(results[-1], dict) else {}
                        final_status = str(last_result.get("status") or "").strip().lower()
                        if final_status in ("passed", "expected") or test_status == "expected":
                            status = "PASS"
                            executed += 1
                            passed += 1
                        elif final_status == "skipped" or test_status == "skipped":
                            status = "SKIPPED"
                        else:
                            status = "FAIL"
                            executed += 1
                            failed += 1
                    else:
                        if test_status in ("passed", "expected"):
                            status = "PASS"
                            executed += 1
                            passed += 1
                        elif test_status == "skipped":
                            status = "SKIPPED"
                        else:
                            status = "FAIL"
                            executed += 1
                            failed += 1
                    outcomes.append((tids, status))

    walk_suites(data.get("suites", []), [])
    return outcomes, executed, passed, failed


PARSERS = {
    "junit": parse_junit,
    "vitest-json": parse_vitest_json,
    "playwright-json": parse_playwright_json,
}


def resolve_glob_files(base: Path, pattern: str) -> list[Path]:
    """Resolve a glob pattern (POSIX or Windows separators) relative to ``base``."""
    norm = pattern.replace("\\", "/").strip()
    if not norm:
        return []
    raw_path = Path(norm)
    if raw_path.is_absolute():
        search_pattern = norm
    else:
        search_pattern = (base / norm).as_posix()
    matched = [Path(p).resolve() for p in glob.glob(search_pattern, recursive=True)]
    return sorted({p for p in matched if p.is_file()}, key=lambda p: p.as_posix())


def resolve_stack_report_files(root: Path, stack_root: str, report_glob: str) -> list[Path]:
    """Resolve a stack's report_glob relative to root or stack_root."""
    norm_glob = report_glob.replace("\\", "/").strip()
    while norm_glob.startswith("./"):
        norm_glob = norm_glob[2:]
    norm_stack = stack_root.replace("\\", "/").strip().strip("/")

    if norm_stack and norm_stack != ".":
        if norm_glob == norm_stack or norm_glob.startswith(norm_stack + "/"):
            return resolve_glob_files(root, norm_glob)
        # Support stack-relative report_glob (per quality_gates.py), falling back to root-relative
        stack_matches = resolve_glob_files(root / norm_stack, norm_glob)
        if stack_matches:
            return stack_matches
    return resolve_glob_files(root, norm_glob)


def parse_report_cli_spec(raw: str) -> tuple[str, str]:
    """Parse ``<format>:<path-or-glob>`` CLI flag."""
    if ":" not in raw:
        raise ConfigError(
            f"--report must be '<format>:<path-or-glob>', got {raw!r}"
        )
    fmt, pattern = raw.split(":", 1)
    fmt = fmt.strip()
    pattern = pattern.strip()
    if fmt not in REPORT_FORMATS:
        raise ConfigError(
            f"unsupported report format {fmt!r}; expected one of {', '.join(REPORT_FORMATS)}"
        )
    if not pattern:
        raise ConfigError(f"--report path/glob must be non-empty: {raw!r}")
    return fmt, pattern


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--change", required=True, help="OpenSpec Change id (kebab-case slug)")
    parser.add_argument(
        "--root",
        default=str(ROOT),
        help="Project root directory (defaults to this repository)",
    )
    parser.add_argument(
        "--report",
        action="append",
        default=[],
        help="Explicit report spec '<format>:<path-or-glob>' (repeatable)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output evidence JSON path (absolute or root-relative)",
    )
    parser.add_argument(
        "--independent",
        action="store_true",
        help="Stage 09 independent verification mode (requires identities and fresh reports)",
    )
    parser.add_argument("--identity", default="", help="Verifier identity (required with --independent)")
    parser.add_argument(
        "--builder-identity",
        default="",
        help="Builder identity (required and distinct with --independent)",
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="Enable strict checking",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not CHANGE_ID_RE.fullmatch(args.change):
        print(f"ERROR: invalid --change id: {args.change!r}", file=sys.stderr)
        return 2

    root = Path(args.root).resolve()
    change_id = args.change
    evidence_dir = root / "openspec" / "changes" / change_id / "design" / "evidence"
    default_out_name = (
        "independent-test-execution-check.json"
        if args.independent
        else "test-execution-check.json"
    )
    if args.out:
        out_path = Path(args.out)
        if not out_path.is_absolute():
            out_path = (root / out_path).resolve()
    else:
        out_path = evidence_dir / default_out_name

    # Validate explicit --report specs upfront (config errors exit 2)
    explicit_specs: list[tuple[str, str]] = []
    try:
        for raw_spec in args.report:
            explicit_specs.append(parse_report_cli_spec(raw_spec))
    except ConfigError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2

    errors: list[str] = []
    affected_stack_ids: list[str] = []
    discovered_files: list[tuple[str, Path]] = []
    seen_file_keys: set[tuple[str, str]] = set()

    # 1. Discover report files
    if explicit_specs:
        for fmt, pattern in explicit_specs:
            matches = resolve_glob_files(root, pattern)
            if not matches:
                errors.append(
                    f"report glob matched no files ({fmt}): {pattern.replace(chr(92), '/')}"
                )
                continue
            for path in matches:
                key = (fmt, path.as_posix())
                if key not in seen_file_keys:
                    seen_file_keys.add(key)
                    discovered_files.append((fmt, path))
    else:
        gates_path = root / GATES_REL
        if not gates_path.is_file():
            print(
                f"ERROR: missing {GATES_REL} and no --report specified",
                file=sys.stderr,
            )
            return 2
        try:
            gates_doc = json.loads(gates_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            print(f"ERROR: invalid {GATES_REL}: {exc}", file=sys.stderr)
            return 2
        if not isinstance(gates_doc, dict):
            print(f"ERROR: {GATES_REL} must contain a JSON object", file=sys.stderr)
            return 2

        affected_stacks, _uncovered, changed_files = gate_common.resolve_affected_stacks(
            root, change_id, gates_doc
        )
        if affected_stacks:
            target_stacks = affected_stacks
        elif not changed_files:
            raw_stacks = gates_doc.get("stacks", [])
            target_stacks = [s for s in raw_stacks if isinstance(s, dict)]
        else:
            target_stacks = []

        for stack in target_stacks:
            stack_id = str(stack.get("id") or "").strip()
            test_cfg = stack.get("test")
            if not isinstance(test_cfg, dict):
                continue
            fmt = str(test_cfg.get("report_format") or "").strip()
            report_glob = str(test_cfg.get("report_glob") or "").strip()
            if not fmt or not report_glob:
                continue
            if stack_id and stack_id not in affected_stack_ids:
                affected_stack_ids.append(stack_id)
            if fmt not in REPORT_FORMATS:
                errors.append(
                    f"stack {stack_id!r} has unsupported test.report_format {fmt!r}"
                )
                continue
            stack_root = str(stack.get("root") or "")
            matches = resolve_stack_report_files(root, stack_root, report_glob)
            if not matches:
                errors.append(
                    f"stack {stack_id!r} report_glob matched no files ({fmt}): "
                    f"{report_glob.replace(chr(92), '/')}"
                )
                continue
            for path in matches:
                key = (fmt, path.as_posix())
                if key not in seen_file_keys:
                    seen_file_keys.add(key)
                    discovered_files.append((fmt, path))

    # 2. Stage 09 independent identity + freshness checks
    verifier_identity = (args.identity or "").strip()
    builder_identity = (args.builder_identity or "").strip()
    if args.independent:
        if not verifier_identity or not builder_identity:
            errors.append(
                "--independent requires non-empty --identity and --builder-identity"
            )
        elif verifier_identity.casefold() == builder_identity.casefold():
            errors.append(
                "--independent requires distinct --identity and --builder-identity"
            )

        if not explicit_specs:
            stage08_path = evidence_dir / "test-execution-check.json"
            if stage08_path.is_file():
                try:
                    stage08_doc = json.loads(stage08_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    stage08_doc = None
                if isinstance(stage08_doc, dict):
                    stage08_gen = stage08_doc.get("generated_at")
                    stage08_ts = parse_iso8601_utc(str(stage08_gen or ""))
                    if stage08_ts is not None:
                        for _fmt, rpath in discovered_files:
                            try:
                                mtime = rpath.stat().st_mtime
                            except OSError as exc:
                                errors.append(
                                    f"cannot stat report file {to_posix_rel(rpath, root)}: {exc}"
                                )
                                continue
                            if mtime <= stage08_ts:
                                errors.append(
                                    f"stale report file in --independent mode: "
                                    f"{to_posix_rel(rpath, root)} "
                                    f"(mtime {mtime:.3f} <= Stage 08 generated_at {stage08_gen})"
                                )

    # 3. Parse discovered report files
    report_summaries: list[dict] = []
    seen_pass: set[str] = set()
    seen_fail: set[str] = set()
    passed_formats: dict[str, set[str]] = {}
    total_executed = 0

    for fmt, rpath in discovered_files:
        rel = to_posix_rel(rpath, root)
        try:
            size = rpath.stat().st_size
        except OSError as exc:
            errors.append(f"cannot read report file {rel}: {exc}")
            continue
        if size == 0:
            errors.append(f"empty report file ({fmt}): {rel}")
            continue
        parser_fn = PARSERS[fmt]
        try:
            outcomes, executed, passed, failed = parser_fn(rpath)
        except ValueError as exc:
            errors.append(f"failed to parse {fmt} report {rel}: {exc}")
            continue

        total_executed += executed
        report_summaries.append({
            "format": fmt,
            "path": rel,
            "executed": executed,
            "passed": passed,
            "failed": failed,
        })
        if failed > 0:
            errors.append(
                f"report {rel} ({fmt}) recorded {failed} failing test case(s)"
            )
        for tids, status in outcomes:
            for tid in tids:
                if status == "PASS":
                    seen_pass.add(tid)
                    passed_formats.setdefault(tid, set()).add(fmt)
                elif status == "FAIL":
                    seen_fail.add(tid)

    passed_test_ids = sorted(seen_pass - seen_fail)
    passed_set = set(passed_test_ids)
    failed_set = set(seen_fail)

    # 4. Reconcile against design/test-cases.csv
    csv_path = root / "openspec" / "changes" / change_id / "design" / "test-cases.csv"
    manual_cases: list[str] = []
    na_cases: list[str] = []
    missing_test_ids: list[str] = []
    level_mismatch_test_ids: list[str] = []
    ac_map: dict[str, set[str]] = {}
    automated_count = 0

    if not csv_path.is_file():
        errors.append(
            f"missing test-case matrix: openspec/changes/{change_id}/design/test-cases.csv"
        )
    else:
        try:
            with csv_path.open(newline="", encoding="utf-8-sig") as handle:
                reader = csv.DictReader(handle)
                rows = list(reader)
        except OSError as exc:
            errors.append(f"cannot read test-cases.csv: {exc}")
            rows = []

        if not rows:
            errors.append("test-cases.csv has no test cases")

        for line_num, row in enumerate(rows, start=2):
            raw_tid = (row.get("test_id") or "").strip()
            tid = normalize_single_test_id(raw_tid)
            if not tid:
                errors.append(f"test-cases.csv line {line_num}: invalid test_id {raw_tid!r}")
                continue

            status = (row.get("status") or "").strip().lower()
            level = (row.get("level") or "").strip().lower()
            automation = (row.get("automation") or "").strip()
            manual_reason = (row.get("manual_reason") or "").strip()
            notes = (row.get("notes") or "").strip()

            if status == "n/a":
                if not notes or notes.upper() == "N/A":
                    errors.append(
                        f"test-cases.csv line {line_num}: n/a case {tid} requires non-empty notes"
                    )
                else:
                    na_cases.append(tid)
                continue

            if level == "manual" or automation.lower().startswith("manual"):
                if not manual_reason or manual_reason.upper() == "N/A":
                    errors.append(
                        f"test-cases.csv line {line_num}: manual case {tid} requires non-empty manual_reason (not N/A)"
                    )
                else:
                    manual_cases.append(tid)
                continue

            automated_count += 1
            fakes_env = (row.get("fakes_env") or "").strip()
            journey_e2e = is_journey_or_e2e_level(level)
            if journey_e2e and FORBIDDEN_JOURNEY_MOCK_RE.search(fakes_env):
                errors.append(
                    f"test-cases.csv line {line_num}: {tid} (level={level!r}) forbids "
                    f"request-layer mocking in fakes_env ({fakes_env!r}); use real backend "
                    f"or network-boundary interception (MSW/Playwright)"
                )
            if tid in failed_set:
                pass  # already captured in failed_test_ids
            elif tid not in passed_set:
                missing_test_ids.append(tid)
            else:
                tid_formats = passed_formats.get(tid, set())
                if journey_e2e and not (tid_formats & set(JOURNEY_E2E_REPORT_FORMATS)):
                    level_mismatch_test_ids.append(tid)
                    errors.append(
                        f"test-cases.csv line {line_num}: {tid} has level={level!r} "
                        f"which requires a real E2E/integration report "
                        f"({', '.join(JOURNEY_E2E_REPORT_FORMATS)}), "
                        f"but only passed in {', '.join(sorted(tid_formats))}"
                    )
                    continue
                for ac_id in AC_ID_RE.findall(row.get("ac_ids") or ""):
                    ac_map.setdefault(ac_id, set()).add(tid)

    all_manual_or_na = automated_count == 0 and (len(manual_cases) + len(na_cases) > 0)
    if total_executed == 0 and not all_manual_or_na:
        errors.append("0 total executed test cases across all reports")

    failed_test_ids = sorted(failed_set)
    missing_test_ids = sorted(set(missing_test_ids))
    level_mismatch_test_ids = sorted(set(level_mismatch_test_ids))
    manual_cases = sorted(set(manual_cases))
    na_cases = sorted(set(na_cases))
    ac_to_passed_tests = {
        ac_id: sorted(tids) for ac_id, tids in sorted(ac_map.items())
    }

    verdict = (
        "PASS"
        if (
            not errors
            and not missing_test_ids
            and not failed_test_ids
            and not level_mismatch_test_ids
            and (total_executed > 0 or all_manual_or_na)
        )
        else "FAIL"
    )

    payload = {
        "schema_version": "1.0",
        "change_id": change_id,
        "tool": "scripts/check-test-execution.py",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z"),
        "independent": bool(args.independent),
        "verifier_identity": verifier_identity,
        "builder_identity": builder_identity,
        "affected_stacks": affected_stack_ids,
        "reports": report_summaries,
        "passed_test_ids": passed_test_ids,
        "missing_test_ids": missing_test_ids,
        "failed_test_ids": failed_test_ids,
        "level_mismatch_test_ids": level_mismatch_test_ids,
        "manual_cases": manual_cases,
        "na_cases": na_cases,
        "ac_to_passed_tests": ac_to_passed_tests,
        "errors": errors,
        "verdict": verdict,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    if verdict == "PASS":
        print(
            f"PASS: {change_id} — {len(passed_test_ids)} passed, "
            f"{len(manual_cases)} manual, {len(na_cases)} n/a "
            f"({to_posix_rel(out_path, root)})"
        )
        return 0

    for err in errors:
        print(f"ERROR: {err}", file=sys.stderr)
    if missing_test_ids:
        print(f"ERROR: missing TEST IDs: {', '.join(missing_test_ids)}", file=sys.stderr)
    if failed_test_ids:
        print(f"ERROR: failed TEST IDs: {', '.join(failed_test_ids)}", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
