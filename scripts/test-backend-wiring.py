#!/usr/bin/env python3
"""Unit tests for scripts/check-backend-wiring.py."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("check-backend-wiring.py")
CHANGE = "demo-change"

OPENAPI = """openapi: 3.1.0
info:
  title: Demo
  version: 1.0.0
paths:
  /admin-api/system/groups:
    get:
      operationId: listGroups
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  code:
                    type: integer
                  data:
                    type: array
                    items:
                      type: object
                      properties:
                        id:
                          type: integer
                        name:
                          type: string
                        type:
                          type: string
                        memo:
                          type: string
"""


def setup_repo(root: Path, java_code: str, *, openapi: str = OPENAPI) -> None:
    api_dir = root / f"openspec/changes/{CHANGE}/api"
    api_dir.mkdir(parents=True, exist_ok=True)
    (api_dir / "openapi.yaml").write_text(openapi, encoding="utf-8")

    svc_dir = root / "backend/src/main/java/demo"
    svc_dir.mkdir(parents=True, exist_ok=True)
    (svc_dir / "GroupService.java").write_text(java_code, encoding="utf-8")


class BackendWiringTests(unittest.TestCase):
    def test_flags_hardcoded_response_literals(self):
        bad_java = """package demo;
import java.util.*;
public class GroupService {
    private Map<String, Object> groupView(Group g) {
        Map<String, Object> view = new LinkedHashMap<>();
        view.put("id", g.id());
        view.put("name", g.name());
        view.put("type", "PROJECT");
        view.put("memo", "");
        return view;
    }
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_repo(root, bad_java)
            res = subprocess.run(
                [sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root), "--src-root", "backend/src"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/backend-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "FAIL")
            fields = sorted(f["field"] for f in report["findings"])
            self.assertEqual(fields, ["memo", "type"])

    def test_passes_when_fields_read_from_domain_object(self):
        good_java = """package demo;
import java.util.*;
public class GroupService {
    private Map<String, Object> groupView(Group g) {
        Map<String, Object> view = new LinkedHashMap<>();
        view.put("id", g.id());
        view.put("name", g.name());
        view.put("type", g.type());
        view.put("memo", g.memo());
        return view;
    }
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_repo(root, good_java)
            res = subprocess.run(
                [sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root), "--src-root", "backend/src"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/backend-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "PASS")
            self.assertEqual(report["findings"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
