#!/usr/bin/env python3
"""Unit tests for network-layer mock route helpers in scripts/check-figma-layout.py.

Must pass without Playwright installed.
"""
from __future__ import annotations

import importlib.util
import io
import json
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
import digoo_workflow
from unittest import mock

SCRIPT_PATH = (Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-figma-layout.py")


def load_module():
    spec = importlib.util.spec_from_file_location("check_figma_layout", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MOD = load_module()


class FigmaLayoutMockTests(unittest.TestCase):
    def test_load_mock_routes_validates_schema(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)

            # Valid file with full and minimal routes
            valid_path = root / "valid.json"
            valid_path.write_text(
                json.dumps(
                    {
                        "routes": [
                            {
                                "url_pattern": "**/api/v1/orders*",
                                "method": "get",
                                "pages": ["PAGE-001"],
                                "required": True,
                                "status": 200,
                                "content_type": "application/json",
                                "body": {"items": [{"id": 1}]},
                            },
                            {
                                "url_pattern": "**/api/v1/health",
                            },
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            routes = MOD.load_mock_routes(valid_path)
            self.assertEqual(len(routes), 2)
            self.assertEqual(routes[0]["url_pattern"], "**/api/v1/orders*")
            self.assertEqual(routes[0]["method"], "GET")
            self.assertEqual(routes[0]["pages"], ["PAGE-001"])
            self.assertIs(routes[0]["required"], True)
            self.assertEqual(routes[0]["status"], 200)
            self.assertEqual(routes[0]["content_type"], "application/json")
            self.assertEqual(routes[0]["body"], {"items": [{"id": 1}]})

            # Defaults for minimal route
            self.assertEqual(routes[1]["url_pattern"], "**/api/v1/health")
            self.assertEqual(routes[1]["method"], "")
            self.assertEqual(routes[1]["pages"], [])
            self.assertIs(routes[1]["required"], False)
            self.assertEqual(routes[1]["status"], 200)
            self.assertEqual(routes[1]["content_type"], "application/json")
            self.assertEqual(routes[1]["body"], {})

            # Missing file -> Blocked
            with self.assertRaises(MOD.Blocked):
                MOD.load_mock_routes(root / "does-not-exist.json")

            # Malformed JSON -> Blocked
            bad_json = root / "bad.json"
            bad_json.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(MOD.Blocked):
                MOD.load_mock_routes(bad_json)

            # Invalid top-level / schema cases -> Blocked
            invalid_payloads = [
                [],
                {},
                {"routes": "not-a-list"},
                {"routes": ["not-a-dict"]},
                {"routes": [{}]},
                {"routes": [{"url_pattern": "   "}]},
                {"routes": [{"url_pattern": 123}]},
                {"routes": [{"url_pattern": "**/api", "required": "true"}]},
                {"routes": [{"url_pattern": "**/api", "required": 1}]},
                {"routes": [{"url_pattern": "**/api", "method": 42}]},
                {"routes": [{"url_pattern": "**/api", "pages": "PAGE-001"}]},
                {"routes": [{"url_pattern": "**/api", "pages": ["PAGE-1"]}]},
                {"routes": [{"url_pattern": "**/api", "status": "200"}]},
                {"routes": [{"url_pattern": "**/api", "status": True}]},
                {"routes": [{"url_pattern": "**/api", "content_type": 123}]},
            ]
            for idx, payload in enumerate(invalid_payloads):
                p = root / f"invalid-{idx}.json"
                p.write_text(json.dumps(payload), encoding="utf-8")
                with self.subTest(idx=idx, payload=payload):
                    with self.assertRaises(MOD.Blocked):
                        MOD.load_mock_routes(p)

    def test_match_mock_route_respects_method_pages_and_glob(self) -> None:
        routes = [
            {
                "url_pattern": "**/api/v1/orders/*",
                "method": "GET",
                "pages": ["PAGE-001"],
                "required": True,
                "status": 200,
                "content_type": "application/json",
                "body": {"id": 42},
            },
            {
                "url_pattern": "**/api/v1/orders/**",
                "method": "POST",
                "pages": ["PAGE-001", "PAGE-002"],
                "required": False,
                "status": 201,
                "content_type": "application/json",
                "body": {"ok": True},
            },
            {
                "url_pattern": "**/api/v1/profile*",
                "method": "",
                "pages": [],
                "required": False,
                "status": 200,
                "content_type": "application/json",
                "body": {"name": "Alice"},
            },
        ]

        # Exact match on page, case-insensitive method, single-segment *
        m = MOD.match_mock_route(
            routes, "http://localhost:5173/api/v1/orders/42", "get", "PAGE-001"
        )
        self.assertIsNotNone(m)
        self.assertEqual(m[0], 0)

        # Wrong page_id -> no match
        self.assertIsNone(
            MOD.match_mock_route(
                routes, "http://localhost:5173/api/v1/orders/42", "GET", "PAGE-002"
            )
        )

        # Wrong method -> no match
        self.assertIsNone(
            MOD.match_mock_route(
                routes, "http://localhost:5173/api/v1/orders/42", "DELETE", "PAGE-001"
            )
        )

        # Single * does not cross /; ** does cross /
        self.assertIsNone(
            MOD.match_mock_route(
                routes, "http://localhost:5173/api/v1/orders/42/items", "GET", "PAGE-001"
            )
        )
        m2 = MOD.match_mock_route(
            routes, "http://localhost:5173/api/v1/orders/42/items", "POST", "PAGE-002"
        )
        self.assertIsNotNone(m2)
        self.assertEqual(m2[0], 1)

        # Empty method and empty pages match any verb and any page, including query string
        m3 = MOD.match_mock_route(
            routes, "http://localhost:5173/api/v1/profile?expand=roles", "PUT", "PAGE-999"
        )
        self.assertIsNotNone(m3)
        self.assertEqual(m3[0], 2)

    def test_form_page_with_optional_route_does_not_fail_on_zero_requests(self) -> None:
        routes = [
            {
                "url_pattern": "**/api/v1/form/submit",
                "method": "POST",
                "pages": ["PAGE-003"],
                "required": False,
                "status": 200,
                "content_type": "application/json",
                "body": {"ok": True},
            }
        ]
        passed, warnings, summary = MOD.evaluate_mock_usage(
            routes, {}, ["PAGE-003"], require_api_requests=False
        )
        self.assertTrue(passed)
        self.assertEqual(
            warnings,
            ["mock_routes configured but 0 API requests matched across tested pages"],
        )
        self.assertEqual(summary["count"], 1)
        self.assertEqual(summary["matched_requests"], 0)
        self.assertEqual(summary["unmatched_required"], [])
        self.assertEqual(summary["warnings"], warnings)

    def test_required_route_unmatched_fails(self) -> None:
        routes = [
            {
                "url_pattern": "**/api/v1/orders",
                "method": "GET",
                "pages": ["PAGE-001"],
                "required": True,
                "status": 200,
                "content_type": "application/json",
                "body": {"items": []},
            }
        ]

        # Scoped to tested page and unmatched -> FAIL
        passed, warnings, summary = MOD.evaluate_mock_usage(
            routes, {}, ["PAGE-001"], require_api_requests=False
        )
        self.assertFalse(passed)
        self.assertEqual(summary["unmatched_required"], ["GET **/api/v1/orders"])
        self.assertEqual(summary["matched_requests"], 0)

        # Scoped to untouched page -> PASS (with 0-request warning)
        passed_other, warnings_other, summary_other = MOD.evaluate_mock_usage(
            routes, {}, ["PAGE-002"], require_api_requests=False
        )
        self.assertTrue(passed_other)
        self.assertEqual(summary_other["unmatched_required"], [])
        self.assertEqual(
            warnings_other,
            ["mock_routes configured but 0 API requests matched across tested pages"],
        )

        # Scoped to tested page and matched -> PASS without warnings
        passed_ok, warnings_ok, summary_ok = MOD.evaluate_mock_usage(
            routes, {0: 2}, ["PAGE-001"], require_api_requests=False
        )
        self.assertTrue(passed_ok)
        self.assertEqual(summary_ok["unmatched_required"], [])
        self.assertEqual(summary_ok["matched_requests"], 2)
        self.assertEqual(warnings_ok, [])

        # Global required route (pages=[]) unmatched on any tested page -> FAIL
        global_routes = [
            {
                "url_pattern": "**/api/v1/me",
                "method": "",
                "pages": [],
                "required": True,
                "status": 200,
                "content_type": "application/json",
                "body": {"id": 1},
            }
        ]
        passed_global, _, summary_global = MOD.evaluate_mock_usage(
            global_routes, {}, ["PAGE-005"], require_api_requests=False
        )
        self.assertFalse(passed_global)
        self.assertEqual(summary_global["unmatched_required"], ["**/api/v1/me"])

    def test_require_api_requests_flag_fails_when_zero_total_matches(self) -> None:
        routes = [
            {
                "url_pattern": "**/api/v1/orders",
                "method": "GET",
                "pages": [],
                "required": False,
                "status": 200,
                "content_type": "application/json",
                "body": {"items": []},
            }
        ]

        # 0 matches with require_api_requests=True -> FAIL
        passed, warnings, summary = MOD.evaluate_mock_usage(
            routes, {}, ["PAGE-001"], require_api_requests=True
        )
        self.assertFalse(passed)
        self.assertEqual(summary["matched_requests"], 0)
        self.assertEqual(summary["unmatched_required"], [])
        self.assertEqual(warnings, [])

        # >=1 match with require_api_requests=True -> PASS
        passed_ok, warnings_ok, summary_ok = MOD.evaluate_mock_usage(
            routes, {0: 1}, ["PAGE-001"], require_api_requests=True
        )
        self.assertTrue(passed_ok)
        self.assertEqual(summary_ok["matched_requests"], 1)
        self.assertEqual(warnings_ok, [])

    def test_main_playwright_route_wiring_and_report(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            design_dir = root / "openspec" / "changes" / "demo-change" / "design"
            design_dir.mkdir(parents=True, exist_ok=True)
            (design_dir / "figma-layout.csv").write_text(
                "page_id,route,element_id,figma_node_id,x,y,width,height,"
                "dom_selector,assert_geometry,assert_text,tolerance_px,"
                "text_content,font_size,font_weight,notes\n"
                "PAGE-001,/orders,EL-001,1:2,0,0,100,40,#title,Y,N,4,Orders,N/A,N/A,\n",
                encoding="utf-8",
            )
            mock_file = design_dir / "layout-mock-routes.json"
            mock_file.write_text(
                json.dumps(
                    {
                        "routes": [
                            {
                                "url_pattern": "**/api/v1/orders",
                                "method": "GET",
                                "pages": ["PAGE-001"],
                                "required": True,
                                "status": 200,
                                "content_type": "application/json",
                                "body": {"items": [{"id": 1}]},
                            },
                            {
                                "url_pattern": "**/api/v1/text",
                                "method": "GET",
                                "pages": ["PAGE-001"],
                                "required": False,
                                "status": 201,
                                "content_type": "text/plain",
                                "body": "plain-ok",
                            },
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            fulfilled: list[dict] = []
            continued: list[str] = []

            class FakeRequest:
                def __init__(self, url: str, method: str) -> None:
                    self.url = url
                    self.method = method

            class FakeRoute:
                def __init__(self, url: str, method: str) -> None:
                    self.request = FakeRequest(url, method)

                def fulfill(self, **kwargs) -> None:
                    fulfilled.append({"url": self.request.url, **kwargs})

                def continue_(self) -> None:
                    continued.append(self.request.url)

            class FakeLocator:
                @property
                def first(self):
                    return self

                def count(self) -> int:
                    return 1

                def bounding_box(self) -> dict:
                    return {"x": 0.0, "y": 0.0, "width": 100.0, "height": 40.0}

            class FakePage:
                def __init__(self, requests_to_fire: list[tuple[str, str]]) -> None:
                    self._handler = None
                    self._requests = requests_to_fire

                def route(self, pattern: str, handler) -> None:
                    assert pattern == "**/*"
                    self._handler = handler

                def goto(self, url: str, wait_until: str = "") -> None:
                    if self._handler is not None:
                        for req_url, req_method in self._requests:
                            self._handler(FakeRoute(req_url, req_method))

                def locator(self, selector: str) -> FakeLocator:
                    return FakeLocator()

            def make_fake_pw(requests_to_fire: list[tuple[str, str]]):
                class FakeContext:
                    def new_page(self) -> FakePage:
                        return FakePage(requests_to_fire)

                    def close(self) -> None:
                        pass

                class FakeBrowser:
                    def new_context(self, **kwargs) -> FakeContext:
                        return FakeContext()

                    def close(self) -> None:
                        pass

                class FakeChromium:
                    def launch(self) -> FakeBrowser:
                        return FakeBrowser()

                class FakePW:
                    chromium = FakeChromium()

                    def __enter__(self):
                        return self

                    def __exit__(self, *args):
                        return False

                pw_mod = types.ModuleType("playwright")
                sync_mod = types.ModuleType("playwright.sync_api")
                sync_mod.sync_playwright = lambda: FakePW()
                pw_mod.sync_api = sync_mod
                return {"playwright": pw_mod, "playwright.sync_api": sync_mod}

            # Case 1: required route matched + string body + unmatched static asset -> PASS (exit 0)
            fake_modules = make_fake_pw(
                [
                    ("http://localhost:5173/api/v1/orders", "GET"),
                    ("http://localhost:5173/api/v1/text", "GET"),
                    ("http://localhost:5173/assets/app.js", "GET"),
                ]
            )
            out_buf = io.StringIO()
            with (
                mock.patch.object(MOD, "ROOT", root),
                mock.patch.dict(sys.modules, fake_modules),
                mock.patch.object(
                    sys,
                    "argv",
                    [
                        "check-figma-layout.py",
                        "--change",
                        "demo-change",
                        "--base-url",
                        "http://localhost:5173",
                    ],
                ),
                redirect_stdout(out_buf),
            ):
                with self.assertRaises(SystemExit) as cm:
                    MOD.main()
            self.assertEqual(cm.exception.code, 0)
            self.assertEqual(len(fulfilled), 2)
            self.assertEqual(fulfilled[0]["body"], '{"items": [{"id": 1}]}')
            self.assertEqual(fulfilled[1]["body"], "plain-ok")
            self.assertEqual(fulfilled[1]["status"], 201)
            self.assertEqual(continued, ["http://localhost:5173/assets/app.js"])

            report = json.loads(
                (design_dir / "evidence" / "figma-layout-check.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(report["result"], "PASS")
            self.assertEqual(
                report["mock_routes"]["file"],
                "openspec/changes/demo-change/design/layout-mock-routes.json",
            )
            self.assertEqual(report["mock_routes"]["count"], 2)
            self.assertEqual(report["mock_routes"]["matched_requests"], 2)
            self.assertEqual(report["mock_routes"]["unmatched_required"], [])

            # Case 2: required route NOT matched -> FAIL (exit 1)
            fake_modules_empty = make_fake_pw([])
            out_buf2 = io.StringIO()
            with (
                mock.patch.object(MOD, "ROOT", root),
                mock.patch.dict(sys.modules, fake_modules_empty),
                mock.patch.object(
                    sys,
                    "argv",
                    [
                        "check-figma-layout.py",
                        "--change",
                        "demo-change",
                        "--base-url",
                        "http://localhost:5173",
                    ],
                ),
                redirect_stdout(out_buf2),
            ):
                with self.assertRaises(SystemExit) as cm2:
                    MOD.main()
            self.assertEqual(cm2.exception.code, 1)
            report2 = json.loads(
                (design_dir / "evidence" / "figma-layout-check.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(report2["result"], "FAIL")
            self.assertEqual(
                report2["mock_routes"]["unmatched_required"],
                ["GET **/api/v1/orders"],
            )

            # Case 3: explicit --mock-routes pointing to missing file -> BLOCKED (exit 2)
            err_buf = io.StringIO()
            with (
                mock.patch.object(MOD, "ROOT", root),
                mock.patch.object(
                    sys,
                    "argv",
                    [
                        "check-figma-layout.py",
                        "--change",
                        "demo-change",
                        "--base-url",
                        "http://localhost:5173",
                        "--mock-routes",
                        "missing.json",
                    ],
                ),
                redirect_stderr(err_buf),
            ):
                with self.assertRaises(SystemExit) as cm3:
                    MOD.main()
            self.assertEqual(cm3.exception.code, 2)
            self.assertIn("BLOCKED:", err_buf.getvalue())

    def test_check_route_redirect_detects_silent_redirects(self) -> None:
        self.assertIsNone(
            MOD.check_route_redirect("/system/organization", "http://localhost:5173/system/organization")
        )
        self.assertIsNone(
            MOD.check_route_redirect("/system/organization", "http://localhost:5173/system/organization?tab=1")
        )
        self.assertIsNone(
            MOD.check_route_redirect("#/pages/system/login", "http://localhost:5174/#/pages/system/login")
        )
        msg = MOD.check_route_redirect("/system/organization", "http://localhost:5173/dashboard")
        self.assertIsNotNone(msg)
        self.assertIn("/dashboard", msg)
        hash_msg = MOD.check_route_redirect("#/pages/system/staff", "http://localhost:5174/#/pages/system/login")
        self.assertIsNotNone(hash_msg)
        self.assertIn("pages/system/login", hash_msg)

    def test_parse_auth_payload_supports_generic_storage_and_headers(self) -> None:
        parsed = MOD.parse_auth_payload(
            json.dumps({
                "localStorage": {"auth_token": "tok-1"},
                "sessionStorage": {"tenant": "t1"},
                "extraHTTPHeaders": {"X-Custom": "v1"},
            })
        )
        self.assertEqual(parsed["localStorage"], {"auth_token": "tok-1"})
        self.assertEqual(parsed["sessionStorage"], {"tenant": "t1"})
        self.assertEqual(parsed["extraHTTPHeaders"], {"X-Custom": "v1"})

        with self.assertRaises(MOD.Blocked):
            MOD.parse_auth_payload("not-json")
        with self.assertRaises(MOD.Blocked):
            MOD.parse_auth_payload(json.dumps({"localStorage": ["bad"]}))

    def test_activate_row_trigger_opens_and_dismisses_modals(self) -> None:
        events: list[str] = []

        class _FakeLocator:
            def __init__(self, selector: str, present: bool) -> None:
                self._selector = selector
                self._present = present

            @property
            def first(self):
                return self

            def count(self) -> int:
                return 1 if self._present else 0

            def click(self) -> None:
                events.append(f"click:{self._selector}")

        class _FakeKeyboard:
            def press(self, key: str) -> None:
                events.append(f"key:{key}")

        class _FakePage:
            def __init__(self, existing: set[str]) -> None:
                self._existing = existing
                self.keyboard = _FakeKeyboard()

            def locator(self, sel: str):
                return _FakeLocator(sel, sel in self._existing)

            def wait_for_timeout(self, ms: int) -> None:
                events.append(f"wait:{ms}")

        page = _FakePage({"#gm-add", "#mask-add .x", "#gm-edit"})
        # Open modal via trigger_selector
        act, dis, err = MOD.activate_row_trigger(page, "#gm-add", "#mask-add .x", "", "")
        self.assertIsNone(err)
        self.assertEqual(act, "#gm-add")
        self.assertEqual(dis, "#mask-add .x")
        self.assertEqual(events, ["click:#gm-add", "wait:150"])

        # Same trigger stays open without re-clicking
        events.clear()
        act, dis, err = MOD.activate_row_trigger(page, "#gm-add", "#mask-add .x", act, dis)
        self.assertIsNone(err)
        self.assertEqual(events, [])

        # Switching to another modal dismisses previous modal first
        act, dis, err = MOD.activate_row_trigger(page, "#gm-edit", "", act, dis)
        self.assertIsNone(err)
        self.assertEqual(act, "#gm-edit")
        self.assertEqual(events, ["click:#mask-add .x", "wait:100", "click:#gm-edit", "wait:150"])

        # Missing trigger fails cleanly
        events.clear()
        act, dis, err = MOD.activate_row_trigger(page, "#missing-btn", "", "", "")
        self.assertIsNotNone(err)
        self.assertIn("#missing-btn", err)


if __name__ == "__main__":
    unittest.main()
