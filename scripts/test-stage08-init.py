#!/usr/bin/env python3
"""Regression tests for scripts/stage08-init.py and code-context.py --stack / lite filtering."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
CHANGE = "demo-s08"


class Stage08InitAndContextTests(unittest.TestCase):
    def _setup_project(self, base: Path, *, profile: str = "lite", strategy: str = "footprint") -> None:
        (base / "docs" / "architecture").mkdir(parents=True, exist_ok=True)
        (base / "docs" / "architecture" / "baseline-manifest.json").write_text(
            json.dumps({"schema_version": "1.0", "governance_profile": profile}),
            encoding="utf-8",
        )
        (base / "docs" / "architecture" / "code-layout.json").write_text(
            json.dumps({"version": 1, "strategy": strategy, "roots": {"frontend": "web/", "backend": "server/"}}),
            encoding="utf-8",
        )
        (base / "docs" / "architecture" / "quality-gates.json").write_text(
            json.dumps({
                "schema_version": "1.1", "project": "demo", "status": "APPROVED",
                "policy": {"blocking_severities": ["error"], "require_clean_exit": True},
                "stacks": [
                    {"id": "backend", "language": "java", "root": "server", "tools": []},
                    {"id": "web", "platform": "web", "language": "typescript", "root": "web", "tools": []},
                ],
            }),
            encoding="utf-8",
        )
        (base / "docs" / "product").mkdir(parents=True, exist_ok=True)
        (base / "docs" / "product" / "capabilities.csv").write_text("capability_slug\n", encoding="utf-8")
        (base / "docs" / "product" / "modules.csv").write_text("module_slug\n", encoding="utf-8")

        change_dir = base / "openspec" / "changes" / CHANGE
        (change_dir / "api").mkdir(parents=True, exist_ok=True)
        (change_dir / "design").mkdir(parents=True, exist_ok=True)
        (change_dir / "tasks.md").write_text("- [ ] T1 backend\n- [ ] T2 frontend\n- [x] T0 setup\n", encoding="utf-8")
        (change_dir / "design.md").write_text(
            "## Design Decisions\n### Implementation Slice\n"
            "- Owned paths: server/src/order/**; web/src/order/**\n"
            "- Integration paths:\n  - web/src/router.ts — register route; task T2\n",
            encoding="utf-8",
        )
        (change_dir / "api" / "openapi.yaml").write_text(
            "openapi: 3.0.0\npaths:\n  /orders:\n    get:\n      operationId: listOrders\n",
            encoding="utf-8",
        )
        (change_dir / "design" / "ui-actions.csv").write_text(
            "page_id,element_id,element_type,action_type,route,operation_id,handler\n"
            "PAGE-001,E1,button,api,,listOrders,loadOrders\n",
            encoding="utf-8",
        )
        (change_dir / "design" / "api-io-mapping.csv").write_text("operation_id,io_ids\n", encoding="utf-8")
        (change_dir / "design" / "test-cases.csv").write_text(
            "test_id,level,automation,status\nTEST-001,integration,auto,planned\nTEST-002,manual,manual,planned\n",
            encoding="utf-8",
        )
        (base / "server" / "src" / "order").mkdir(parents=True, exist_ok=True)
        (base / "server" / "src" / "order" / "OrderService.java").write_text("class OrderService {}\n", encoding="utf-8")
        (base / "web" / "src" / "order").mkdir(parents=True, exist_ok=True)
        (base / "web" / "src" / "order" / "OrderPage.vue").write_text("<template/>\n", encoding="utf-8")

    def test_work_card_is_compact_and_accurate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._setup_project(base)
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "stage08-init.py"), CHANGE, "--skip-entry-checks", "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertLess(len(r.stdout), 1500, "Work card should stay compact (<1500 chars)")
            self.assertIn("Profile: `lite`", r.stdout)
            self.assertIn("tasks `2` open / `1` done", r.stdout)
            self.assertIn("OpenAPI ops `1`", r.stdout)
            self.assertIn("UI `1` controls across `1` page(s)", r.stdout)
            self.assertIn("Tests `1` auto / `1` manual", r.stdout)
            self.assertIn("Context split hint", r.stdout)
            self.assertIn("stack-java.md", r.stdout)
            self.assertIn("stack-vue.md", r.stdout)
            self.assertNotIn("stack-uniapp.md", r.stdout)

    def test_code_context_lite_and_stack_filter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            self._setup_project(base, profile="lite", strategy="footprint")
            subprocess.run(["git", "init", "-q"], cwd=base, check=True)
            r = subprocess.run(
                [sys.executable, str(SCRIPTS / "code-context.py"), CHANGE, "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            manifest = json.loads(
                (base / "openspec" / "changes" / CHANGE / "design" / "context-manifest.json").read_text(encoding="utf-8")
            )
            paths = {item["path"] for item in manifest["read_set"]}
            self.assertNotIn(f"openspec/changes/{CHANGE}/design/api-io-mapping.csv", paths)
            self.assertNotIn("docs/product/capabilities.csv", paths)
            self.assertIn("web/src/order/OrderPage.vue", paths)
            self.assertIn("server/src/order/OrderService.java", paths)

            r_stack = subprocess.run(
                [sys.executable, str(SCRIPTS / "code-context.py"), CHANGE, "--stack", "web", "--root", str(base)],
                capture_output=True, text=True,
            )
            self.assertEqual(r_stack.returncode, 0, r_stack.stdout + r_stack.stderr)
            self.assertIn("web/src/order/OrderPage.vue", r_stack.stdout)
            self.assertNotIn("server/src/order/OrderService.java", r_stack.stdout)


if __name__ == "__main__":
    unittest.main()
