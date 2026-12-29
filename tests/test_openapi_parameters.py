"""Tests for OpenAPI query/path parameter serialization, enum validation, and query field consistency."""
from __future__ import annotations

from pathlib import Path

from conftest import sample_change_ir, write_json, write_text
from digoo.analyzers.openapi import validate_openapi_contract
from digoo.analyzers.wiring import FieldConsistencyAnalyzer
from digoo.domain import GateStatus, RunContext
from digoo.gates import run_stage_gates
from digoo.storage import ir_store


def _base_200_response() -> dict:
    return {
        "200": {
            "content": {
                "application/json": {
                    "schema": {
                        "type": "object",
                        "properties": {
                            "code": {"type": "integer"},
                            "data": {
                                "type": "object",
                                "properties": {"id": {"type": "string"}},
                            },
                        },
                    }
                }
            }
        }
    }


def test_query_array_param_requires_explicit_style_and_boolean_explode(tmp_path: Path) -> None:
    oa = tmp_path / "missing_style.json"
    write_json(
        oa,
        {
            "openapi": "3.0.3",
            "paths": {
                "/questions": {
                    "get": {
                        "operationId": "listQuestions",
                        "parameters": [
                            {
                                "name": "questionType",
                                "in": "query",
                                "schema": {
                                    "type": "array",
                                    "items": {"type": "string", "enum": ["SINGLE", "MULTI"]},
                                },
                            },
                            {
                                "name": "difficulty",
                                "in": "query",
                                "style": "form",
                                "explode": "true",  # string instead of bool
                                "schema": {
                                    "type": "array",
                                    "items": {"type": "string", "enum": ["EASY", "HARD"]},
                                },
                            },
                            {
                                "name": "tags",
                                "in": "query",
                                "style": "csv",  # invalid OpenAPI 3 query style
                                "explode": False,
                                "schema": {"type": "array", "items": {"type": "string"}},
                            },
                            {
                                "name": "broken",
                                "in": "query",
                                "style": "form",
                                "explode": True,
                                "schema": {"type": "array", "items": {}},
                            },
                        ],
                        "responses": _base_200_response(),
                    }
                }
            },
        },
    )
    diags, ops = validate_openapi_contract(oa)
    codes_by_msg = [(d.code, d.message) for d in diags]
    assert any(c == "OPENAPI_ARRAY_PARAM_STYLE_MISSING" and "questionType" in m for c, m in codes_by_msg)
    assert any(c == "OPENAPI_ARRAY_PARAM_STYLE_MISSING" and "difficulty" in m for c, m in codes_by_msg)
    assert any(c == "OPENAPI_PARAM_STYLE_INVALID" and "tags" in m for c, m in codes_by_msg)
    assert any(c == "OPENAPI_UNTYPED_PARAMETER" and "broken" in m for c, m in codes_by_msg)
    assert {"questionType", "difficulty", "tags", "broken"} <= ops["listQuestions"]["query"]


def test_enum_validation_rejects_empty_non_list_and_duplicate_values(tmp_path: Path) -> None:
    oa = tmp_path / "bad_enums.json"
    write_json(
        oa,
        {
            "openapi": "3.0.3",
            "paths": {
                "/questions": {
                    "post": {
                        "operationId": "searchQuestions",
                        "parameters": [
                            {
                                "name": "questionType",
                                "in": "query",
                                "style": "form",
                                "explode": True,
                                "schema": {
                                    "type": "array",
                                    "items": {"type": "string", "enum": ["SINGLE", "SINGLE"]},
                                },
                            },
                            {
                                "name": "emptyParam",
                                "in": "query",
                                "schema": {"type": "string", "enum": []},
                            },
                        ],
                        "requestBody": {
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "type": "object",
                                        "properties": {
                                            "status": {"type": "string", "enum": "DRAFT"},
                                        },
                                    }
                                }
                            }
                        },
                        "responses": {
                            "200": {
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {
                                                "kind": {"type": "string", "enum": [1, 1]},
                                            },
                                        }
                                    }
                                }
                            }
                        },
                    }
                }
            },
        },
    )
    diags, _ = validate_openapi_contract(oa)
    enum_msgs = [d.message for d in diags if d.code == "OPENAPI_INVALID_ENUM"]
    assert len(enum_msgs) == 4
    assert any("questionType" in m and "SINGLE" in m for m in enum_msgs)
    assert any("emptyParam" in m for m in enum_msgs)
    assert any("requestBody.status" in m for m in enum_msgs)
    assert any("HTTP 200.kind" in m for m in enum_msgs)


