#!/usr/bin/env python3
"""Regression tests for the Stage 08/09 UI wiring gate (scripts/check-ui-wiring.py)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
import digoo_workflow

CHECKER = (Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-ui-wiring.py")
CHANGE = "demo-change"

ACTIONS_HEADER = (
    "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
    "route,route_params,operation_id,handler,test_id,confirmation,approver,"
    "confirmed_at,notes\n"
)

AUDIT_APPROVED = """# Figma Design Contract

- Design source status: APPROVED
- Design source selection: Figma MCP AI automatic design
"""

AUDIT_NA = """# Figma Design Contract

- Design source status: N/A
- Reason for no UI: backend-only Change
"""

QUALITY_GATES_WEB = {
    "schema_version": "1.1",
    "project": "demo",
    "status": "APPROVED",
    "policy": {
        "blocking_severities": ["error"],
        "require_clean_exit": True,
        "waiver_file": "openspec/changes/{change_id}/design/static-waivers.json",
        "waiver": {"allowed": True, "requires_approver": True, "max_days": 30},
        "allow_network_install": False,
    },
    "stacks": [
        {
            "id": "web",
            "language": "typescript",
            "platform": "web",
            "root": "web",
            "tools": [
                {
                    "id": "eslint",
                    "mode": "blocking",
                    "command": "npm run lint",
                    "configs": ["eslint.config.js"],
                }
            ],
            "ui_wiring": {
                "source_roots": ["web/src"],
                "exclude_globs": ["web/src/generated/**"],
                "api_module_globs": ["web/src/api/**"],
            },
        }
    ],
}


def run_checker(
    root: Path,
    *extra_args: str,
) -> subprocess.CompletedProcess:
    command = [
        sys.executable,
        str(CHECKER),
        "--change",
        CHANGE,
        "--root",
        str(root),
        *extra_args,
    ]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8")


def setup_change(
    root: Path,
    *,
    actions: str | None = None,
    audit: str | None = AUDIT_APPROVED,
    quality_gates: dict | None = None,
    files: dict[str, str] | None = None,
    waivers: dict | None = None,
) -> Path:
    change_dir = root / "openspec" / "changes" / CHANGE
    design_dir = change_dir / "design"
    design_dir.mkdir(parents=True, exist_ok=True)
    if audit is not None:
        (design_dir / "figma-audit.md").write_text(audit, encoding="utf-8")
    if actions is not None:
        (design_dir / "ui-actions.csv").write_text(actions, encoding="utf-8")
    if waivers is not None:
        (design_dir / "ui-wiring-waivers.json").write_text(
            json.dumps(waivers, indent=2), encoding="utf-8"
        )
    if quality_gates is not None:
        qg_path = root / "docs" / "architecture" / "quality-gates.json"
        qg_path.parent.mkdir(parents=True, exist_ok=True)
        qg_path.write_text(json.dumps(quality_gates, indent=2), encoding="utf-8")
    if files:
        for rel, content in files.items():
            target = root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
    return change_dir


class UiWiringTests(unittest.TestCase):
    def test_na_when_no_ui_declared(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(root, actions=None, audit=AUDIT_NA)
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("N/A", result.stdout)

    def test_passes_real_wired_vue_page_and_void_delete_mutation(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,查询,click,api,,,role.listRoles,"
            "loadRoles,TEST-001,N/A,,,加载角色列表\n"
            "PAGE-001,PAGE-001-E02,1:2,button,删除,click,api,,,role.deleteRole,"
            "handleDelete,TEST-002,N/A,,,删除角色\n"
            "PAGE-001,PAGE-001-E03,1:3,link,详情,click,navigate,/roles/:id,id,,"
            "goDetail,TEST-003,N/A,,,跳转详情页\n"
            "PAGE-001,PAGE-001-E04,1:4,button,展开,click,local-ui,,,,"
            "toggleFilter,TEST-004,N/A,,,展开或收起筛选面板\n"
        )
        api_ts = """export async function listRoles(params: any) {
  return fetch('/api/roles');
}
export async function deleteRole(id: string) {
  return fetch(`/api/roles/${id}`, { method: 'DELETE' });
}
"""
        vue_page = """<template>
  <el-form :model="query">
    <el-input v-model="query.keyword" />
    <el-button @click="loadRoles">查询</el-button>
    <el-button @click="toggleFilter">展开</el-button>
    <div v-for="row in roles" :key="row.id">
      <el-button @click="handleDelete(row.id)">删除</el-button>
      <el-button @click="goDetail(row.id)">详情</el-button>
    </div>
  </el-form>
</template>
<script setup lang="ts">
import { ref } from 'vue';
import { useRouter } from 'vue-router';
import { listRoles, deleteRole } from '../api/role';

const router = useRouter();
const roles = ref([]);
const filterOpen = ref(false);
const query = ref({ keyword: '' });

async function loadRoles() {
  const res = await listRoles(query.value);
  roles.value = res.data;
}

async function handleDelete(id: string) {
  await deleteRole(id);
  await loadRoles();
}

function goDetail(id: string) {
  router.push(`/roles/${id}`);
}

