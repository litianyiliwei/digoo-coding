#!/usr/bin/env python3
"""Regression tests for the stage 07 UI action checker."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import digoo_workflow

CHECKER = (Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-ui-actions.py")
CHANGE = "demo-change"

ACTIONS_HEADER = (
    "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
    "route,route_params,operation_id,handler,test_id,confirmation,approver,"
    "confirmed_at,notes\n"
)
ACTIONS_VALID = ACTIONS_HEADER + (
    "PAGE-001,PAGE-001-E06,3:17,button,登录,click,navigate,/dashboard,NONE,,"
    "handleLogin,TEST-001,N/A,,,登录成功后跳转首页\n"
    "PAGE-002,PAGE-002-E10,5:10,icon,帮助,click,api,,,help.getContent,"
    "showHelp,TEST-002,N/A,,,帮助图标调用内容接口\n"
)
LAYOUT_VALID = (
    "page_id,element_id,figma_node_id,dom_selector,notes\n"
    "PAGE-001,PAGE-001-E06,3:17,.login-button,登录按钮\n"
    "PAGE-001,PAGE-001-E05,3:12,.account-input,账号输入容器\n"
    "PAGE-002,PAGE-002-E10,5:10,.help-icon,帮助图标\n"
)
OPENAPI_VALID = """openapi: 3.0.0
info:
  title: Demo
  version: 1.0.0
paths:
  /help:
    get:
      operationId: help.getContent
"""
TEST_CASES_VALID = "test_id,title\nTEST-001,登录跳转\nTEST-002,帮助内容\n"
PAGE_ONE_CODE = """<template>
  <el-button data-node-id="3:17" @click="handleLogin">登录</el-button>
</template>
"""
PAGE_TWO_CODE = """<template>
  <el-icon data-node-id="5:10" @click="showHelp"><QuestionFilled /></el-icon>
</template>
"""
AUDIT_VALID = """# Figma Design Contract

- Design source status: APPROVED
- Design source selection: Figma MCP AI automatic design
"""


def run_checker(root: Path, *, strict: bool = True) -> subprocess.CompletedProcess:
    command = [sys.executable, str(CHECKER), "--change", CHANGE, "--root", str(root)]
    if strict:
        command.append("--strict")
    return subprocess.run(command, capture_output=True, text=True)


def write_change(
    root: Path,
    *,
    actions: str = ACTIONS_VALID,
    layout: str = LAYOUT_VALID,
    openapi: str = OPENAPI_VALID,
    page_one: str = PAGE_ONE_CODE,
    page_two: str = PAGE_TWO_CODE,
    audit: str = AUDIT_VALID,
    test_cases: str = TEST_CASES_VALID,
) -> Path:
    change = root / "openspec/changes" / CHANGE
    design = change / "design"
    design.mkdir(parents=True)
    if actions is not None:
        (design / "ui-actions.csv").write_text(actions, encoding="utf-8")
    if layout is not None:
        (design / "figma-layout.csv").write_text(layout, encoding="utf-8")
    if openapi is not None:
        (change / "api").mkdir()
        (change / "api/openapi.yaml").write_text(openapi, encoding="utf-8")
    if test_cases is not None:
        (design / "test-cases.csv").write_text(test_cases, encoding="utf-8")
    code = design / "figma-code"
    code.mkdir()
    if page_one is not None:
        (code / "PAGE-001.vue").write_text(page_one, encoding="utf-8")
    if page_two is not None:
        (code / "PAGE-002.vue").write_text(page_two, encoding="utf-8")
    if audit is not None:
        (design / "figma-audit.md").write_text(audit, encoding="utf-8")
    return change


class UiActionsTests(unittest.TestCase):
    def test_valid_mapping_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp))
            result = run_checker(Path(tmp))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("UI action check passed", result.stdout)

    def test_missing_action_type_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=ACTIONS_VALID.replace(",navigate,/dashboard", ",,/dashboard"))
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("navigation/API mapping", result.stdout)

    def test_navigate_requires_route(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=ACTIONS_VALID.replace(",navigate,/dashboard", ",navigate,"))
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("concrete route", result.stdout)

    def test_navigate_requires_params(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=ACTIONS_VALID.replace("navigate,/dashboard,NONE", "navigate,/dashboard,"))
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("route_params", result.stdout)

    def test_api_operation_must_exist_in_openapi(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=ACTIONS_VALID.replace("help.getContent", "help.missing"))
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("not defined in api/openapi.yaml", result.stdout)

    def test_local_only_requires_user_confirmation(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = (
                "PAGE-001,PAGE-001-E06,3:17,button,登录,click,local-only,,,,"
                "handleLogin,TEST-001,PENDING,,,仅本地刷新列表\n"
            )
            write_change(Path(tmp), actions=ACTIONS_HEADER + row)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("prompt the user to confirm", result.stdout)

    def test_local_only_confirmed_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = (
                "PAGE-001,PAGE-001-E06,3:17,button,登录,click,local-only,,,,"
                "handleLogin,TEST-001,CONFIRMED,产品负责人,2026-11-20,仅本地刷新列表\n"
            )
            layout = (
                "page_id,element_id,figma_node_id,dom_selector,notes\n"
                "PAGE-001,PAGE-001-E06,3:17,.login-button,登录按钮\n"
            )
            write_change(
                Path(tmp), actions=ACTIONS_HEADER + row, layout=layout, page_two=None
            )
            result = run_checker(Path(tmp))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_interactive_layout_element_must_be_inventoried(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout = LAYOUT_VALID + "PAGE-003,PAGE-003-E03,7:9,.export-button,导出按钮\n"
            write_change(Path(tmp), layout=layout)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("looks interactive but has no ui-actions.csv row", result.stdout)

    def test_design_code_controls_must_be_inventoried(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = """<template>
  <el-button data-node-id="3:17" @click="handleLogin">登录</el-button>
  <el-button data-node-id="3:18" @click="openDialog">忘记密码</el-button>
