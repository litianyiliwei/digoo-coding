"""Shared pytest helpers for Digoo v4 tests."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def write_json(path: Path, data: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def write_text(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def sample_domain_ir() -> dict[str, Any]:
    return {
        "project_name": "AgriDemo",
        "target_platforms": ["web", "backend"],
        "requirements_discovery": {
            "status": "CONFIRMED",
            "existing_materials": ["docs/input/product-brief.md"],
            "participants": ["product-owner"],
            "channel": "chat-interview",
            "summary": "Aligned on Farm Admin order checkout scope, data fields, and non-goals.",
            "clarified_topics": ["goals-and-scope", "roles", "core-flows", "data-and-rules", "target-platforms"],
            "questions_asked": [
                {
                    "question": "Which roles can create and view orders?",
                    "answer": "Only Farm Admin in phase 1.",
                    "source": "user",
                }
            ],
            "out_of_scope": ["Cross-border tax calculation"],
        },
        "competitor_research": {
            "status": "COMPLETED",
            "summary": "Benchmarked agricultural SaaS order workflows for status clarity and audit fields.",
            "products": [
                {
                    "name": "AgriCloud Demo",
                    "reference": "https://example.com/agricloud-orders",
                    "strengths": ["Clear status timeline"],
                    "gaps": ["No memo field on quick order"],
                    "takeaways": ["Include memo field in DO-001 and keep order creation single-step"],
                }
            ],
            "feature_matrix": [
                {
                    "capability": "Quick order entry",
                    "competitors": "AgriCloud Demo: 2-step form",
                    "our_decision": "Single-step creation with required crop_name (BR-001)",
                }
            ],
        },
        "roles": [{"id": "ROLE-001", "name": "Farm Admin", "permissions": ["order:create", "order:read"]}],
        "flows": [
            {
                "id": "FLOW-001",
                "name": "Order Checkout",
                "nodes": [{"id": "NODE-001", "role": "ROLE-001", "action": "Create order"}],
            }
        ],
        "data_objects": [
            {
                "id": "DO-001",
                "name": "Order",
                "owner": "orders-service",
                "evolution_policy": "COMPATIBLE_EXTEND",
                "fields": ["order_id", "crop_name", "memo"],
            }
        ],
        "business_rules": [
            {"id": "BR-001", "statement": "Order crop_name is required.", "data_objects": ["DO-001"]}
        ],
    }


def sample_development_mode(
    mode: str = "greenfield",
    *,
    reviewed_paths: list[str] | None = None,
) -> dict[str, Any]:
    doc: dict[str, Any] = {
        "mode": mode,
        "status": "CONFIRMED",
        "summary": (
            "Confirmed development on existing codebase after inspecting relevant modules."
            if mode == "existing"
            else "Confirmed greenfield development with no existing business code to preserve."
        ),
        "questions_asked": [
            {
                "question": "Is this greenfield development or based on existing code?",
                "answer": "Based on existing code." if mode == "existing" else "Greenfield development.",
                "source": "user",
            }
        ],
    }
    if mode == "existing":
        doc["codebase_understanding"] = {
            "status": "COMPLETED",
            "reviewed_paths": reviewed_paths or ["src/orders/", "src/router.ts"],
            "summary": "Reviewed existing module boundaries, routing, and data access conventions.",
            "key_findings": ["Orders service follows repository pattern"],
            "constraints": ["Preserve existing API response shape"],
        }
    return doc


def sample_baseline_manifest(status: str = "DRAFT") -> dict[str, Any]:
    return {
        "status": status,
        "development_mode": sample_development_mode("greenfield"),
        "tech_stack_selection": {
            "status": "CONFIRMED",
            "existing_stack": ["Python 3.11"],
            "summary": "Aligned with user on Python modular monolith and PostgreSQL.",
            "choices": [
                {
                    "layer": "backend",
                    "selection": "Python 3.11 + FastAPI",
                    "rationale": "Matches verified toolchain and generates OpenAPI schemas cleanly.",
                }
            ],
            "questions_asked": [
                {
                    "question": "Modular monolith or microservices for phase 1?",
                    "answer": "Modular monolith.",
                    "source": "user",
                }
            ],
        },
        "external_interfaces_review": {
            "status": "NONE",
            "reason": "Phase 1 demo uses only local PostgreSQL with no third-party integrations.",
        },
    }


def sample_roadmap_ir() -> dict[str, Any]:
    return {
        "changes": [
            {
                "id": "order-crud",
                "milestone": "M1",
                "title": "Order CRUD",
                "track": "full",
                "has_frontend_ui": True,
                "target_platforms": ["web", "backend"],
                "dependencies": [],
            },
            {
                "id": "order-analytics",
                "milestone": "M2",
                "title": "Order Analytics",
                "track": "full",
                "has_frontend_ui": False,
                "target_platforms": ["backend"],
                "dependencies": ["order-crud"],
            },
        ]
    }


def sample_prototype_consistency_review(change_id: str = "order-crud") -> dict[str, Any]:
    return {
        "status": "CONSISTENT",
        "checked_against": [
            f".digoo/ir/changes/{change_id}.json",
            f"changes/{change_id}/proposal.md",
            ".digoo/ir/domain.json",
        ],
        "summary": "Reconciled prototype against Stage 05/02 requirements across flows, fields, rules, states, and ACs; zero discrepancies remain.",
        "discrepancies": [],
    }


def sample_change_ir(
    change_id: str = "order-crud",
    *,
    has_frontend_ui: bool = True,
    has_api: bool = False,
) -> dict[str, Any]:
    has_ui = has_frontend_ui
    doc: dict[str, Any] = {
        "change_id": change_id,
        "title": "Order CRUD",
        "track": "full",
        "has_frontend_ui": has_ui,
        "has_api": has_api,
        "target_platforms": ["web", "backend"] if has_ui else ["backend"],
        "development_mode": sample_development_mode("greenfield"),
        "baseline_impact": {"classification": "NO_IMPACT", "notes": "Uses existing DO-001"},
        "data_object_refs": ["DO-001"],
        "business_rule_refs": ["BR-001"],
        "requirements_discovery": {
            "status": "CONFIRMED",
            "existing_materials": ["docs/product/requirements.md", "docs/input/order-crud-prd.md"],
            "participants": ["product-owner"],
            "channel": "chat-interview",
            "summary": "Confirmed Change scope, UI/API surface, and acceptance criteria with user.",
            "clarified_topics": ["scope", "edge-cases", "target-platforms", "acceptance-criteria"],
            "questions_asked": [
                {
                    "question": "Should order memo be optional when submitting?",
                    "answer": "Yes, crop_name is required and memo is optional.",
                    "source": "user",
                }
            ],
            "out_of_scope": ["Bulk CSV import"],
        },
        "competitor_research": {
            "status": "COMPLETED",
            "summary": "Reviewed similar order CRUD forms for inline validation and persistence UX.",
            "products": [
                {
                    "name": "AgriCloud Demo",
                    "reference": "https://example.com/agricloud-order-crud",
                    "strengths": ["Immediate persisted list refresh"],
                    "gaps": ["Lacks optional memo field"],
                    "takeaways": ["Refresh order list immediately after submit and persist memo"],
                }
            ],
        },
        "acceptance_criteria": [
            {"id": "AC-001", "description": "Admin creates an order and sees it persisted after reload."}
        ],
        "pages": [{"id": "PAGE-001", "platform": "web", "route": "/orders"}] if has_ui else [],
        "ui_actions": (
            [
                {
                    "id": "ACT-001",
                    "page_id": "PAGE-001",
                    "element_id": "page-init",
                    "element_type": "lifecycle",
                    "action_type": "query",
                    "handler": "loadOrders",
                    "operation_id": "listOrders",
                    "response_fields": ["cropName", "memo"],
                },
                {
                    "id": "ACT-002",
                    "page_id": "PAGE-001",
                    "element_id": "btn-submit",
                    "element_type": "button",
                    "action_type": "mutation",
                    "handler": "submitOrder",
                    "operation_id": "createOrder",
                    "request_fields": ["cropName", "memo"],
                },
            ]
            if has_ui
            else []
        ),
        "user_journeys": (
            [
                {
                    "id": "JRN-001",
                    "title": "Submit order and see persisted state",
                    "ac_ids": ["AC-001"],
                    "critical": True,
                    "entry_page": "PAGE-001",
                    "max_user_clicks": 1,
                    "steps": [
                        {
                            "step": 1,
                            "page_id": "PAGE-001",
                            "trigger_action_id": "ACT-002",
                            "expected_api_calls": ["createOrder"],
                        }
                    ],
                    "expected_terminal_state": "ORDER_SAVED",
                    "verified_by_tc_ids": ["TC-001"],
                }
            ]
            if has_ui
            else []
        ),
        "ux_deviations": [],
        "field_mappings": [
            {"api_field": "cropName", "db_column": "orders.crop_name", "dto_field": "cropName", "ui_field": "cropName"},
            {"api_field": "memo", "db_column": "orders.memo", "dto_field": "memo", "ui_field": "memo"},
        ],
        "slice": {"owned": ["src/orders/**"], "integration": ["src/router.ts"]},
        "test_cases": [
            {
                "id": "TC-001",
                "ac_ids": ["AC-001"],
                "level": "component" if has_ui else "integration",
                "polarity": "positive",
                "summary": "Create & reload order",
            }
        ],
    }
    if has_ui:
        doc["prototype_consistency_review"] = sample_prototype_consistency_review(change_id)
    return doc
