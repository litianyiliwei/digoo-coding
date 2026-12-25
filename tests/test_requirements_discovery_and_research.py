"""Tests for Stage 02 and Stage 05 user requirements communication and competitor research gates."""
from __future__ import annotations

from pathlib import Path

import pytest

from conftest import (
    sample_baseline_manifest,
    sample_change_ir,
    sample_domain_ir,
    sample_roadmap_ir,
    write_json,
    write_text,
)
from digoo.cli.init_cmd import init_project
from digoo.domain import TransitionError
from digoo.engine import context as ctx_engine
from digoo.engine import dag
from digoo.spec import load_workflow_spec
from digoo.storage import ir_store


def test_workflow_spec_declares_discovery_and_research_inputs_and_guidance() -> None:
    spec = load_workflow_spec()
    s02 = spec.stages_by_id["02-requirements"]
    s05 = spec.stages_by_id["05-feature-spec"]

    s02_refs = next(i for i in s02.inputs if i.path == "external:reference-sources")
    assert s02_refs.required is True
    assert any("requirements_discovery" in g for g in s02.guidance)
    assert any("existing_materials" in g for g in s02.guidance)
    assert any("competitor_research" in g for g in s02.guidance)

    assert any(i.path == "external:user-clarifications" for i in s05.inputs)
    assert any(i.path == "external:reference-sources" for i in s05.inputs)
    assert any("requirements_discovery" in g for g in s05.guidance)
    assert any("existing_materials" in g for g in s05.guidance)
    assert any("competitor_research" in g for g in s05.guidance)
    assert spec.validate_io_closure() == []


def test_stage02_domain_ir_enforces_discovery_and_competitor_research(tmp_path: Path) -> None:
    # Missing both blocks -> fail closed
    dom = sample_domain_ir()
    del dom["requirements_discovery"]
    del dom["competitor_research"]
    write_json(ir_store.domain_ir_path(tmp_path), dom)
    codes = {d.code for d in ir_store.validate_domain_ir(tmp_path)}
    assert {"IR_DISCOVERY_MISSING", "IR_COMPETITOR_RESEARCH_MISSING"} <= codes

    # Unconfirmed discovery + empty Q&A + missing answer + malformed existing_materials
    dom_bad_disc = sample_domain_ir()
    dom_bad_disc["requirements_discovery"] = {
        "status": "DRAFT",
        "existing_materials": [""],
        "summary": "",
        "questions_asked": [{"question": "Who approves?", "answer": ""}],
    }
    write_json(ir_store.domain_ir_path(tmp_path), dom_bad_disc)
    disc_codes = {d.code for d in ir_store.validate_domain_ir(tmp_path)}
    assert {
        "IR_DISCOVERY_UNCONFIRMED",
        "IR_DISCOVERY_FIELD_INVALID",
        "IR_DISCOVERY_SUMMARY_MISSING",
        "IR_DISCOVERY_QUESTION_INVALID",
    } <= disc_codes

    # Invalid competitor research: COMPLETED missing product ref & takeaways
    dom_bad_comp = sample_domain_ir()
    dom_bad_comp["competitor_research"] = {
        "status": "COMPLETED",
        "summary": "Checked one app.",
        "products": [{"name": "FooApp", "reference": "", "takeaways": []}],
    }
    write_json(ir_store.domain_ir_path(tmp_path), dom_bad_comp)
    comp_codes = {d.code for d in ir_store.validate_domain_ir(tmp_path)}
    assert {"IR_COMPETITOR_PRODUCT_INCOMPLETE", "IR_COMPETITOR_PRODUCT_TAKEAWAYS_MISSING"} <= comp_codes

    # NOT_APPLICABLE without reason -> error; with reason -> valid
    dom_na_bad = sample_domain_ir()
    dom_na_bad["competitor_research"] = {"status": "NOT_APPLICABLE", "reason": ""}
    write_json(ir_store.domain_ir_path(tmp_path), dom_na_bad)
    assert "IR_COMPETITOR_RESEARCH_REASON_MISSING" in {d.code for d in ir_store.validate_domain_ir(tmp_path)}

    dom_na_ok = sample_domain_ir()
    dom_na_ok["competitor_research"] = {
        "status": "NOT_APPLICABLE",
        "reason": "Internal hardware telemetry protocol with no comparable commercial product.",
    }
    write_json(ir_store.domain_ir_path(tmp_path), dom_na_ok)
    assert ir_store.validate_domain_ir(tmp_path) == []

    # Placeholder rejection
    dom_todo = sample_domain_ir()
    dom_todo["requirements_discovery"]["summary"] = "TBD after call"
    write_json(ir_store.domain_ir_path(tmp_path), dom_todo)
    assert "IR_PLACEHOLDER" in {d.code for d in ir_store.validate_domain_ir(tmp_path)}