</template>
"""
            write_change(Path(tmp), page_one=code)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("interactive control(s)", result.stdout)

    def test_unknown_test_id_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=ACTIONS_VALID.replace("TEST-001", "TEST-999"))
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("not registered in design/test-cases.csv", result.stdout)

    def test_no_ui_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_change(
                Path(tmp),
                actions=None,
                layout=None,
                openapi=None,
                page_one=None,
                page_two=None,
                test_cases=None,
                audit="- Design source status: N/A\n- Reason for no UI: backend-only Change\n",
            )
            result = run_checker(Path(tmp))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_no_ui_declaration_overrides_copied_templates(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_change(
                Path(tmp),
                audit="- Design source status: N/A\n- Reason for no UI: backend-only Change\n",
            )
            result = run_checker(Path(tmp))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("N/A", result.stdout)

    def test_ui_change_requires_ui_actions_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=None)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("missing ui-actions.csv", result.stdout)

    def test_local_ui_passes_with_notes_without_approver(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = (
                "PAGE-001,PAGE-001-E06,3:17,button,展开筛选,click,local-ui,,,,"
                "toggleFilter,TEST-001,N/A,,,展开或收起筛选面板\n"
            )
            layout = (
                "page_id,element_id,figma_node_id,dom_selector,notes\n"
                "PAGE-001,PAGE-001-E06,3:17,.filter-toggle,筛选切换按钮\n"
            )
            write_change(
                Path(tmp), actions=ACTIONS_HEADER + row, layout=layout, page_two=None
            )
            result = run_checker(Path(tmp))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_local_ui_requires_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            row = (
                "PAGE-001,PAGE-001-E06,3:17,button,展开筛选,click,local-ui,,,,"
                "toggleFilter,TEST-001,N/A,,,\n"
            )
            layout = (
                "page_id,element_id,figma_node_id,dom_selector,notes\n"
                "PAGE-001,PAGE-001-E06,3:17,.filter-toggle,筛选切换按钮\n"
            )
            write_change(
                Path(tmp), actions=ACTIONS_HEADER + row, layout=layout, page_two=None
            )
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("local-ui action requires a reason in `notes`", result.stdout)

    def test_dropdown_and_select_element_types_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            header = (
                "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
                "route,route_params,operation_id,options_source,handler,test_id,"
                "confirmation,approver,confirmed_at,notes\n"
            )
            actions = header + (
                "PAGE-001,PAGE-001-E06,3:17,dropdown,更多操作-导出,command,api,,,help.getContent,"
                "static:导出|批量删除,handleMoreCommand,TEST-001,N/A,,,下拉按钮导出选项调用接口\n"
                "PAGE-001,PAGE-001-E07,3:18,select,状态筛选,change,local-ui,,,,api:help.getContent,"
                "handleStatusChange,TEST-002,N/A,,,切换当前列表状态筛选\n"
            )
            layout = (
                "page_id,element_id,figma_node_id,dom_selector,notes\n"
                "PAGE-001,PAGE-001-E06,3:17,.more-dropdown,更多操作下拉按钮\n"
                "PAGE-001,PAGE-001-E07,3:18,.status-select,状态下拉框\n"
            )
            code = """<template>
  <el-dropdown @command="handleMoreCommand">
    <template #dropdown>
      <el-dropdown-menu>
        <el-dropdown-item command="export">导出</el-dropdown-item>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
  <el-select v-model="status" @change="handleStatusChange"></el-select>
