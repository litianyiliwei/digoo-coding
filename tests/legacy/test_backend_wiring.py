#!/usr/bin/env python3
"""Unit tests for scripts/check-backend-wiring.py."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import digoo_workflow

SCRIPT = (Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-backend-wiring.py")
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
            fields = sorted(
                f["field"] for f in report["findings"] if f["kind"] == "hardcoded_response_field"
            )
            self.assertEqual(fields, ["memo", "type"])
            self.assertEqual(report["summary"]["untyped_map_responses"], 1)

    def test_passes_when_fields_read_from_domain_object_via_typed_dto(self):
        good_java = """package demo;
public class GroupService {
    private GroupView groupView(GroupDO g) {
        GroupView view = new GroupView();
        view.setId(g.id());
        view.setName(g.name());
        view.setType(g.type());
        view.setMemo(g.memo());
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

    def test_flags_prefixed_map_put_map_of_entry_and_dto_setters(self):
        bad_java = """package demo;
import java.util.*;
public class GroupService {
    private Map<String, Object> build(Group g) {
        Map<String, Object> groupView = new LinkedHashMap<>();
        groupView.put("type", "PROJECT");
        Map<String, Object> inline = Map.of("memo", "");
        Map.Entry<String, Object> entry = Map.entry("name", "DEMO");
        GroupView respDto = new GroupView();
        respDto.setMemo("");
        return groupView;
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
            self.assertIn("REMEDIATION:", res.stdout)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/backend-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "FAIL")
            self.assertIn("guidance", report)
            patterns = sorted(
                f["pattern"] for f in report["findings"] if f["kind"] == "hardcoded_response_field"
            )
            self.assertEqual(patterns, ["dto_setter", "map_entry", "map_of", "map_put"])

    def test_flags_python_subscript_and_ignores_python_comments_and_entity_setters(self):
        py_code = """def build_group_view(group):
    # view["type"] = "COMMENTED_OUT"
    view = {}
    view["memo"] = ""
    return view
"""
        java_entity = """package demo;
public class GroupCreator {
    public Group create(String name) {
        Group entity = new Group();
        entity.setType("PROJECT");
        entity.setMemo(name != null ? name : "");
        return entity;
    }
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_repo(root, java_entity)
            py_dir = root / "backend/src/demo"
            py_dir.mkdir(parents=True, exist_ok=True)
            (py_dir / "group_view.py").write_text(py_code, encoding="utf-8")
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
            self.assertEqual(len(report["findings"]), 1)
            self.assertEqual(report["findings"][0]["field"], "memo")
            self.assertEqual(report["findings"][0]["pattern"], "map_subscript")

    def test_auto_discovers_list_format_quality_gates_backend_stack(self):
        bad_java = """package demo;
import java.util.*;
public class GroupService {
    private Map<String, Object> groupView(Group g) {
        Map<String, Object> view = new LinkedHashMap<>();
        view.put("type", "PROJECT");
        return view;
    }
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api_dir = root / f"openspec/changes/{CHANGE}/api"
            api_dir.mkdir(parents=True, exist_ok=True)
            (api_dir / "openapi.yaml").write_text(OPENAPI, encoding="utf-8")

            svc_dir = root / "custom-svc/src/main/java/demo"
            svc_dir.mkdir(parents=True, exist_ok=True)
            (svc_dir / "GroupService.java").write_text(bad_java, encoding="utf-8")

            gates_dir = root / "docs/architecture"
            gates_dir.mkdir(parents=True, exist_ok=True)
            (gates_dir / "quality-gates.json").write_text(
                json.dumps({
                    "stacks": [
                        {"id": "frontend-web", "language": "typescript", "platform": "web", "root": "web"},
                        {"id": "core-java", "language": "java", "platform": "backend", "root": "custom-svc"},
                    ]
                }),
                encoding="utf-8",
            )
            res = subprocess.run(
                [sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/backend-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["source_roots"], ["custom-svc"])
            self.assertEqual([f["field"] for f in report["findings"]], ["type"])

    def test_independent_mode_requires_distinct_identities_and_writes_independent_report(self):
        good_java = """package demo;
public class GroupService {
    private GroupView groupView(GroupDO g) {
        return GroupView.builder()
            .id(g.id())
            .name(g.name())
            .type(g.type())
            .memo(g.memo())
            .build();
    }
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_repo(root, good_java)
            same = subprocess.run(
                [
                    sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root),
                    "--src-root", "backend/src", "--independent",
                    "--identity", "agent-a", "--builder-identity", "agent-a",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(same.returncode, 2)

            ok = subprocess.run(
                [
                    sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root),
                    "--src-root", "backend/src", "--independent",
                    "--identity", "verifier-b", "--builder-identity", "builder-a",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
            ind_path = root / f"openspec/changes/{CHANGE}/design/evidence/independent-backend-wiring-check.json"
            self.assertTrue(ind_path.is_file())
            report = json.loads(ind_path.read_text(encoding="utf-8"))
            self.assertTrue(report["independent"])
            self.assertEqual(report["identity"], "verifier-b")
            self.assertEqual(report["builder_identity"], "builder-a")
            self.assertEqual(report["verdict"], "PASS")

    def test_flags_dto_builder_literals_untyped_map_response_and_entity_exposure(self):
        bad_java = """package demo;
import java.util.*;
public class GroupController {
    private GroupView buildStub(GroupDO g) {
        return GroupView.builder()
            .id(g.id())
            .type("PROJECT")
            .memo("")
            .build();
    }

    private Map<String, Object> rawView(GroupDO g) {
        Map<String, Object> view = new LinkedHashMap<>();
        view.put("id", g.id());
        view.put("name", g.name());
        view.put("type", g.type());
        return view;
    }

    @PostMapping("/groups")
    public CommonResult<GroupEntity> create(@RequestBody @Valid GroupDO req) {
        return null;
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
            self.assertEqual(report["summary"]["hardcoded_response_fields"], 2)
            self.assertEqual(report["summary"]["untyped_map_responses"], 1)
            self.assertEqual(report["summary"]["entity_in_api_contracts"], 2)
            builder_fields = sorted(
                f["field"] for f in report["findings"] if f.get("pattern") == "dto_builder"
            )
            self.assertEqual(builder_fields, ["memo", "type"])

    def test_wiring_constant_waiver_comment_allows_explicit_domain_default_only(self):
        waived_java = """package demo;
public class GroupService {
    private GroupView buildView(GroupDO g) {
        return GroupView.builder()
            .id(g.id())
            .name(g.name())
            // @wiring-constant: default group kind per BR-004
            .type("PROJECT")
            .memo("default-note") // @wiring-constant: initial empty-note fallback
            .build();
    }
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_repo(root, waived_java)
            res = subprocess.run(
                [sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root), "--src-root", "backend/src"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

            # Empty/placeholder waiver reason must NOT waive!
            bad_waiver = waived_java.replace("default group kind per BR-004", "TODO")
            (root / "backend/src/main/java/demo/GroupService.java").write_text(bad_waiver, encoding="utf-8")
            res_bad = subprocess.run(
                [sys.executable, str(SCRIPT), "--change", CHANGE, "--root", str(root), "--src-root", "backend/src"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res_bad.returncode, 1, res_bad.stdout + res_bad.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