def test_stage05_enforces_discovery_and_research_while_micro_stage07_stays_compatible(tmp_path: Path) -> None:
    cid = "feat-orders"
    ch = sample_change_ir(cid, has_frontend_ui=False)
    del ch["requirements_discovery"]
    del ch["competitor_research"]
    write_json(ir_store.change_ir_path(tmp_path, cid), ch)

    # Stage 05 (requirements phase) MUST fail closed
    req_codes = {d.code for d in ir_store.validate_change_ir(tmp_path, cid, phase="requirements")}
    assert {"IR_DISCOVERY_MISSING", "IR_COMPETITOR_RESEARCH_MISSING"} <= req_codes

    # Micro track Stage 07 (design phase) does not force Stage 05 blocks when absent
    des_codes = {d.code for d in ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)}
    assert "IR_DISCOVERY_MISSING" not in des_codes
    assert "IR_COMPETITOR_RESEARCH_MISSING" not in des_codes

    # If provided on design phase, malformed blocks are still caught
    ch_bad = sample_change_ir(cid, has_frontend_ui=False)
    ch_bad["competitor_research"] = {"status": "MAYBE"}
    write_json(ir_store.change_ir_path(tmp_path, cid), ch_bad)
    assert "IR_COMPETITOR_RESEARCH_STATUS" in {
        d.code for d in ir_store.validate_change_ir(tmp_path, cid, phase="design", has_frontend_ui=False)
    }

    # NOT_APPLICABLE works cleanly for internal/technical-only Changes
    ch_na = sample_change_ir(cid, has_frontend_ui=False)
    ch_na["competitor_research"] = {
        "status": "NOT_APPLICABLE",
        "reason": "Internal database index tuning; no user-facing workflow.",
    }
    write_json(ir_store.change_ir_path(tmp_path, cid), ch_na)
    assert ir_store.validate_change_ir(tmp_path, cid, phase="requirements") == []


def test_context_preflight_markdown_render_and_handoff_for_stages_02_and_05(tmp_path: Path) -> None:
    init_project(tmp_path, project_name="DiscoveryApp", track="full")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    # Before authoring domain.json, Stage 02 context warns about BOTH user communication & competitor research
    ctx02_before = ctx_engine.build_stage_context(tmp_path, "02")
    assert "requirements_discovery" in ctx02_before["preflight_warning"]
    assert "existing_materials" in ctx02_before["preflight_warning"]
    assert "competitor_research" in ctx02_before["preflight_warning"]
    assert "PREFLIGHT_WARNING=" in ctx_engine.format_stage_context_text(ctx02_before)

    # Missing discovery blocks finish_stage("02")
    bad_dom = sample_domain_ir()
    del bad_dom["requirements_discovery"]
    write_json(ir_store.domain_ir_path(tmp_path), bad_dom)
    ir_store.render_markdown_views(tmp_path)
    with pytest.raises(TransitionError, match="ir-domain"):
        dag.finish_stage(tmp_path, "02", summary="try without discovery")

    # Complete domain.json clears warning, renders sections, and populates handoff report
    write_json(ir_store.domain_ir_path(tmp_path), sample_domain_ir())
    ir_store.render_markdown_views(tmp_path)
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "02")
    req_md = (tmp_path / "docs/product/requirements.md").read_text(encoding="utf-8")
    assert "## Requirements Discovery" in req_md
    assert "Existing Materials Reviewed" in req_md
    assert "docs/input/product-brief.md" in req_md
    assert "## Competitor Research" in req_md
    assert "AgriCloud Demo" in req_md

    res02 = dag.finish_stage(tmp_path, "02", summary="Discovery & research confirmed")
    handoff02 = (tmp_path / res02["handoff_report"]).read_text(encoding="utf-8")
    assert "## Discovery & Competitor Research" in handoff02
    assert "AgriCloud Demo" in handoff02
    dag.approve(tmp_path, "02", approver="alice", transition=True)

    # Advance to Stage 05 and test Change scaffold + preflight + proposal render + handoff
    # Advance to Stage 03 and verify tech stack alignment preflight + blocking gate + handoff summary
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nClean.\n")
    ctx03_before = ctx_engine.build_stage_context(tmp_path, "03")
    assert "tech_stack_selection" in ctx03_before["preflight_warning"]
    assert "existing_stack" in ctx03_before["preflight_warning"]

    write_json(tmp_path / "docs/architecture/baseline-manifest.json", {"status": "DRAFT"})
    with pytest.raises(TransitionError, match="architecture-baseline"):
        dag.finish_stage(tmp_path, "03", summary="try without tech stack alignment")

    write_json(tmp_path / "docs/architecture/baseline-manifest.json", sample_baseline_manifest())
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "03")
    res03 = dag.finish_stage(tmp_path, "03", summary="ok")
    handoff03 = (tmp_path / res03["handoff_report"]).read_text(encoding="utf-8")
    assert "## Tech Stack Selection" in handoff03
    assert "FastAPI" in handoff03
    dag.approve(tmp_path, "03", approver="alice", transition=True)
    write_json(ir_store.roadmap_ir_path(tmp_path), sample_roadmap_ir())
    ir_store.render_markdown_views(tmp_path)
    dag.finish_stage(tmp_path, "04", summary="ok")
    dag.approve(tmp_path, "04", approver="alice", transition=True)

    dag.start_change(tmp_path, "order-crud")
    ctx05_before = ctx_engine.build_stage_context(tmp_path, "05", change_id="order-crud")
    assert "requirements_discovery" in ctx05_before["preflight_warning"]
    assert "competitor_research" in ctx05_before["preflight_warning"]

    ch_na = sample_change_ir("order-crud", has_frontend_ui=True)
    ch_na["competitor_research"] = {
        "status": "NOT_APPLICABLE",
        "reason": "Internal workflow already benchmarked in Stage 02 domain.json.",
    }
    write_json(ir_store.change_ir_path(tmp_path, "order-crud"), ch_na)
    ir_store.render_markdown_views(tmp_path, change_id="order-crud")
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "05", change_id="order-crud")

    prop_md = (tmp_path / "changes/order-crud/proposal.md").read_text(encoding="utf-8")
    assert "## Requirements Discovery" in prop_md
    assert "Existing Materials Reviewed" in prop_md
    assert "docs/input/order-crud-prd.md" in prop_md
    assert "## Competitor Research" in prop_md
    assert "NOT_APPLICABLE" in prop_md

    res05 = dag.finish_stage(tmp_path, "05", change_id="order-crud", summary="Change requirements confirmed")
    handoff05 = (tmp_path / res05["handoff_report"]).read_text(encoding="utf-8")
    assert "## Discovery & Competitor Research" in handoff05
    assert "NOT_APPLICABLE" in handoff05