</template>
"""
            write_change(
                Path(tmp), actions=actions, layout=layout, page_one=code, page_two=None
            )
            result = run_checker(Path(tmp))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_dropdown_requires_valid_options_source(self):
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,options_source,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        # Missing options_source
        with tempfile.TemporaryDirectory() as tmp:
            actions = header + (
                "PAGE-001,PAGE-001-E06,3:17,select,状态筛选,change,local-ui,,,,,"
                "handleStatusChange,TEST-001,N/A,,,切换当前列表状态筛选\n"
            )
            write_change(Path(tmp), actions=actions, layout=None, page_one=None, page_two=None)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("requires `options_source`", result.stdout)

        # Unknown api:<operationId> in options_source
        with tempfile.TemporaryDirectory() as tmp:
            actions = header + (
                "PAGE-001,PAGE-001-E06,3:17,select,状态筛选,change,local-ui,,,,api:dict.missing,"
                "handleStatusChange,TEST-001,N/A,,,切换当前列表状态筛选\n"
            )
            write_change(Path(tmp), actions=actions, layout=None, page_one=None, page_two=None)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("options_source operation_id 'dict.missing' is not defined", result.stdout)

    def test_menu_switch_pagination_upload_controls_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = """<template>
  <el-menu-item index="/orders">订单管理</el-menu-item>
  <el-switch v-model="enabled" @change="toggleStatus" />
  <el-pagination @current-change="onPageChange" />
  <el-upload :http-request="uploadFile" />
</template>
"""
            write_change(Path(tmp), page_one=code)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("has 4 interactive control(s)", result.stdout)

    def test_uninventoried_dropdown_in_layout_and_design_code_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            layout = LAYOUT_VALID + "PAGE-003,PAGE-003-E04,7:10,.status-dropdown,状态下拉框\n"
            write_change(Path(tmp), layout=layout)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("looks interactive but has no ui-actions.csv row", result.stdout)

        with tempfile.TemporaryDirectory() as tmp:
            code = """<template>
  <el-button data-node-id="3:17" @click="handleLogin">登录</el-button>
  <select data-node-id="3:19"><option value="all">全部</option></select>