def test_ref_parameters_path_override_and_yaml_valid_array_param(tmp_path: Path) -> None:
    oa = tmp_path / "good.json"
    write_json(
        oa,
        {
            "openapi": "3.0.3",
            "components": {
                "parameters": {
                    "QuestionType": {
                        "name": "questionType",
                        "in": "query",
                        "style": "form",
                        "explode": True,
                        "schema": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/QuestionTypeEnum"},
                        },
                    }
                },
                "schemas": {
                    "QuestionTypeEnum": {
                        "type": "string",
                        "enum": ["SINGLE_CHOICE", "MULTI_CHOICE", "TRUE_FALSE"],
                    }
                },
            },
            "paths": {
                "/questions": {
                    "parameters": [
                        {
                            "name": "questionType",
                            "in": "query",
                            "schema": {"type": "array", "items": {"type": "string"}},
                        }
                    ],
                    "get": {
                        "operationId": "listQuestions",
                        # Operation-level $ref overrides path-item parameter lacking style/explode
                        "parameters": [{"$ref": "#/components/parameters/QuestionType"}],
                        "responses": _base_200_response(),
                    },
                }
            },
        },
    )
    diags, ops = validate_openapi_contract(oa)
    assert diags == []
    assert ops["listQuestions"]["query"] == {"questionType"}

    oa_yaml = tmp_path / "good.yaml"
    write_text(
        oa_yaml,
        "openapi: 3.0.3\n"
        "paths:\n"
        "  /questions:\n"
        "    get:\n"
        "      operationId: listQuestions\n"
        "      parameters:\n"
        "        - name: questionType\n"
        "          in: query\n"
        "          style: form\n"
        "          explode: true\n"
        "          schema:\n"
        "            type: array\n"
        "            items:\n"
        "              type: string\n"
        "              enum: [SINGLE_CHOICE, MULTI_CHOICE]\n"
        "      responses:\n"
        "        '200':\n"
        "          content:\n"
        "            application/json:\n"
        "              schema:\n"
        "                type: object\n"
        "                properties:\n"
        "                  id:\n"
        "                    type: string\n",
    )
    diags_y, ops_y = validate_openapi_contract(oa_yaml)
    assert diags_y == []
    assert ops_y["listQuestions"]["query"] == {"questionType"}


def test_field_consistency_checks_business_query_params_and_ignores_pagination(tmp_path: Path) -> None:
    cid = "question-filter"
    ir = sample_change_ir(cid, has_frontend_ui=False, has_api=True)
    ir["field_mappings"] = [
        {"api_field": "id", "dto_field": "id", "db_column": "question.id"},
    ]
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "paths": {
                "/questions": {
                    "get": {
                        "operationId": "listQuestions",
                        "parameters": [
                            {"name": "page", "in": "query", "schema": {"type": "integer"}},
                            {"name": "pageSize", "in": "query", "schema": {"type": "integer"}},
                            {"name": "sort", "in": "query", "schema": {"type": "string"}},
                            {
                                "name": "questionType",
                                "in": "query",
                                "style": "form",
                                "explode": True,
                                "schema": {
                                    "type": "array",
                                    "items": {"type": "string", "enum": ["SINGLE", "MULTI"]},
                                },
                            },
                        ],
                        "responses": _base_200_response(),
                    }
                }
            },
        },
    )

    ctx = RunContext(root=tmp_path, change_id=cid, stage_id="07-detailed-design")
    design_diags = FieldConsistencyAnalyzer(mode="design").analyze(ctx)
    assert [d.code for d in design_diags] == ["FIELD_UNMAPPED_DESIGN"]
    assert "questionType" in design_diags[0].message

    # Once mapped in IR, design mode passes and code mode verifies DTO presence
    ir["field_mappings"].append(
        {"api_field": "questionType", "dto_field": "questionType", "db_column": "question.question_type"}
    )
    write_json(ir_store.change_ir_path(tmp_path, cid), ir)
    assert FieldConsistencyAnalyzer(mode="design").analyze(ctx) == []

    write_text(
        tmp_path / "backend/QuestionQuery.java",
        "public record QuestionQuery(String id) {}\n",
    )
    code_diags = FieldConsistencyAnalyzer(mode="code").analyze(RunContext(root=tmp_path, change_id=cid))
    assert any(d.code == "FIELD_DTO_MISSING" and "questionType" in d.message for d in code_diags)

    write_text(
        tmp_path / "backend/QuestionQuery.java",
        "public record QuestionQuery(String id, java.util.List<String> questionType) {}\n",
    )
    assert FieldConsistencyAnalyzer(mode="code").analyze(RunContext(root=tmp_path, change_id=cid)) == []


def test_openapi_schema_gate_blocks_missing_array_param_style(tmp_path: Path) -> None:
    cid = "gate-param-check"
    write_json(ir_store.change_ir_path(tmp_path, cid), sample_change_ir(cid, has_frontend_ui=False, has_api=True))
    write_json(
        tmp_path / f"changes/{cid}/api/openapi.json",
        {
            "openapi": "3.0.3",
            "paths": {
                "/questions": {
                    "get": {
                        "operationId": "listQuestions",
                        "parameters": [
                            {
                                "name": "questionType",
                                "in": "query",
                                "schema": {"type": "array", "items": {"type": "string"}},
                            }
                        ],
                        "responses": _base_200_response(),
                    }
                }
            },
        },
    )
    reports = run_stage_gates(RunContext(root=tmp_path, stage_id="07-detailed-design", change_id=cid))
    by_id = {r.gate_id: r for r in reports}
    assert by_id["openapi-schema"].status == GateStatus.FAIL
    assert any(d.code == "OPENAPI_ARRAY_PARAM_STYLE_MISSING" for d in by_id["openapi-schema"].diagnostics)
