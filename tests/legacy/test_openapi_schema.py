#!/usr/bin/env python3
"""Regression tests for scripts/check-openapi-schema.py."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
import digoo_workflow

CHECKER = (Path(digoo_workflow.__file__).resolve().parent / "scripts" / "check-openapi-schema.py")


def load_module():
    spec = importlib.util.spec_from_file_location("check_openapi_schema", CHECKER)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


VALID_YAML = """openapi: 3.1.0
info:
  title: Order API
  version: 1.0.0
paths:
  /orders:
    get:
      operationId: order.list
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
                    type: object
                    properties:
                      total:
                        type: integer
                      items:
                        type: array
                        items:
                          $ref: '#/components/schemas/OrderItem'
  /orders/{id}:
    delete:
      operationId: order.delete
      responses:
        '204':
          description: deleted
  /orders/export:
    get:
      operationId: order.export
      responses:
        '200':
          description: file
          content:
            application/octet-stream:
              schema:
                type: string
                format: binary
components:
  schemas:
    OrderItem:
      type: object
      properties:
        order_id:
          type: string
        status:
          type: string
"""


def run_cli(spec_path: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(CHECKER), str(spec_path)],
        capture_output=True,
        text=True,
    )


class OpenApiSchemaTests(unittest.TestCase):
    def test_valid_yaml_passes_cli_and_stdlib_parser(self):
        mod = load_module()
        doc = mod.parse_openapi_text(VALID_YAML, force_stdlib=True)
        errors, op_count, skipped = mod.validate_openapi_doc(doc)
        self.assertFalse(skipped)
        self.assertEqual(op_count, 3)
        self.assertEqual(errors, [])

        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "openapi.yaml"
            spec.write_text(VALID_YAML, encoding="utf-8")
            res = run_cli(spec)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("passed", res.stdout)

            fields = mod.extract_operation_response_fields(spec)
            full_paths, leaf_names = fields["order.list"]
            self.assertIn("data.items.order_id", full_paths)
            self.assertIn("data.total", full_paths)
            self.assertIn("order_id", leaf_names)

    def test_api_scope_none_skips(self):
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "openapi.yaml"
            spec.write_text("openapi: 3.1.0\nx-api-scope: none\npaths: {}\n", encoding="utf-8")
            res = run_cli(spec)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("skipped", res.stdout)

    def test_bare_object_response_fails(self):
        bad = """openapi: 3.1.0
paths:
  /items:
    get:
      operationId: items.list
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
                type: object
"""
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "openapi.yaml"
            spec.write_text(bad, encoding="utf-8")
            res = run_cli(spec)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("field-level `properties`", res.stdout)

    def test_nested_envelope_data_bare_object_fails(self):
        bad = """openapi: 3.1.0
paths:
  /items:
    get:
      operationId: items.get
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
                    type: object
"""
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "openapi.yaml"
            spec.write_text(bad, encoding="utf-8")
            res = run_cli(spec)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("$.data", res.stdout)

    def test_array_items_untyped_object_fails(self):
        bad = """openapi: 3.1.0
paths:
  /items:
    get:
      operationId: items.list
      responses:
        '200':
          description: ok
          content:
            application/json:
              schema:
                type: array
                items:
                  type: object
"""
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "openapi.yaml"
            spec.write_text(bad, encoding="utf-8")
            res = run_cli(spec)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("$[]", res.stdout)

    def test_additional_properties_without_opt_in_fails_and_opt_in_passes(self):
        mod = load_module()
        bad = {
            "openapi": "3.1.0",
            "paths": {
                "/kv": {
                    "get": {
                        "operationId": "kv.get",
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "additionalProperties": True,
                                        }
                                    }
                                },
                            }
                        },
                    }
                }
            },
        }
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "openapi.json"
            spec.write_text(json.dumps(bad), encoding="utf-8")
            res = run_cli(spec)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)

            bad["paths"]["/kv"]["get"]["responses"]["200"]["content"]["application/json"]["schema"][
                "x-allow-dynamic-map"
            ] = True
            spec.write_text(json.dumps(bad), encoding="utf-8")
            res2 = run_cli(spec)
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
            self.assertEqual(mod.validate_openapi_doc(bad)[0], [])

    def test_missing_2xx_content_fails(self):
        bad = """openapi: 3.1.0
paths:
  /ping:
    get:
      operationId: sys.ping
      responses:
        '200':
          description: ok
"""
        with tempfile.TemporaryDirectory() as tmp:
            spec = Path(tmp) / "openapi.yaml"
            spec.write_text(bad, encoding="utf-8")
            res = run_cli(spec)
            self.assertEqual(res.returncode, 1, res.stdout + res.stderr)
            self.assertIn("must declare `content`", res.stdout)


if __name__ == "__main__":
    unittest.main()