</template>
"""
            write_change(Path(tmp), page_one=code)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("interactive control(s)", result.stdout)

    def test_lifecycle_event_with_api_and_feedback_passes(self):
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,options_source,feedback,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        actions = header + (
            "PAGE-001,PAGE-001-L01,page-root,lifecycle,页面初始化加载,onMounted,api,,,help.getContent,,"
            "loading:骨架屏; success:渲染内容; empty:展示空态; error:提示失败并展示重试,"
            "loadInitialData,TEST-001,N/A,,,页面挂载时拉取数据\n"
            "PAGE-001,PAGE-001-L02,page-root,lifecycle,离开未保存拦截,onBeforeRouteLeave,local-ui,,,,,"
            "dirty时弹出离开确认框,"
            "confirmLeave,TEST-002,N/A,,,表单未保存离开确认守卫\n"
            "PAGE-001,PAGE-001-E06,3:17,button,登录,click,navigate,/dashboard,NONE,,,"
            "loading:按钮禁用; success:跳转首页,"
            "handleLogin,TEST-001,N/A,,,登录成功后跳转首页\n"
        )
        layout = (
            "page_id,element_id,figma_node_id,dom_selector,notes\n"
            "PAGE-001,PAGE-001-E06,3:17,.login-button,登录按钮\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions, layout=layout, page_two=None)
            result = run_checker(Path(tmp))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("2 lifecycle event(s)", result.stdout)
            self.assertNotIn("no page lifecycle event row", result.stdout)

    def test_lifecycle_requires_event_and_feedback(self):
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,options_source,feedback,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        # Missing feedback on lifecycle row
        with tempfile.TemporaryDirectory() as tmp:
            actions = header + (
                "PAGE-001,PAGE-001-L01,page-root,lifecycle,页面初始化加载,onMounted,api,,,help.getContent,,,"
                "loadInitialData,TEST-001,N/A,,,页面挂载时拉取数据\n"
            )
            write_change(Path(tmp), actions=actions, layout=None, page_one=None, page_two=None)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("lifecycle row requires `feedback`", result.stdout)

        # Missing event on lifecycle row
        with tempfile.TemporaryDirectory() as tmp:
            actions = header + (
                "PAGE-001,PAGE-001-L01,page-root,lifecycle,页面初始化加载,,api,,,help.getContent,,"
                "loading:骨架屏; success:渲染内容,"
                "loadInitialData,TEST-001,N/A,,,页面挂载时拉取数据\n"
            )
            write_change(Path(tmp), actions=actions, layout=None, page_one=None, page_two=None)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("lifecycle row requires a concrete `event`", result.stdout)

        # Placeholder feedback on non-lifecycle row fails
        with tempfile.TemporaryDirectory() as tmp:
            actions = header + (
                "PAGE-001,PAGE-001-E06,3:17,button,登录,click,navigate,/dashboard,NONE,,,待补充,"
                "handleLogin,TEST-001,N/A,,,登录成功后跳转首页\n"
            )
            write_change(Path(tmp), actions=actions, layout=None, page_one=None, page_two=None)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("feedback contains a placeholder", result.stdout)

    def test_lifecycle_row_does_not_mask_missing_interactive_controls(self):
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,options_source,feedback,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        # PAGE-001 has 2 buttons in figma-code, but only 1 button + 1 lifecycle row in CSV -> must FAIL
        actions = header + (
            "PAGE-001,PAGE-001-L01,page-root,lifecycle,页面初始化,onMounted,api,,,help.getContent,,"
            "loading:骨架屏; success:渲染内容,"
            "loadInit,TEST-001,N/A,,,初始化\n"
            "PAGE-001,PAGE-001-E06,3:17,button,登录,click,navigate,/dashboard,NONE,,,"
            "success:跳转首页,"
            "handleLogin,TEST-001,N/A,,,登录\n"
        )
        code = """<template>
  <el-button data-node-id="3:17" @click="handleLogin">登录</el-button>
  <el-button data-node-id="3:18" @click="openDialog">忘记密码</el-button>
</template>
"""
        layout = (
            "page_id,element_id,figma_node_id,dom_selector,notes\n"
            "PAGE-001,PAGE-001-E06,3:17,.login-button,登录按钮\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions, layout=layout, page_one=code, page_two=None)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("has 2 interactive control(s) but ui-actions.csv inventories 1", result.stdout)

    def test_modal_drawer_and_popconfirm_controls_and_events_detected(self):
        # Modal/drawer/popconfirm events in figma-code must be inventoried
        with tempfile.TemporaryDirectory() as tmp:
            code = """<template>
  <el-dialog @open="onModalOpen" @close="onModalClose">
    <el-button @click="onModalSave">保存</el-button>
    <el-button @click="onModalCancel">取消</el-button>
  </el-dialog>
  <el-popconfirm @confirm="onDeleteConfirm" />
</template>
"""
            write_change(Path(tmp), page_one=code)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("has 4 interactive control(s)", result.stdout)

        # Uninventoried modal/drawer hint in figma-layout.csv fails
        with tempfile.TemporaryDirectory() as tmp:
            layout = LAYOUT_VALID + "PAGE-003,PAGE-003-M01,8:1,.edit-drawer,编辑抽屉\n"
            write_change(Path(tmp), layout=layout)
            result = run_checker(Path(tmp))
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("looks interactive but has no ui-actions.csv row", result.stdout)

        # Properly inventoried modal open/save/cancel/popconfirm passes
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,options_source,feedback,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        actions = header + (
            "PAGE-001,PAGE-001-M01,m1,modal,编辑弹窗-打开,open,api,,,help.getContent,,"
            "loading:表单加载态; success:回填表单; error:Toast报错并关闭,"
            "onModalOpen,TEST-001,N/A,,,弹窗打开拉取详情\n"
            "PAGE-001,PAGE-001-M02,m2,button,编辑弹窗-保存,click,api,,,help.getContent,,"
            "loading:按钮禁用; success:关闭弹窗并刷新父列表; error:保留弹窗提示错误,"
            "onModalSave,TEST-001,N/A,,,弹窗内保存按钮\n"
            "PAGE-001,PAGE-001-M03,m3,button,编辑弹窗-取消,click,local-ui,,,,,"
            "重置表单并关闭弹窗,"
            "onModalCancel,TEST-002,N/A,,,弹窗内取消按钮\n"
            "PAGE-001,PAGE-001-M04,m4,modal,删除二次确认,confirm,api,,,help.getContent,,"
            "loading:确认中; success:Toast删除成功并刷新列表; error:Toast报错,"
            "onDeleteConfirm,TEST-002,N/A,,,删除确认框\n"
        )
        code = """<template>
  <el-dialog @open="onModalOpen">
    <el-button @click="onModalSave">保存</el-button>
    <el-button @click="onModalCancel">取消</el-button>
  </el-dialog>
  <el-popconfirm @confirm="onDeleteConfirm" />