def test_stage03_tech_stack_selection_validation() -> None:
    assert "ARCH_TECH_STACK_MISSING" in {
        d.code for d in ir_store.validate_tech_stack_selection(None, required=True)
    }
    bad = {
        "status": "DRAFT",
        "existing_stack": [""],
        "summary": "",
        "choices": [{"layer": "backend", "selection": "FastAPI", "rationale": ""}],
        "questions_asked": [{"question": "DB?", "answer": ""}],
    }
    codes = {d.code for d in ir_store.validate_tech_stack_selection(bad, required=True)}
    assert {
        "ARCH_TECH_STACK_UNCONFIRMED",
        "ARCH_TECH_STACK_FIELD_INVALID",
        "ARCH_TECH_STACK_SUMMARY_MISSING",
        "ARCH_TECH_STACK_CHOICE_INVALID",
        "ARCH_TECH_STACK_QUESTION_INVALID",
    } <= codes

    todo = sample_baseline_manifest()["tech_stack_selection"]
    todo["summary"] = "PENDING decision"
    assert "IR_PLACEHOLDER" in {d.code for d in ir_store.validate_tech_stack_selection(todo, required=True)}

    assert ir_store.validate_tech_stack_selection(sample_baseline_manifest()["tech_stack_selection"], required=True) == []


