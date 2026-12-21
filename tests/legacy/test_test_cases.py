#!/usr/bin/env python3
"""Unit tests for CRUD round-trip coverage checks in scripts/check-test-cases.py."""
from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import digoo_workflow

SCRIPT = (Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-test-cases.py")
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
    post:
      operationId: saveGroup
      requestBody:
        required: true
        content:
          application/json:
            schema:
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
      responses:
        '200':
          description: ok
"""

HEADER = (
    "test_id,level,ac_ids,page_ids,block_ids,api_ids,io_ids,preconditions,data,"
    "steps,expected,failure_injection,fakes_env,manual_reason,automation,status,notes\n"
)


def write_fixture(root: Path, test_row: str) -> None:
    cdir = root / "openspec" / "changes" / CHANGE
    (cdir / "api").mkdir(parents=True, exist_ok=True)
    (cdir / "design").mkdir(parents=True, exist_ok=True)
    (cdir / "api" / "openapi.yaml").write_text(OPENAPI, encoding="utf-8")
    (cdir / "design" / "user-stories.md").write_text("AC-001\n", encoding="utf-8")
    (cdir / "design" / "test-cases.csv").write_text(HEADER + test_row, encoding="utf-8")
    (cdir / "traceability.csv").write_text("source_id,target_id\nAC-001,TEST-001\n", encoding="utf-8")


class TestCasesRoundTripTests(unittest.TestCase):
    def test_warns_and_fails_strict_when_crud_roundtrip_missing(self):
        row = (
            "TEST-001,integration,AC-001,N/A,N/A,listGroups;saveGroup,N/A,"
            "已登录,小组A,新建小组并绑定成员,返回成功,无,无,N/A,自动化,planned,\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_fixture(root, row)
            res = subprocess.run(
                [sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root), "--strict"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("CRUD round-trip coverage", res.stdout)
            self.assertIn("saveGroup", res.stdout)

    def test_passes_strict_when_edit_reload_roundtrip_covered(self):
        row = (
            "TEST-001,integration,AC-001,N/A,N/A,listGroups;saveGroup,N/A,"
            "已登录,小组A,编辑小组名称/类型/说明并保存后再次查询列表,保存成功且重新读取后各字段回显一致,"
            "无,无,N/A,自动化,planned,\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            write_fixture(root, row)
            res = subprocess.run(
                [sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root), "--strict"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