</template>
"""
        layout = (
            "page_id,element_id,figma_node_id,dom_selector,notes\n"
            "PAGE-001,PAGE-001-M01,m1,.edit-dialog,编辑弹窗\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions, layout=layout, page_one=code, page_two=None)
            result = run_checker(Path(tmp))
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_response_fields_cross_checked_against_openapi(self):
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,response_fields,options_source,feedback,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        openapi_with_schema = """openapi: 3.1.0
info:
  title: Demo
  version: 1.0.0
paths:
  /help:
    get:
      operationId: help.getContent
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  data:
                    type: object
                    properties:
                      title:
                        type: string
                      content:
                        type: string
"""
        # Valid response_fields passes
        actions_ok = header + (
            "PAGE-001,PAGE-001-E06,3:17,button,登录,click,navigate,/dashboard,NONE,,,,"
            "success:跳转首页,handleLogin,TEST-001,N/A,,,登录跳转\n"
            "PAGE-002,PAGE-002-E10,5:10,icon,帮助,click,api,,,help.getContent,data.title; data.content,,"
            "success:展示帮助,showHelp,TEST-002,N/A,,,帮助内容\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions_ok, openapi=openapi_with_schema)
            result = run_checker(Path(tmp), strict=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        # Unknown response_fields fails
        actions_bad_field = actions_ok.replace("data.title; data.content", "data.title; data.nonexistent_field")
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions_bad_field, openapi=openapi_with_schema)
            result = run_checker(Path(tmp), strict=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("nonexistent_field", result.stdout)

        # Missing response_fields on api action fails in strict mode when column exists
        actions_blank_field = actions_ok.replace("data.title; data.content", "")
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions_blank_field, openapi=openapi_with_schema)
            result = run_checker(Path(tmp), strict=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("requires `response_fields` binding", result.stdout)

        # NONE is allowed for void mutations
        actions_none = actions_ok.replace("data.title; data.content", "NONE")
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions_none, openapi=openapi_with_schema)
            result = run_checker(Path(tmp), strict=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_request_fields_cross_checked_against_openapi(self):
        header = (
            "page_id,element_id,figma_node_id,element_type,label,event,action_type,"
            "route,route_params,operation_id,request_fields,response_fields,options_source,feedback,handler,test_id,"
            "confirmation,approver,confirmed_at,notes\n"
        )
        openapi_with_req = """openapi: 3.1.0
info:
  title: Demo
  version: 1.0.0
paths:
  /groups:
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
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
                type: object
                properties:
                  data:
                    type: object
                    properties:
                      id:
                        type: integer
                      name:
                        type: string
                      type:
                        type: string
"""
        actions_ok = header + (
            "PAGE-001,PAGE-001-E06,3:17,button,登录,click,navigate,/dashboard,NONE,,,,,"
            "success:跳转首页,handleLogin,TEST-001,N/A,,,登录跳转\n"
            "PAGE-002,PAGE-002-E10,5:10,button,保存,click,api,,,saveGroup,id; name; type,data.id; data.name; data.type,,"
            "success:保存成功,confirmDialog,TEST-002,N/A,,,保存分组\n"
        )
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions_ok, openapi=openapi_with_req)
            result = run_checker(Path(tmp), strict=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

        # Undeclared request field (e.g. memo missing from GroupRequest) fails
        actions_bad = actions_ok.replace("id; name; type", "id; name; type; memo")
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions_bad, openapi=openapi_with_req)
            result = run_checker(Path(tmp), strict=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("memo", result.stdout)
            self.assertIn("requestBody schema", result.stdout)

        # Blank request_fields when column exists and OpenAPI declares requestBody fails in strict mode
        actions_blank = actions_ok.replace("id; name; type", "")
        with tempfile.TemporaryDirectory() as tmp:
            write_change(Path(tmp), actions=actions_blank, openapi=openapi_with_req)
            result = run_checker(Path(tmp), strict=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("request_fields", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