def test_external_interfaces_review_stage03_and_stage07_closure(tmp_path: Path) -> None:
    spec = load_workflow_spec()
    s03 = spec.stages_by_id["03-architecture"]
    s07 = spec.stages_by_id["07-detailed-design"]
    assert any(i.path == "external:external-interface-materials" for i in s03.inputs)
    assert any(i.path == "external:external-interface-materials" for i in s07.inputs)
    assert spec.validate_io_closure() == []

    # Validator rules
    assert "EXT_IFACE_REVIEW_MISSING" in {
        d.code for d in ir_store.validate_external_interfaces_review(None, rel="x.json", required=True, allow_defer=True)
    }
    assert "EXT_IFACE_REVIEW_STATUS" in {
        d.code
        for d in ir_store.validate_external_interfaces_review(
            {"status": "DEFERRED_TO_STAGE_07", "reason": "wait"},
            rel="x.json",
            required=True,
            allow_defer=False,
        )
    }
    assert "EXT_IFACE_REVIEW_REASON_MISSING" in {
        d.code
        for d in ir_store.validate_external_interfaces_review(
            {"status": "NONE", "reason": ""}, rel="x.json", required=True, allow_defer=True
        )
    }
    bad_confirmed = {
        "status": "CONFIRMED",
        "existing_materials": [""],
        "summary": "",
        "materials": [{"name": "Payment API", "reference": ""}],
        "questions_asked": [{"question": "Sandbox?", "answer": ""}],
    }
    assert {
        "EXT_IFACE_REVIEW_FIELD_INVALID",
        "EXT_IFACE_REVIEW_SUMMARY_MISSING",
        "EXT_IFACE_MATERIAL_INVALID",
        "EXT_IFACE_QUESTION_INVALID",
    } <= {
        d.code
        for d in ir_store.validate_external_interfaces_review(
            bad_confirmed, rel="x.json", required=True, allow_defer=False
        )
    }

    # Stage 03 DEFERRED_TO_STAGE_07 -> Stage 07 preflight warning & hard block until confirmed
    init_project(tmp_path, project_name="ExtIfaceDemo", track="standard")
    write_text(tmp_path / "docs/project/toolchain-report.md", "# Toolchain\nPython 3.11\n")
    dag.finish_stage(tmp_path, "01", summary="ok")
    dag.approve(tmp_path, "01", approver="alice", transition=True)

    deferred_manifest = sample_baseline_manifest()
    deferred_manifest["external_interfaces_review"] = {
        "status": "DEFERRED_TO_STAGE_07",
        "reason": "Third-party payment provider contract will be finalized per Change in Stage 07.",
    }
    write_text(tmp_path / "docs/architecture/architecture.md", "# Arch\nModular monolith.\n")
    write_json(tmp_path / "docs/architecture/baseline-manifest.json", deferred_manifest)
    res03 = dag.finish_stage(tmp_path, "03", summary="Deferred external interfaces to Stage 07")
    handoff03 = (tmp_path / res03["handoff_report"]).read_text(encoding="utf-8")
    assert "## External Interface Materials" in handoff03
    assert "DEFERRED_TO_STAGE_07" in handoff03
    dag.approve(tmp_path, "03", approver="alice", transition=True)

    dag.start_change(tmp_path, "pay-flow")
    ch = sample_change_ir("pay-flow", has_frontend_ui=False)
    write_json(ir_store.change_ir_path(tmp_path, "pay-flow"), ch)
    ir_store.render_markdown_views(tmp_path, change_id="pay-flow")
    dag.finish_stage(tmp_path, "05", change_id="pay-flow", summary="Spec ready")
    dag.approve(tmp_path, "05", change_id="pay-flow", approver="alice", transition=True)

    # Context warns on Stage 07 and gate blocks because Stage 03 deferred confirmation
    ctx07_warn = ctx_engine.build_stage_context(tmp_path, "07", change_id="pay-flow")
    assert "external_interfaces_review" in ctx07_warn["preflight_warning"]
    assert "EXT_IFACE_REVIEW_MISSING" in {
        d.code for d in ir_store.validate_change_ir(tmp_path, "pay-flow", phase="design", has_frontend_ui=False)
    }

    # Confirming external interface materials clears warning, passes gate, renders design.md & handoff report
    ch["external_interfaces"] = [
        {"id": "EXT-PAY", "provider": "Stripe", "contract_url": "https://docs.stripe.com/api", "sandbox": "yes", "test_double": "MockPayClient"}
    ]
    ch["external_interfaces_review"] = {
        "status": "CONFIRMED",
        "existing_materials": ["docs/integrations/stripe-notes.md"],
        "summary": "Confirmed Stripe API version, webhook HMAC secret, and test mode credentials.",
        "materials": [
            {"name": "Stripe API", "reference": "https://docs.stripe.com/api", "auth_or_env": "STRIPE_SECRET_KEY (test mode)"}
        ],
        "questions_asked": [
            {"question": "Are test-mode webhook secrets provisioned?", "answer": "Yes, in CI secrets.", "source": "user"}
        ],
    }
    write_json(ir_store.change_ir_path(tmp_path, "pay-flow"), ch)
    ir_store.render_markdown_views(tmp_path, change_id="pay-flow")
    assert "preflight_warning" not in ctx_engine.build_stage_context(tmp_path, "07", change_id="pay-flow")
    assert ir_store.validate_change_ir(tmp_path, "pay-flow", phase="design", has_frontend_ui=False) == []

    design_md = (tmp_path / "changes/pay-flow/design.md").read_text(encoding="utf-8")
    assert "Materials Review Status" in design_md
    assert "Existing Materials Reviewed" in design_md
    assert "Stripe API" in design_md

    res07 = dag.finish_stage(tmp_path, "07", change_id="pay-flow", summary="Detailed design confirmed")
    handoff07 = (tmp_path / res07["handoff_report"]).read_text(encoding="utf-8")
    assert "## External Interface Materials" in handoff07
    assert "1 material(s), 1 Q&A recorded" in handoff07