function toggleFilter() {
  filterOpen.value = !filterOpen.value;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/role.ts": api_ts,
                    "web/src/views/RoleList.vue": vue_page,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

            report_path = (
                root
                / "openspec"
                / "changes"
                / CHANGE
                / "design"
                / "evidence"
                / "ui-wiring-check.json"
            )
            self.assertTrue(report_path.is_file(), "default Stage 08 report not written")
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["schema_version"], "1.0")
            self.assertEqual(report["change_id"], CHANGE)
            self.assertEqual(report["tool"], "scripts/check-ui-wiring.py")
            self.assertFalse(report["independent"])
            self.assertEqual(report["verdict"], "PASS")
            self.assertEqual(report["summary"]["total_actions"], 4)
            self.assertEqual(report["summary"]["api_actions"], 2)
            self.assertEqual(report["summary"]["navigate_actions"], 1)
            self.assertEqual(report["summary"]["local_actions"], 1)
            self.assertEqual(report["summary"]["passed"], 4)
            self.assertEqual(report["summary"]["failed"], 0)
            self.assertEqual(report["summary"]["anti_patterns"], 0)
            self.assertEqual(report["summary"]["waived"], 0)
            self.assertEqual(report["scanned_files"], 2)

    def test_fails_discarded_query_api_return_value(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,查询,click,api,,,role.listRoles,"
            "loadRoles,TEST-001,N/A,,,加载角色列表\n"
        )
        vue_page = """<template>
  <el-button @click="loadRoles">查询</el-button>
</template>
<script setup lang="ts">
import { listRoles } from '../api/role';

async function loadRoles() {
  await listRoles();
}
</script>
"""
        api_ts = "export async function listRoles() { return []; }\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/role.ts": api_ts,
                    "web/src/views/RoleList.vue": vue_page,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report_path = (
                root
                / "openspec/changes"
                / CHANGE
                / "design/evidence/ui-wiring-check.json"
            )
            report = json.loads(report_path.read_text(encoding="utf-8"))
            self.assertEqual(report["verdict"], "FAIL")
            self.assertGreaterEqual(report["summary"]["failed"], 1)
            self.assertTrue(
                any("return" in json.dumps(f).lower() or "discard" in json.dumps(f).lower()
                    for f in report["failures"]),
                f"Expected discarded return value failure, got: {report['failures']}",
            )

    def test_fails_commented_out_api_call_and_figma_code_only(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,查询,click,api,,,role.listRoles,"
            "loadRoles,TEST-001,N/A,,,加载角色列表\n"
        )
        figma_code = """<template>
  <el-button @click="loadRoles">查询</el-button>
</template>
<script setup>
async function loadRoles() {
  const res = await listRoles();
  return res;
}
</script>
"""
        commented_vue = """<template>
  <!-- <el-button @click="loadRoles">查询</el-button> -->
  <el-button @click="loadRoles">查询</el-button>
</template>
<script setup lang="ts">
async function loadRoles() {
  // const res = await listRoles();
  /* const data = await listRoles(); */
  const x = 1;
}
</script>
"""
        # Case A: only figma-code exists (no real source files) -> scanned_files == 0 -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                files={
                    f"openspec/changes/{CHANGE}/design/figma-code/PAGE-001.vue": figma_code,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "FAIL")
            self.assertEqual(report["scanned_files"], 0)

        # Case B: real source file only has commented-out call -> FAIL
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    f"openspec/changes/{CHANGE}/design/figma-code/PAGE-001.vue": figma_code,
                    "web/src/views/RoleList.vue": commented_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "FAIL")
            self.assertGreaterEqual(report["summary"]["failed"], 1)

    def test_fails_empty_handler_toast_stub_and_unbound_form(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,重置,click,local-ui,,,,"
            "handleReset,TEST-001,N/A,,,重置\n"
            "PAGE-001,PAGE-001-E02,1:2,button,导出,click,local-ui,,,,"
            "handleExport,TEST-002,N/A,,,导出\n"
            "PAGE-001,PAGE-001-E03,1:3,form,提交表单,submit,local-ui,,,,"
            "handleSubmit,TEST-003,N/A,,,表单提交\n"
        )
        bad_vue = """<template>
  <el-form>
    <el-input placeholder="名称" />
    <el-button @click="() => {}">空按钮</el-button>
    <el-button @click="handleReset">重置</el-button>
    <el-button @click="handleExport">导出</el-button>
    <el-button @click="handleSubmit">提交</el-button>
  </el-form>
</template>
<script setup lang="ts">
function handleReset() {
  console.log('clicked');
}

function handleExport() {
  ElMessage.info('功能开发中，敬请期待');
}

function handleSubmit() {
  state.submitted = true;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/BadPage.vue": bad_vue},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "FAIL")
            kinds = {item.get("kind") for item in report["anti_patterns"]}
            self.assertIn("empty_handler", kinds, f"Expected empty_handler in {report['anti_patterns']}")
            self.assertIn("placeholder_toast_stub", kinds, f"Expected placeholder_toast_stub in {report['anti_patterns']}")
            self.assertIn("unbound_form", kinds, f"Expected unbound_form in {report['anti_patterns']}")

    def test_independent_mode_requires_distinct_identities(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,展开,click,local-ui,,,,"
            "toggleFilter,TEST-001,N/A,,,展开筛选\n"
        )
        vue_page = """<template>
  <el-button @click="toggleFilter">展开</el-button>
