#!/usr/bin/env python3
"""Regression tests for machine-readable baseline and per-Change constraint enforcement."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
import digoo_workflow

SCRIPT = (Path(digoo_workflow.__file__).resolve().parent / "scripts" / "baseline-governance.py")
spec = importlib.util.spec_from_file_location("baseline_governance", SCRIPT)
bg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bg)


class BaselineGovernanceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        (self.root / "docs/architecture").mkdir(parents=True)
        (self.root / "docs/product").mkdir(parents=True)
        (self.root / "docs/adr").mkdir(parents=True)
        (self.root / "openspec/changes/demo-feature/design").mkdir(parents=True)
        (self.root / "openspec/changes/demo-feature/evidence").mkdir(parents=True)
        self.domain_files = {
            "product": "docs/product/product.md",
            "architecture": "docs/architecture/architecture.md",
            "data_domain": "docs/architecture/data.md",
            "api": "docs/architecture/api.md",
            "frontend": "docs/architecture/frontend.md",
            "test_quality": "docs/architecture/quality.md",
        }
        headings = {
            "product": "产品基线",
            "architecture": "架构基线",
            "data_domain": "数据基线",
            "api": "API 基线",
            "frontend": "前端基线",
            "test_quality": "测试基线",
        }
        for domain, rel in self.domain_files.items():
            p = self.root / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(f"# {headings[domain]}\n\nApproved rule.\n", encoding="utf-8")
        self.evidence_rel = "openspec/changes/demo-feature/evidence/approval.md"
        (self.root / self.evidence_rel).write_text("Approved by human reviewer.\n", encoding="utf-8")
        self.design_rel = "openspec/changes/demo-feature/design/design.md"
        (self.root / self.design_rel).write_text("Design complies with ARCH-BOUNDARY-001.\n", encoding="utf-8")
        self.impl_rel = "openspec/changes/demo-feature/evidence/verification.md"
        (self.root / self.impl_rel).write_text("Verification passed.\n", encoding="utf-8")
        self.acceptance_rel = "openspec/changes/demo-feature/evidence/acceptance.md"
        (self.root / self.acceptance_rel).write_text("Acceptance passed.\n", encoding="utf-8")
        self.registry = {
            "schema_version": "1.0",
            "registry_version": "1.0.0",
            "constraints": [{
                "id": "ARCH-BOUNDARY-001", "domain": "architecture", "revision": "1.0",
                "status": "ACTIVE", "level": "MUST", "scope": "ALL_CHANGES",
                "title": "Module contract", "rule": "Use declared module contracts.",
                "rationale": "Avoid hidden coupling.",
                "source": {"file": self.domain_files["architecture"], "section": headings["architecture"]},
                "enforcement": {"type": "MANUAL", "validator": "", "evidence_required": True},
                "owner": "Architecture Owner", "approved_by": "Tech Lead", "approved_at": "2026-11-03"
            }]
        }
        self.registry_path = self.root / "docs/architecture/constraint-registry.json"
        self.registry_path.write_text(json.dumps(self.registry, indent=2), encoding="utf-8")
        domains = {}
        for domain, rel in self.domain_files.items():
            p = self.root / rel
            domains[domain] = {
                "version": "1.0.0", "status": "FROZEN", "owner": f"{domain}-owner",
                "approver": "Tech Lead", "approved_at": "2026-11-03",
                "effective_revision": "git:0123456789abcdef", "approval_evidence": self.evidence_rel,
                "files": [{"path": rel, "sha256": bg.sha256(p)}]
            }
        self.manifest = {
            "schema_version": "1.0", "project_id": "demo-project", "overall_version": "1.0.0",
            "status": "FROZEN", "approval": {"approver": "Project Owner", "approved_at": "2026-11-03", "evidence": self.evidence_rel},
            "constraint_registry": {"path": "docs/architecture/constraint-registry.json", "sha256": bg.sha256(self.registry_path)},
            "domains": domains, "amendment_history": []
        }
        self.manifest_path = self.root / "docs/architecture/baseline-manifest.json"
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2), encoding="utf-8")
        bg.ROOT = self.root
        bg.MANIFEST = self.manifest_path
        bg.REGISTRY = self.registry_path
        self.binding_path = self.root / "openspec/changes/demo-feature/design/baseline-binding.json"
        self.binding = bg.make_binding("demo-feature", self.manifest, self.registry)
        self.binding["approval"] = {"status": "APPROVED", "reviewer": "Product Owner", "reviewed_at": "2026-11-03", "evidence": self.evidence_rel}
        entry = self.binding["constraints"][0]
        entry.update({
            "applicability": "APPLICABLE", "decision": "COMPLIANT", "rationale": "The feature calls through the documented module boundary.",
            "design_evidence": [self.design_rel],
            "implementation_verification": {"status": "PASS", "method": "Automated architecture test and manual review", "evidence": [self.impl_rel], "reason": ""},
            "acceptance_verification": {"status": "PASS", "method": "Independent acceptance review", "evidence": [self.acceptance_rel], "reason": ""},
            "exception": None
        })
        self.save_binding()

    def tearDown(self):
        self.tmp.cleanup()

    def save_binding(self):
        self.binding_path.write_text(json.dumps(self.binding, indent=2), encoding="utf-8")

    def _apply_profile(self, profile, critical_ids, extra_constraints=()):
        self.manifest["governance_profile"] = profile
        for c in self.registry["constraints"]:
            c["critical"] = c["id"] in critical_ids
        self.registry["constraints"].extend(extra_constraints)
        self.registry_path.write_text(json.dumps(self.registry, indent=2), encoding="utf-8")
        self.manifest["constraint_registry"]["sha256"] = bg.sha256(self.registry_path)
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2), encoding="utf-8")
        binding = bg.make_binding("demo-feature", self.manifest, self.registry)
        binding["approval"] = {"status": "APPROVED", "reviewer": "Product Owner",
                               "reviewed_at": "2026-11-03", "evidence": self.evidence_rel}
        for entry in binding["constraints"]:
            entry.update({
                "applicability": "APPLICABLE", "decision": "COMPLIANT",
                "rationale": "The feature follows the approved constraint.",
                "design_evidence": [self.design_rel],
                "implementation_verification": {"status": "PASS", "method": "Automated check and review", "evidence": [self.impl_rel], "reason": ""},
                "acceptance_verification": {"status": "PASS", "method": "Independent acceptance review", "evidence": [self.acceptance_rel], "reason": ""},
                "exception": None,
            })
        self.binding = binding
        self.save_binding()
        return binding

    def _extra_api_constraint(self):
        return {
            "id": "API-ERROR-001", "domain": "api", "revision": "1.0",
            "status": "ACTIVE", "level": "MUST", "critical": False, "scope": "ALL_CHANGES",
            "title": "Shared error envelope", "rule": "Use the shared error envelope.",
            "rationale": "Keep error contracts consistent.",
            "source": {"file": self.domain_files["api"], "section": "API 基线"},
            "enforcement": {"type": "MANUAL", "validator": "", "evidence_required": True},
            "owner": "API Owner", "approved_by": "Tech Lead", "approved_at": "2026-11-03",
        }

    def test_lite_profile_binds_only_critical_constraints(self):
        binding = self._apply_profile("lite", {"ARCH-BOUNDARY-001"}, [self._extra_api_constraint()])
        self.assertEqual("unified", binding["governance_profile"])
        self.assertEqual(["ARCH-BOUNDARY-001"], [e["constraint_id"] for e in binding["constraints"]])
        for phase in ("requirement", "design", "implementation", "acceptance"):
            with self.subTest(phase=phase):
                self.assertEqual([], bg.check_change("demo-feature", phase))

    def test_lite_profile_still_requires_critical_constraint_binding(self):
        self._apply_profile("lite", {"ARCH-BOUNDARY-001"})
        self.binding["constraints"] = []
        self.save_binding()
        errors = bg.check_change("demo-feature", "requirement")
        self.assertTrue(any("not bound" in x for x in errors), errors)

    def test_standard_profile_still_requires_every_active_constraint(self):
        # Unified governance binds every ACTIVE constraint except advisory critical=False entries,
        # and accepts legacy "standard" as a backward-compatible alias for "unified".
        extra_hard = dict(self._extra_api_constraint())
        extra_hard.pop("critical", None)  # default (omitted) is hard-bound in unified governance
        advisory = dict(self._extra_api_constraint(), id="API-ADV-002", critical=False)
        binding = self._apply_profile("standard", {"ARCH-BOUNDARY-001", "API-ERROR-001"}, [extra_hard, advisory])
        self.assertEqual("unified", binding["governance_profile"])
        self.assertEqual(
            {"ARCH-BOUNDARY-001", "API-ERROR-001"},
            {e["constraint_id"] for e in binding["constraints"]},
        )
        self.binding["constraints"] = [e for e in self.binding["constraints"] if e["constraint_id"] == "ARCH-BOUNDARY-001"]
        self.save_binding()
        errors = bg.check_change("demo-feature", "requirement")
        self.assertTrue(any("API-ERROR-001" in x and "not bound" in x for x in errors), errors)

    def test_invalid_governance_profile_fails(self):
        self.manifest["governance_profile"] = "fast"
        errors = bg.validate_manifest(self.manifest, self.registry, require_frozen=True)
        self.assertTrue(any("governance_profile" in x for x in errors), errors)

    def test_frozen_manifest_and_registry_pass(self):
        manifest, registry = bg.read_inputs()
        self.assertEqual([], bg.validate_manifest(manifest, registry, require_frozen=True))

    def test_hash_drift_blocks_frozen_baseline(self):
        (self.root / self.domain_files["architecture"]).write_text("# 架构基线\nUnapproved edit.\n", encoding="utf-8")
        errors = bg.validate_manifest(self.manifest, self.registry, require_frozen=True)
        self.assertTrue(any("baseline file drift" in x for x in errors), errors)

    def test_requirement_design_implementation_and_acceptance_pass(self):
        for phase in ("requirement", "design", "implementation", "acceptance"):
            with self.subTest(phase=phase):
                self.assertEqual([], bg.check_change("demo-feature", phase))

    def test_missing_constraint_binding_blocks(self):
        self.binding["constraints"] = []
        self.save_binding()
        errors = bg.check_change("demo-feature", "requirement")
        self.assertTrue(any("not bound" in x for x in errors), errors)

    def test_pending_design_blocks_design_phase(self):
        self.binding["constraints"][0]["decision"] = "PENDING"
        self.save_binding()
        errors = bg.check_change("demo-feature", "design")
        self.assertTrue(any("design decision" in x for x in errors), errors)

    def test_missing_implementation_evidence_blocks(self):
        self.binding["constraints"][0]["implementation_verification"]["evidence"] = ["missing.log"]
        self.save_binding()
        errors = bg.check_change("demo-feature", "implementation")
        self.assertTrue(any("evidence file missing" in x for x in errors), errors)

    def test_acceptance_requires_its_own_verification_evidence(self):
        self.binding["constraints"][0]["acceptance_verification"] = {
            "status": "PENDING", "method": "", "evidence": [], "reason": ""
        }
        self.save_binding()
        errors = bg.check_change("demo-feature", "acceptance")
        self.assertTrue(any("acceptance_verification.status must be PASS" in x for x in errors), errors)

    def test_pending_exception_blocks(self):
        entry = self.binding["constraints"][0]
        entry["decision"] = "COMPLIANT"
        entry["exception"] = {"status": "REJECTED", "exception_id": "EX-1", "reason": "temporary", "scope": "demo feature"}
        self.save_binding()
        errors = bg.check_change("demo-feature", "design")
        self.assertTrue(any("exception details must be null" in x for x in errors), errors)

    def test_changed_domain_requires_explicit_no_impact_rebase(self):
        doc = self.root / self.domain_files["architecture"]
        doc.write_text("# 架构基线\nApproved clarification.\n", encoding="utf-8")
        self.manifest["domains"]["architecture"]["version"] = "1.0.1"
        self.manifest["domains"]["architecture"]["files"][0]["sha256"] = bg.sha256(doc)
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2), encoding="utf-8")
        errors = bg.check_change("demo-feature", "design")
        self.assertTrue(any("changed since Change snapshot" in x for x in errors), errors)
        manifest, registry = bg.read_inputs()
        current = bg.domain_fingerprints(manifest, registry)["architecture"]
        self.binding["rebase_reviews"]["architecture"] = {
            "current_version": current["version"], "current_fingerprint": current["fingerprint"],
            "conclusion": "NO_IMPACT", "reviewer": "Architecture Owner", "reviewed_at": "2026-11-03",
            "evidence": self.evidence_rel
        }
        self.save_binding()
        self.assertEqual([], bg.check_change("demo-feature", "design"))


    def test_initial_freeze_requires_all_domain_approvals_and_hashes(self):
        self.manifest["status"] = "DRAFT"
        self.manifest["approval"] = {"approver": "", "approved_at": "", "evidence": ""}
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2), encoding="utf-8")
        args = type("Args", (), {"approved_by": "Project Owner", "approved_at": "2026-11-03", "evidence": self.evidence_rel})()
        self.assertEqual(0, bg.cmd_freeze(args))
        self.assertEqual("FROZEN", bg.read_inputs()[0]["status"])

    def test_amendment_lifecycle_blocks_then_refreezes_with_version_bump(self):
        open_args = type("Args", (), {"request_id": "BCR-2026-001", "domains": "architecture", "opened_by": "Tech Lead"})()
        self.assertEqual(0, bg.cmd_open_amendment(open_args))
        self.assertNotEqual([], bg.validate_manifest(bg.read_inputs()[0], bg.read_inputs()[1], require_frozen=True))
        doc = self.root / self.domain_files["architecture"]
        doc.write_text("# 架构基线\nApproved amended architecture.\n", encoding="utf-8")
        current, _ = bg.read_inputs()
        current["domains"]["architecture"]["version"] = "1.1.0"
        current["overall_version"] = "1.0.1"
        bg.save_json(bg.MANIFEST, current)
        self.assertEqual(0, bg.cmd_refresh_hashes(type("Args", (), {})()))
        close_args = type("Args", (), {
            "request_id": "BCR-2026-001", "approved_by": "Architecture Owner",
            "approved_at": "2026-11-03", "effective_revision": "git:abcdef0123456789",
            "evidence": self.evidence_rel
        })()
        self.assertEqual(0, bg.cmd_close_amendment(close_args))
        manifest, registry = bg.read_inputs()
        self.assertEqual([], bg.validate_manifest(manifest, registry, require_frozen=True))


    def test_amendment_requires_overall_version_bump(self):
        open_args = type("Args", (), {"request_id": "BCR-2026-002", "domains": "architecture", "opened_by": "Tech Lead"})()
        self.assertEqual(0, bg.cmd_open_amendment(open_args))
        doc = self.root / self.domain_files["architecture"]
        doc.write_text("# 架构基线\nApproved change.\n", encoding="utf-8")
        current, _ = bg.read_inputs()
        current["domains"]["architecture"]["version"] = "1.1.0"
        bg.save_json(bg.MANIFEST, current)
        self.assertEqual(0, bg.cmd_refresh_hashes(type("Args", (), {})()))
        close_args = type("Args", (), {
            "request_id": "BCR-2026-002", "approved_by": "Architecture Owner",
            "approved_at": "2026-11-03", "effective_revision": "git:abcdef0123456789",
            "evidence": self.evidence_rel
        })()
        with self.assertRaisesRegex(ValueError, "overall_version must be incremented"):
            bg.cmd_close_amendment(close_args)

    def test_frozen_baseline_rejects_unrecorded_open_amendment(self):
        self.manifest["amendment_history"] = [{"request_id": "BCR-1", "domains": ["architecture"], "previous_versions": {"architecture": "1.0.0"}, "status": "OPEN"}]
        errors = bg.validate_manifest(self.manifest, self.registry, require_frozen=True)
        self.assertTrue(any("still OPEN" in x for x in errors), errors)

    def test_should_not_allow_frozen_file_edit_even_with_stale_binding(self):
        doc = self.root / self.domain_files["api"]
        doc.write_text("# API 基线\nUnapproved.\n", encoding="utf-8")
        errors = bg.check_change("demo-feature", "requirement")
        self.assertTrue(any("baseline file drift" in x for x in errors), errors)

    def _reset_to_draft_baseline(self):
        self.manifest["status"] = "DRAFT"
        self.manifest["approval"] = {"approver": "", "approved_at": "", "evidence": ""}
        for d in self.manifest["domains"].values():
            d["status"] = "DRAFT"
            d["approver"] = ""
            d["approved_at"] = ""
            d["approval_evidence"] = ""
        self.registry["constraints"][0]["status"] = "DRAFT"
        self.registry["constraints"][0]["approved_by"] = ""
        self.registry["constraints"][0]["approved_at"] = ""
        self.registry_path.write_text(json.dumps(self.registry, indent=2), encoding="utf-8")
        self.manifest["constraint_registry"]["sha256"] = bg.sha256_canonical(self.registry_path)
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2), encoding="utf-8")

    def test_freeze_without_promote_drafts_blocks_draft_domains_and_constraints(self):
        self._reset_to_draft_baseline()
        args = type("Args", (), {
            "approved_by": "Tech Lead", "approved_at": "2026-12-01",
            "evidence": self.evidence_rel, "promote_drafts": False,
        })()
        self.assertEqual(1, bg.cmd_freeze(args))
        manifest, registry = bg.read_inputs()
        self.assertEqual("DRAFT", manifest["status"])
        self.assertEqual("DRAFT", registry["constraints"][0]["status"])

    def test_freeze_with_promote_drafts_promotes_hashes_freezes_and_renders_status(self):
        self._reset_to_draft_baseline()
        # Mutate a domain file to verify hashes are also refreshed during --promote-drafts.
        (self.root / self.domain_files["api"]).write_text("# API 基线\n\nUpdated before freeze.\n", encoding="utf-8")
        args = type("Args", (), {
            "approved_by": "Tech Lead", "approved_at": "2026-12-01",
            "evidence": self.evidence_rel, "promote_drafts": True,
        })()
        self.assertEqual(0, bg.cmd_freeze(args))
        manifest, registry = bg.read_inputs()
        self.assertEqual("FROZEN", manifest["status"])
        self.assertEqual("ACTIVE", registry["constraints"][0]["status"])
        self.assertEqual("Tech Lead", registry["constraints"][0]["approved_by"])
        self.assertTrue(all(d["status"] == "FROZEN" for d in manifest["domains"].values()))
        self.assertEqual([], bg.validate_manifest(manifest, registry, require_frozen=True))
        status_doc = self.root / "docs/architecture/baseline-status.md"
        self.assertTrue(status_doc.is_file())
        self.assertIn("Overall status: `FROZEN`", status_doc.read_text(encoding="utf-8"))

    def test_freeze_with_promote_drafts_fails_closed_when_file_missing(self):
        self._reset_to_draft_baseline()
        (self.root / self.domain_files["api"]).unlink()
        args = type("Args", (), {
            "approved_by": "Tech Lead", "approved_at": "2026-12-01",
            "evidence": self.evidence_rel, "promote_drafts": True,
        })()
        with self.assertRaisesRegex(ValueError, "missing baseline file"):
            bg.cmd_freeze(args)
        manifest, registry = bg.read_inputs()
        self.assertEqual("DRAFT", manifest["status"])
        self.assertEqual("DRAFT", registry["constraints"][0]["status"])

    def test_zero_constraint_binding_auto_approves_and_still_catches_drift(self):
        # Optional empty registry with zero ACTIVE constraints auto-approves binding on init
        self.manifest["constraint_registry"] = {"path": "", "sha256": ""}
        self.manifest_path.write_text(json.dumps(self.manifest, indent=2), encoding="utf-8")
        if self.registry_path.is_file():
            self.registry_path.unlink()
        manifest, registry = bg.read_inputs()
        auto_binding = bg.make_binding("auto-zero-chg", manifest, registry)
        self.assertEqual(auto_binding["approval"]["status"], "AUTO_NO_CONSTRAINTS")
        auto_path = bg.binding_path("auto-zero-chg")
        auto_path.parent.mkdir(parents=True, exist_ok=True)
        auto_path.write_text(json.dumps(auto_binding, indent=2), encoding="utf-8")
        for phase in ("requirement", "design", "implementation", "acceptance"):
            with self.subTest(phase=phase):
                self.assertEqual([], bg.check_change("auto-zero-chg", phase))
        # Frozen baseline drift MUST still fail closed even with AUTO_NO_CONSTRAINTS!
        (self.root / self.domain_files["api"]).write_text("# API drift\n", encoding="utf-8")
        errs = bg.check_change("auto-zero-chg", "design")
        self.assertTrue(any("baseline file drift" in x for x in errs), errs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