</template>
<script setup lang="ts">
const open = ref(false);
function toggleFilter() {
  open.value = !open.value;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/Page.vue": vue_page},
            )
            # Missing identities -> exit 2 (or non-zero)
            res_missing = run_checker(root, "--independent")
            self.assertNotEqual(res_missing.returncode, 0)

            # Identical identities (case-insensitive with whitespace) -> exit 2 (or non-zero)
            res_same = run_checker(
                root,
                "--independent",
                "--identity",
                " Agent-A ",
                "--builder-identity",
                "agent-a",
            )
            self.assertNotEqual(res_same.returncode, 0)

            # Distinct identities -> PASS and writes independent-ui-wiring-check.json
            res_ok = run_checker(
                root,
                "--independent",
                "--identity",
                "verifier-agent",
                "--builder-identity",
                "builder-agent",
            )
            self.assertEqual(res_ok.returncode, 0, res_ok.stdout + res_ok.stderr)
            ind_path = (
                root
                / f"openspec/changes/{CHANGE}/design/evidence/independent-ui-wiring-check.json"
            )
            self.assertTrue(ind_path.is_file(), "Stage 09 independent report not written")
            report = json.loads(ind_path.read_text(encoding="utf-8"))
            self.assertTrue(report["independent"])
            self.assertEqual(report["verifier_identity"], "verifier-agent")
            self.assertEqual(report["builder_identity"], "builder-agent")
            self.assertEqual(report["verdict"], "PASS")

    def test_waiver_allows_approved_dynamic_action(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,动态菜单,click,navigate,/dynamic/:slug,slug,,"
            "goDynamic,TEST-001,N/A,,,动态路由跳转\n"
        )
        vue_page = """<template>
  <el-button @click="goDynamic(item)">动态菜单</el-button>
</template>
<script setup lang="ts">
function goDynamic(item: any) {
  router.push(item.computedPath);
}
</script>
"""
        future_date = (date.today() + timedelta(days=14)).isoformat()
        valid_waivers = {
            "waivers": [
                {
                    "id": "UIW-001",
                    "page_id": "PAGE-001",
                    "element_id": "PAGE-001-E01",
                    "reason": "Route is resolved dynamically from backend menu config",
                    "approved_by": "tech-lead",
                    "expires_at": future_date,
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/DynamicMenu.vue": vue_page},
                waivers=valid_waivers,
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "PASS")
            self.assertEqual(report["summary"]["failed"], 0)
            self.assertEqual(report["summary"]["waived"], 1)
            self.assertEqual(len(report["waivers_applied"]), 1)
            self.assertEqual(report["waivers_applied"][0]["waiver_id"], "UIW-001")

        # Expired waiver must NOT waive the failure
        expired_date = (date.today() - timedelta(days=1)).isoformat()
        expired_waivers = {
            "waivers": [
                {
                    "id": "UIW-002",
                    "page_id": "PAGE-001",
                    "element_id": "PAGE-001-E01",
                    "reason": "Expired waiver",
                    "approved_by": "tech-lead",
                    "expires_at": expired_date,
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/DynamicMenu.vue": vue_page},
                waivers=expired_waivers,
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

        # Invalid calendar date (e.g. 2099-99-99) must be rejected
        bad_date_waivers = {
            "waivers": [
                {
                    "id": "UIW-003",
                    "page_id": "PAGE-001",
                    "element_id": "PAGE-001-E01",
                    "reason": "Bogus calendar date",
                    "approved_by": "tech-lead",
                    "expires_at": "2099-99-99",
                }
            ]
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/DynamicMenu.vue": vue_page},
                waivers=bad_date_waivers,
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertTrue(
                any(
                    f.get("kind") == "invalid_waiver" and "2099-99-99" in f.get("message", "")
                    for f in report["failures"]
                ),
                f"Expected invalid calendar date failure, got: {report['failures']}",
            )

    def test_concise_arrow_handlers_without_braces_are_indexed(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,link,详情,click,navigate,/roles/:id,id,,"
            "goDetail,TEST-001,N/A,,,跳转详情页\n"
            "PAGE-001,PAGE-001-E02,1:2,button,展开,click,local-ui,,,,"
            "toggleFilter,TEST-002,N/A,,,展开或收起筛选\n"
        )
        vue_page = """<template>
  <el-button @click="goDetail(row.id)">详情</el-button>
  <el-button @click="toggleFilter">展开</el-button>
</template>
<script setup lang="ts">
const open = ref(false);
const goDetail = (id: string) => router.push(`/roles/${id}`);
const toggleFilter = () => (open.value = !open.value);
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/ConciseArrows.vue": vue_page},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        # Braced empty arrow `const handleEmpty = () => {   };` must still fail as stub_handler
        empty_actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,空操作,click,local-ui,,,,"
            "handleEmpty,TEST-001,N/A,,,空操作\n"
        )
        empty_vue = """<template>
  <el-button @click="handleEmpty">空操作</el-button>
</template>
<script setup lang="ts">
const handleEmpty = () => {   };
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=empty_actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/EmptyArrow.vue": empty_vue},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertTrue(
                any(f.get("kind") == "stub_handler" for f in report["failures"]),
                f"Expected stub_handler failure for braced empty arrow, got: {report['failures']}",
            )
            self.assertTrue(
                any(a.get("kind") == "empty_handler" for a in report["anti_patterns"]),
                f"Expected empty_handler anti-pattern, got: {report['anti_patterns']}",
            )

    def test_fail_closed_on_escaping_src_root_and_malformed_config_json(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,展开,click,local-ui,,,,"
            "toggleFilter,TEST-001,N/A,,,展开筛选\n"
        )
        vue_page = """<template><el-button @click="toggleFilter">展开</el-button></template>
<script setup>const toggleFilter = () => (open.value = !open.value);</script>
"""
        # Escaping --src-root -> exit 2
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(root, actions=actions, files={"web/src/Page.vue": vue_page})
            res = run_checker(root, "--src-root", "../outside")
            self.assertEqual(res.returncode, 2, res.stdout + res.stderr)

        # Malformed quality-gates.json -> exit 2
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                files={
                    "web/src/Page.vue": vue_page,
                    "docs/architecture/quality-gates.json": "{not valid json",
                },
            )
            res = run_checker(root)
            self.assertEqual(res.returncode, 2, res.stdout + res.stderr)

        # Malformed code-layout.json -> exit 2
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                files={
                    "web/src/Page.vue": vue_page,
                    "docs/architecture/code-layout.json": "{bad json",
                },
            )
            res = run_checker(root)
            self.assertEqual(res.returncode, 2, res.stdout + res.stderr)

    def test_prefers_stack_relative_root_and_exclude_glob_when_root_src_also_exists(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,保存,click,api,,,saveItem,"
            "handleSave,TEST-001,N/A,,,保存数据\n"
        )
        gates = {
            "schema_version": "1.1",
            "stacks": [
                {
                    "id": "web",
                    "language": "typescript",
                    "platform": "web",
                    "root": "web",
                    "ui_wiring": {
                        "source_roots": ["src"],
                        "exclude_globs": ["src/generated/**"],
                        "api_module_globs": ["src/api/**"],
                    },
                }
            ],
        }
        api_ts = """export async function saveItem(payload: unknown) {
  return request.post('/api/items', payload);
}
"""
        vue_page = """<template>
  <el-button @click="handleSave">保存</el-button>
</template>
<script setup lang="ts">
import { saveItem } from '@/api/items';
const saved = ref(false);
async function handleSave() {
  const res = await saveItem({ name: 'demo' });
  saved.value = Boolean(res);
}
</script>
"""
        # Root src/ has a decoy file with an empty handler that must NOT be scanned,
        # and web/src/generated/ has an excluded file with an empty handler.
        bad_stub = """<template><el-button @click="() => {}">noop</el-button></template>"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=gates,
                files={
                    "src/Decoy.vue": bad_stub,
                    "web/src/generated/Ignored.vue": bad_stub,
                    "web/src/api/items.ts": api_ts,
                    "web/src/views/ItemPage.vue": vue_page,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "PASS")
            self.assertEqual(report["source_roots"], ["web/src"])
            self.assertEqual(report["anti_patterns"], [])

    def test_unknown_action_type_fails_closed(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,提交,click,api_call,,,createOrder,"
            "handleSubmit,TEST-001,N/A,,,非法动作类型\n"
        )
        vue_page = """<template><el-button @click="handleSubmit">提交</el-button></template>
<script setup lang="ts">
const handleSubmit = () => (submitted.value = true);
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/Page.vue": vue_page},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "FAIL")
            self.assertTrue(
                any(f.get("kind") == "invalid_action_type" for f in report["failures"]),
                f"Expected invalid_action_type failure, got: {report['failures']}",
            )

    def test_orphan_api_export_reported_and_can_fail_strictly(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,登录,click,api,,,loginByPassword,"
            "submitLogin,TEST-001,N/A,,,登录\n"
        )
        api_file = """export const loginByPassword = (m: string, p: string) => fetch('/api/login');
export const switchIdentity = (id: number) => fetch(`/api/identities/${id}/activate`);
"""
        vue_page = """<template><el-button @click="submitLogin">登录</el-button></template>
<script setup lang="ts">
import { loginByPassword } from '@/api/account';
async function submitLogin() {
  const res = await loginByPassword('13800000000', 'Admin@12345');
  token.value = res.token;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/account.ts": api_file,
                    "web/src/views/Login.vue": vue_page,
                },
            )
            res_warn = run_checker(root)
            self.assertEqual(res_warn.returncode, 0, res_warn.stdout + res_warn.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["summary"]["orphan_apis"], 1)
            self.assertEqual(report["orphan_apis"][0]["symbol"], "switchIdentity")

            res_fail = run_checker(root, "--fail-on-orphan-apis")
            self.assertEqual(res_fail.returncode, 1, res_fail.stdout + res_fail.stderr)
            report_fail = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report_fail["verdict"], "FAIL")
            self.assertTrue(
                any(a.get("kind") == "orphan_api_export" for a in report_fail["anti_patterns"])
            )

    def test_detects_missing_dom_target_and_dead_javascript_link(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,新增,click,local-ui,,,,"
            "openForm,TEST-001,N/A,,,打开弹窗\n"
        )
        broken_vue = """<template>
  <a class="home-link" href="javascript:;">首页</a>
  <button id="btn-add">新增</button>
  <div class="mask" id="mask-real"></div>
</template>
<script setup lang="ts">
function openForm() {
  showMask('mask-missing', true);
}
bind('#btn-missing', openForm, []);
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/Broken.vue": broken_vue},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("missing_dom_target", kinds)
            self.assertIn("dead_javascript_link", kinds)
            missing_ids = {a.get("dom_id") for a in report["anti_patterns"] if a.get("kind") == "missing_dom_target"}
            self.assertEqual(missing_ids, {"mask-missing", "btn-missing"})

    def test_detects_unpopulated_empty_select_without_script_binding(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,打开,click,local-ui,,,,"
            "openForm,TEST-001,N/A,,,打开弹窗\n"
        )
        vue_page = """<template>
  <button id="btn-open">打开</button>
  <select id="sel-populated"></select>
  <select id="sel-empty"></select>
</template>
<script setup lang="ts">
function openForm() {
  setSelectOptions('sel-populated', [{ value: '1', label: 'One' }]);
}
bind('#btn-open', openForm, []);
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/FormPage.vue": vue_page},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            unpopulated = [a for a in report["anti_patterns"] if a.get("kind") == "unpopulated_select"]
            self.assertEqual(len(unpopulated), 1)
            self.assertEqual(unpopulated[0]["select_id"], "sel-empty")

    def test_detects_empty_and_stub_dropdown_change_and_command_handlers(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,dropdown,更多操作,command,local-ui,,,,"
            "openForm,TEST-001,N/A,,,展开菜单\n"
        )
        vue_page = """<template>
  <el-dropdown @command="handleDropdownCommand">
    <el-button @click="openForm">更多</el-button>
  </el-dropdown>
  <el-select @change="() => {}">
    <el-option value="1" label="One" />
  </el-select>
</template>
<script setup lang="ts">
const visible = ref(false);
function openForm() {
  visible.value = true;
}
function handleDropdownCommand() {
  ElMessage.info('功能开发中');
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/DropdownPage.vue": vue_page},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("empty_handler", kinds)
            self.assertIn("placeholder_toast_stub", kinds)

    def test_verifies_dropdown_options_source_api_and_pagination_handlers(self):
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,options_source,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        actions = header + (
            "PAGE-001,PAGE-001-E01,1:1,select,状态筛选,change,local-ui,,,,api:listStatusOptions,"
            "onStatusChange,TEST-001,N/A,,,按状态筛选\n"
        )
        # Missing options_source API call + empty @current-change handler
        broken_vue = """<template>
  <el-select @change="onStatusChange"><el-option value="1" label="One" /></el-select>
  <el-pagination @current-change="() => {}" />
</template>
<script setup lang="ts">
const status = ref('');
function onStatusChange(val: string) {
  status.value = val;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/ListPage.vue": broken_vue},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            fail_kinds = {f.get("kind") for f in report["failures"]}
            anti_kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("missing_options_source_api", fail_kinds)
            self.assertIn("empty_handler", anti_kinds)

        # Properly wired options_source API call with consumed return value
        good_vue = """<template>
  <el-select @change="onStatusChange">
    <el-option v-for="o in options" :key="o.value" :value="o.value" :label="o.label" />
  </el-select>
</template>
<script setup lang="ts">
import { listStatusOptions } from '@/api/dict';
const status = ref('');
const options = ref([]);
async function loadOptions() {
  options.value = await listStatusOptions();
}
function onStatusChange(val: string) {
  status.value = val;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/dict.ts": "export async function listStatusOptions() { return fetch('/api/dict/status'); }\n",
                    "web/src/views/ListPage.vue": good_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
    def test_verifies_lifecycle_event_api_wiring_and_counts(self):
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,options_source,feedback,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        actions = header + (
            "PAGE-001,PAGE-001-L01,page-root,lifecycle,页面初始化加载,onMounted,api,,,listOrders,,"
            "loading:骨架屏; success:渲染列表; empty:空态; error:提示重试,"
            "loadInitialData,TEST-001,N/A,,,初始化拉取订单列表\n"
        )
        good_vue = """<template>
  <div v-if="loading">Loading...</div>
  <div v-else>{{ orders.length }}</div>
</template>
<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { listOrders } from '@/api/orders';
const loading = ref(false);
const orders = ref([]);
async function loadInitialData() {
  loading.value = true;
  orders.value = await listOrders();
  loading.value = false;
}
onMounted(() => { loadInitialData(); });
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/orders.ts": "export async function listOrders() { return fetch('/api/orders'); }\n",
                    "web/src/views/OrderList.vue": good_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "PASS")
            self.assertEqual(report["summary"]["lifecycle_actions"], 1)

        # Missing lifecycle API call must fail
        broken_vue = """<template><div>Empty</div></template>
<script setup lang="ts">
async function loadInitialData() {
  console.log('stub');
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/orders.ts": "export async function listOrders() { return fetch('/api/orders'); }\n",
                    "web/src/views/OrderList.vue": broken_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            fail_kinds = {f.get("kind") for f in report["failures"]}
            self.assertIn("missing_api_call", fail_kinds)

    def test_detects_empty_and_stub_modal_open_close_cancel_ok_handlers(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-M01,m1,modal,编辑弹窗-打开,open,local-ui,,,,"
            "onModalOpen,TEST-001,N/A,,,打开弹窗\n"
        )
        broken_vue = """<template>
  <el-dialog @open="onModalOpen" @close="() => {}">
    <el-button @click="onModalCancel">取消</el-button>
  </el-dialog>
  <a-modal @ok="() => {}" @cancel="onModalCancel" />
</template>
<script setup lang="ts">
const visible = ref(false);
function onModalOpen() {
  visible.value = true;
}
function onModalCancel() {
  ElMessage.info('功能开发中');
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/ModalPage.vue": broken_vue},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("empty_handler", kinds)
            self.assertIn("placeholder_toast_stub", kinds)

    def test_detects_unbound_template_menu_table_modal_and_button(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,打开,click,local-ui,,,,"
            "openForm,TEST-001,N/A,,,打开弹窗\n"
        )
        bad_vue = """<template>
  <aside class="sidebar">
    <div class="tree" id="tree">
      <div class="leaf" data-sub="人员管理">人员管理</div>
    </div>
  </aside>
  <button class="icon-btn" title="收起菜单"></button>
  <button id="btn-unbound">未绑定按钮</button>
  <table>
    <tbody id="tbody">
      <tr><td><a data-act="edit">编辑</a></td></tr>
    </tbody>
  </table>
  <div class="mask" id="mask-form">
    <button id="fm-ok" @click="openForm">保存</button>
  </div>
</template>
<script setup lang="ts">
const open = ref(false);
function openForm() {
  open.value = true;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/UnboundPage.vue": bad_vue},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("unbound_menu_tree", kinds)
            self.assertIn("unbound_table_actions", kinds)
            self.assertIn("unbound_modal", kinds)
            self.assertIn("unbound_button", kinds)

    def test_detects_static_table_rows_and_unrendered_api_state(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-E01,1:1,button,查询,click,api,,,org.listOrgs,"
            "loadOrgs,TEST-001,N/A,,,加载组织列表\n"
        )
        bad_vue = """<template>
  <button id="btn-q" @click="loadOrgs">查询</button>
  <table>
    <tbody id="tbody" @click="onRowClick">
      <tr data-i="0"><td>静态组织A</td><td><a data-act="edit">编辑</a></td></tr>
      <tr data-i="1"><td>静态组织B</td><td><a data-act="edit">编辑</a></td></tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { ref } from 'vue';
import { listOrgs } from '../api/org';

const orgList = ref<Record<string, unknown>[]>([]);

async function loadOrgs() {
  orgList.value = await listOrgs();
}

function onRowClick() {
  return orgList.value.length;
}
</script>
"""
        good_vue = """<template>
  <button id="btn-q" @click="loadOrgs">查询</button>
  <table>
    <tbody id="tbody" @click="onRowClick">
      <tr v-for="(item, idx) in filteredOrgs" :key="idx" :data-i="idx">
        <td>{{ item.name }}</td>
        <td><a data-act="edit">编辑</a></td>
      </tr>
    </tbody>
  </table>
</template>
<script setup lang="ts">
import { computed, ref } from 'vue';
import { listOrgs } from '../api/org';

const orgList = ref<Record<string, unknown>[]>([]);
const filteredOrgs = computed(() => orgList.value);

async function loadOrgs() {
  orgList.value = await listOrgs();
}

function onRowClick() {
  return filteredOrgs.value.length;
}
</script>
"""
        api_ts = "export async function listOrgs() { return []; }\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/org.ts": api_ts,
                    "web/src/views/OrgPage.vue": bad_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("static_table_rows", kinds)
            self.assertIn("unrendered_api_state", kinds)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/org.ts": api_ts,
                    "web/src/views/OrgPage.vue": good_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_detects_fake_static_input_unbound_csv_handler_and_noop_harness_shim(self):
        actions = (
            "page_id,platform,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,handler,test_id,confirmation,approver,confirmed_at,notes\n"
            "PAGE-001,app,login-submit,login-submit,button,登录,click,api,,,loginBySms,submitLogin,TEST-001,,,,\n"
            "PAGE-001,app,login-back,login-back,icon,返回首页,click,navigate,/pages/system/home/index,NONE,,goHome,TEST-001,,,,\n"
        )
        bad_vue = """<template>
  <div class="frow">
    <span class="fin ph">请输入手机号</span>
  </div>
  <div class="btn" @click="submitLogin">登录</div>
</template>
<script setup lang="ts">
import { loginBySms } from '../api/auth';
async function submitLogin() {
  const res = await loginBySms('13800000001', '123456');
  return res.token;
}
function goHome() {
  uni.reLaunch({ url: '/pages/system/home/index' });
}
</script>
"""
        bad_shim = """export const uniShim = {
  navigateTo() {},
  showToast() {},
};
"""
        good_vue = """<template>
  <div class="frow">
    <input v-model="mobile" class="fin" placeholder="请输入手机号" />
  </div>
  <div class="back" @click="goHome">返回</div>
  <div class="btn" @click="submitLogin">登录</div>
</template>
<script setup lang="ts">
import { ref } from 'vue';
import { loginBySms } from '../api/auth';
const mobile = ref('');
async function submitLogin() {
  const res = await loginBySms(mobile.value, '123456');
  return res.token;
}
function goHome() {
  uni.reLaunch({ url: '/pages/system/home/index' });
}
</script>
"""
        good_shim = """export const uniShim = {
  navigateTo(opts: { url: string }) { return opts.url; },
  showToast(opts: { title: string }) { return opts.title; },
};
"""
        api_ts = "export async function loginBySms(m: string, c: string) { return { token: m + c }; }\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/auth.ts": api_ts,
                    "web/src/views/LoginPage.vue": bad_vue,
                    "web/harness/uni-shim.ts": bad_shim,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("fake_static_input", kinds)
            self.assertIn("unbound_csv_handler", kinds)
            self.assertIn("noop_harness_shim", kinds)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/auth.ts": api_ts,
                    "web/src/views/LoginPage.vue": good_vue,
                    "web/harness/uni-shim.ts": good_shim,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_detects_empty_modal_container_inline_fake_toast_and_handler_api_mismatch(self):
        actions = (
            "page_id,platform,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,handler,test_id,confirmation,approver,confirmed_at,notes\n"
            "PAGE-014,web,mask-add-open,mask-add,modal,添加成员弹窗,open,api,,,listEnterpriseStaff,openGroupMemberPicker,TEST-012,,,,\n"
        )
        bad_vue = """<template>
  <button @click="openGroupMemberPicker">添加成员</button>
  <div class="mask" id="mask-add">
    <div id="pk-tree"></div>
    <div class="pk-rows" id="pk-rows"></div>
    <button @click="visible = false; ElMessage.success('已添加小组成员')">确定添加</button>
  </div>
</template>
<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { listEnterpriseStaff } from '../api/staff';
const visible = ref(false);
const staffList = ref<Record<string, unknown>[]>([]);
async function loadPage() {
  staffList.value = await listEnterpriseStaff();
}
function openGroupMemberPicker() {
  visible.value = true;
}
onMounted(() => { loadPage(); });
</script>
"""
        good_vue = """<template>
  <button @click="openGroupMemberPicker">添加成员</button>
  <div class="mask" :class="{ show: visible }" id="mask-add">
    <div id="pk-tree"><div class="pk-node">全部部门</div></div>
    <div class="pk-rows" id="pk-rows">
      <div v-for="s in staffList" :key="String(s.id)">{{ s.name }}</div>
    </div>
    <button @click="confirmAdd">确定添加</button>
  </div>
</template>
<script setup lang="ts">
import { ref } from 'vue';
import { listEnterpriseStaff } from '../api/staff';
const visible = ref(false);
const staffList = ref<Record<string, unknown>[]>([]);
async function openGroupMemberPicker() {
  visible.value = true;
  staffList.value = await listEnterpriseStaff();
}
function confirmAdd() {
  visible.value = false;
}
</script>
"""
        api_ts = "export async function listEnterpriseStaff() { return []; }\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/staff.ts": api_ts,
                    "web/src/views/GroupView.vue": bad_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("empty_modal_container", kinds)
            self.assertIn("inline_fake_success_toast", kinds)
            self.assertIn("handler_api_mismatch", kinds)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/staff.ts": api_ts,
                    "web/src/views/GroupView.vue": good_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_verifies_lifecycle_event_api_wiring_and_counts(self):
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,options_source,feedback,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        actions = header + (
            "PAGE-001,PAGE-001-L01,page-root,lifecycle,页面初始化加载,onMounted,api,,,listOrders,,"
            "loading:骨架屏; success:渲染列表; empty:空态; error:提示重试,"
            "loadInitialData,TEST-001,N/A,,,初始化拉取订单列表\n"
        )
        good_vue = """<template>
  <div v-if="loading">Loading...</div>
  <div v-else>{{ orders.length }}</div>
</template>
<script setup lang="ts">
import { onMounted, ref } from 'vue';
import { listOrders } from '@/api/orders';
const loading = ref(false);
const orders = ref([]);
async function loadInitialData() {
  loading.value = true;
  orders.value = await listOrders();
  loading.value = false;
}
onMounted(() => { loadInitialData(); });
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/orders.ts": "export async function listOrders() { return fetch('/api/orders'); }\n",
                    "web/src/views/OrderList.vue": good_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            self.assertEqual(report["verdict"], "PASS")
            self.assertEqual(report["summary"]["lifecycle_actions"], 1)

        # Missing lifecycle API call must fail
        broken_vue = """<template><div>Empty</div></template>
<script setup lang="ts">
async function loadInitialData() {
  console.log('stub');
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/orders.ts": "export async function listOrders() { return fetch('/api/orders'); }\n",
                    "web/src/views/OrderList.vue": broken_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            fail_kinds = {f.get("kind") for f in report["failures"]}
            self.assertIn("missing_api_call", fail_kinds)

    def test_detects_empty_and_stub_modal_open_close_cancel_ok_handlers(self):
        actions = ACTIONS_HEADER + (
            "PAGE-001,PAGE-001-M01,m1,modal,编辑弹窗-打开,open,local-ui,,,,"
            "onModalOpen,TEST-001,N/A,,,打开弹窗\n"
        )
        broken_vue = """<template>
  <el-dialog @open="onModalOpen" @close="() => {}">
    <el-button @click="onModalCancel">取消</el-button>
  </el-dialog>
  <a-modal @ok="() => {}" @cancel="onModalCancel" />
</template>
<script setup lang="ts">
const visible = ref(false);
function onModalOpen() {
  visible.value = true;
}
function onModalCancel() {
  ElMessage.info('功能开发中');
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=actions,
                quality_gates=QUALITY_GATES_WEB,
                files={"web/src/views/ModalPage.vue": broken_vue},
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("empty_handler", kinds)
            self.assertIn("placeholder_toast_stub", kinds)

    def test_detects_local_ui_handler_calling_api(self):
        header = (
            "page_id,platform,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,handler,test_id,confirmation,approver,confirmed_at,notes\n"
        )
        bad_rows = (
            "PAGE-008,web,mem-add,,button,添加成员,click,local-ui,,,,openMemberDialog,TEST-021,,,,\n"
            "PAGE-008,web,mem-ok,,button,确认添加,click,local-ui,,,,confirmAddMembers,TEST-021,,,,\n"
        )
        api_ts = (
            "export async function addOrganizationMembers(orgId: number, userIds: number[])"
            " { return { orgId, userIds }; }\n"
        )
        vue = """<template>
  <button @click="openMemberDialog">添加成员</button>
  <button @click="confirmAddMembers">确认添加</button>
</template>
<script setup lang="ts">
import { ref } from 'vue';
import { addOrganizationMembers } from '../api/org';
const selectedMemberIds = ref<number[]>([]);
function openMemberDialog() {
  selectedMemberIds.value = [];
}
async function confirmAddMembers() {
  const bound = await addOrganizationMembers(1, selectedMemberIds.value);
  selectedMemberIds.value = [];
  return bound;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=header + bad_rows,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/org.ts": api_ts,
                    "web/src/views/OrgView.vue": vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            findings = [
                a for a in report["anti_patterns"]
                if a.get("kind") == "local_action_mutation_call"
            ]
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0]["element_id"], "mem-ok")
            self.assertIn("addOrganizationMembers", findings[0]["api_functions"])

        good_rows = bad_rows.replace(
            "PAGE-008,web,mem-ok,,button,确认添加,click,local-ui,,,,confirmAddMembers",
            "PAGE-008,web,mem-ok,,button,确认添加,click,api,,,addOrganizationMembers,confirmAddMembers",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=header + good_rows,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/org.ts": api_ts,
                    "web/src/views/OrgView.vue": vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        query_vue = """<template>
  <button @click="openForm">新增人员</button>
  <ul><li v-for="s in staffList" :key="String(s.id)">{{ s.name }}</li></ul>
</template>
<script setup lang="ts">
import { ref } from 'vue';
import { listEnterpriseStaff } from '../api/org';
const staffList = ref<Record<string, unknown>[]>([]);
async function openForm() {
  staffList.value = await listEnterpriseStaff();
}
</script>
"""
        query_rows = (
            "PAGE-009,web,web-primary-action,,button,新增人员,click,local-ui,,,,openForm,TEST-009,,,,\n"
        )
        query_api_ts = "export async function listEnterpriseStaff() { return []; }\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=header + query_rows,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/org.ts": query_api_ts,
                    "web/src/views/StaffView.vue": query_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_detects_dropped_form_fields_and_inline_placeholder_toast(self):
        header = (
            "page_id,platform,element_id,figma_node_id,element_type,label,event,"
            "action_type,route,route_params,operation_id,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        rows = (
            "PAGE-014,web,grp-ok,,button,保存,click,api,,,saveGroup,confirmDialog,TEST-012,,,,\n"
        )
        api_ts = "export async function saveGroup(body: Record<string, unknown>) { return body; }\n"
        bad_vue = """<template>
  <input v-model="groupForm.name" />
  <select v-model="groupForm.type"><option value="A">A</option></select>
  <textarea v-model="groupForm.memo"></textarea>
  <button @click="confirmDialog">保存</button>
  <a @click.prevent="ElMessage.info('请在添加成员弹窗中调整小组成员')">移出</a>
</template>
<script setup lang="ts">
import { reactive } from 'vue';
import { saveGroup } from '../api/group';
const groupForm = reactive({ id: 1, name: '', type: 'A', memo: '' });
async function confirmDialog() {
  const res = await saveGroup({ id: groupForm.id, name: groupForm.name });
  return res;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=header + rows,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/group.ts": api_ts,
                    "web/src/views/GroupView.vue": bad_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            report = json.loads(
                (root / f"openspec/changes/{CHANGE}/design/evidence/ui-wiring-check.json")
                .read_text(encoding="utf-8")
            )
            kinds = {a.get("kind") for a in report["anti_patterns"]}
            self.assertIn("dropped_form_field", kinds)
            self.assertIn("inline_placeholder_toast", kinds)
            dropped = [a for a in report["anti_patterns"] if a.get("kind") == "dropped_form_field"][0]
            self.assertEqual(sorted(dropped["dropped_fields"]), ["memo", "type"])

        good_vue = """<template>
  <input v-model="groupForm.name" />
  <select v-model="groupForm.type"><option value="A">A</option></select>
  <textarea v-model="groupForm.memo"></textarea>
  <button @click="confirmDialog">保存</button>
</template>
<script setup lang="ts">
import { reactive } from 'vue';
import { saveGroup } from '../api/group';
const groupForm = reactive({ id: 1, name: '', type: 'A', memo: '' });
async function confirmDialog() {
  const res = await saveGroup({
    id: groupForm.id,
    name: groupForm.name,
    type: groupForm.type,
    memo: groupForm.memo,
  });
  return res;
}
</script>
"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            setup_change(
                root,
                actions=header + rows,
                quality_gates=QUALITY_GATES_WEB,
                files={
                    "web/src/api/group.ts": api_ts,
                    "web/src/views/GroupView.vue": good_vue,
                },
            )
            result = run_checker(root)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
