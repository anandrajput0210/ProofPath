from __future__ import annotations

import os
import hashlib
import secrets
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app import database
from app.database import (
    AnalysisRun,
    CompiledScholarshipFact,
    ProjectSource,
    RequirementOverrideAudit,
    ResearchProject,
    ScholarshipRecord,
    ScholarshipRequirementRecord,
    UserAccount,
)
from app.main import app


class GrantlyApiTests(unittest.TestCase):
    def setUp(self):
        self.previous_cookie_secure = os.environ.get("SESSION_COOKIE_SECURE")
        os.environ["SESSION_COOKIE_SECURE"] = "false"
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "grantly-api-test.db"
        database.reset_database_for_tests(f"sqlite:///{db_path.as_posix()}")
        self.client = TestClient(app)
        response = self.client.post(
            "/api/auth/register",
            json={"email": "grantly-user@example.test", "password": "correct horse battery"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.user_id = response.json()["user"]["id"]
        self.csrf = response.json()["csrf_token"]
        self.headers = {"X-CSRF-Token": self.csrf}
        self.scholarship_id = str(uuid4())
        self._create_scholarship(self.user_id, self.scholarship_id, "Owned opportunity")

    def tearDown(self):
        self.client.close()
        database.reset_database_for_tests("sqlite:///:memory:")
        self.temp_dir.cleanup()
        if self.previous_cookie_secure is None:
            os.environ.pop("SESSION_COOKIE_SECURE", None)
        else:
            os.environ["SESSION_COOKIE_SECURE"] = self.previous_cookie_secure

    @staticmethod
    def _create_scholarship(owner_id: str, scholarship_id: str, title: str) -> None:
        deadline = (date.today() + timedelta(days=30)).isoformat()
        with database.get_session_factory()() as db:
            db.add(ScholarshipRecord(
                id=scholarship_id,
                owner_user_id=owner_id,
                title=title,
                provider="Verified provider",
                amount=50000,
                currency="INR",
                deadline=deadline,
                study_level="undergraduate",
                category="merit",
                description="Source-backed opportunity.",
                source_url="https://example.test/award",
                provenance="proofpath_compiled",
                is_demo=False,
                application_cycle="2026-27",
            ))
            db.flush()
            db.add(ScholarshipRequirementRecord(
                id=str(uuid4()),
                scholarship_id=scholarship_id,
                project_id=None,
                source_id=None,
                claim_id="claim-1",
                fingerprint=str(uuid4()).replace("-", "") * 2,
                requirement_key="eligibility",
                label="Minimum academic score of 7.5 / 10",
                field="gpa",
                operator="greater_than_or_equal",
                expected_value=7.5,
                original_claim_text="Applicants need a score of at least 7.5.",
                required_document_id=None,
                failure_action=None,
                validation_status="exact_match",
                compilation_status="compiled",
                source_url=None,
                source_name="official-notice.pdf",
                quotation="Applicants need a score of at least 7.5.",
                page_number=1,
                application_cycle="2026-27",
                applicant_category=None,
                normalized_value="7.5",
                normalization_details={},
                expected_value_scale="10",
                expected_period=None,
                expected_currency=None,
                expected_as_of_date=None,
                original_machine_value=7.5,
                reviewer_override=None,
                reviewed_by_user_id=None,
                reviewed_at=None,
                review_reason=None,
                compiler_version="1",
            ))
            db.commit()

    @staticmethod
    def _add_requirement(
        db,
        scholarship_id: str,
        *,
        field: str,
        label: str,
        expected_value,
        compilation_status: str = "compiled",
        expected_currency: str | None = None,
        expected_period: str | None = None,
        normalization_details: dict | None = None,
        original_machine_value=None,
    ) -> ScholarshipRequirementRecord:
        requirement = ScholarshipRequirementRecord(
            id=str(uuid4()),
            scholarship_id=scholarship_id,
            project_id=None,
            source_id=None,
            claim_id=f"claim-{uuid4()}",
            fingerprint=str(uuid4()).replace("-", "") * 2,
            requirement_key="eligibility",
            label=label,
            field=field,
            operator="less_than_or_equal" if field == "familyIncome" else "greater_than_or_equal",
            expected_value=expected_value,
            original_claim_text=label,
            required_document_id=None,
            failure_action=None,
            validation_status="exact_match",
            compilation_status=compilation_status,
            source_url=None,
            source_name="official-notice.pdf",
            quotation=label,
            page_number=1,
            application_cycle="2026-27",
            applicant_category=None,
            normalized_value=str(expected_value),
            normalization_details=normalization_details or {},
            expected_value_scale="10" if field == "gpa" else None,
            expected_period=expected_period,
            expected_currency=expected_currency,
            expected_as_of_date=None,
            original_machine_value=original_machine_value,
            reviewer_override=None,
            reviewed_by_user_id=None,
            reviewed_at=None,
            review_reason=None,
            compiler_version="1",
        )
        db.add(requirement)
        return requirement

    def test_profile_document_eligibility_and_application_readiness_are_persistent(self):
        profile = self.client.patch(
            "/api/grantly/profile",
            headers=self.headers,
            json={"name": "Student", "level": "undergraduate", "gpa": 8.1, "gpaScale": "10"},
        )
        self.assertEqual(profile.status_code, 200, profile.text)
        self.assertEqual(profile.json()["gpa"], 8.1)
        self.assertEqual(self.client.get("/api/grantly/profile").json()["name"], "Student")

        document = self.client.post(
            "/api/grantly/documents",
            headers=self.headers,
            json={"id": "transcript", "category": "Academic", "label": "Transcript", "status": "uploaded"},
        )
        self.assertEqual(document.status_code, 201, document.text)
        forged_verified = self.client.patch(
            "/api/grantly/documents/transcript",
            headers=self.headers,
            json={"status": "verified"},
        )
        self.assertEqual(forged_verified.status_code, 422)

        eligibility = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}/eligibility")
        self.assertEqual(eligibility.status_code, 200, eligibility.text)
        self.assertEqual(eligibility.json()["decisionStatus"], "eligible")
        self.assertEqual(eligibility.json()["readinessScore"], 100)

        created = self.client.post(
            "/api/grantly/applications",
            headers=self.headers,
            json={"scholarship_id": self.scholarship_id},
        )
        self.assertEqual(created.status_code, 201, created.text)
        application = created.json()
        not_ready = self.client.patch(
            f"/api/grantly/applications/{application['id']}",
            headers=self.headers,
            json={"stage": "ready"},
        )
        self.assertEqual(not_ready.status_code, 409)

        completed_checklist = [
            {"item_id": item["id"], "completed": True}
            for item in application["checklist"]
        ]
        ready = self.client.patch(
            f"/api/grantly/applications/{application['id']}",
            headers=self.headers,
            json={"stage": "ready", "checklist": completed_checklist},
        )
        self.assertEqual(ready.status_code, 200, ready.text)
        self.assertEqual(ready.json()["stage"], "ready")

    def test_profile_me_validates_canonical_values_and_shares_persisted_profile(self):
        response = self.client.put(
            "/api/profile/me",
            headers=self.headers,
            json={
                "name": "Student",
                "level": "undergraduate",
                "gpa": 9.2,
                "familyIncome": 125000,
                "category": "Other Backward Classes",
                "state": "orissa",
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["category"], "obc")
        self.assertEqual(response.json()["state"], "Odisha")
        self.assertEqual(response.json()["gpa"], 9.2)
        self.assertEqual(self.client.get("/api/profile/me").json()["familyIncome"], 125000)
        self.assertEqual(self.client.get("/api/grantly/profile").json()["state"], "Odisha")

        invalid_values = [
            {"level": "school"},
            {"gpa": 10.1},
            {"familyIncome": -1},
            {"category": "unrecognized"},
            {"state": "Atlantis"},
            {"user_id": "another-user"},
        ]
        for values in invalid_values:
            with self.subTest(values=values):
                invalid = self.client.put(
                    "/api/profile/me",
                    headers=self.headers,
                    json=values,
                )
                self.assertEqual(invalid.status_code, 422, invalid.text)

    def test_only_issuer_verified_unexpired_documents_satisfy_document_conditions(self):
        self.client.patch("/api/grantly/profile", headers=self.headers, json={"state": "Karnataka"})
        document = self.client.post(
            "/api/grantly/documents",
            headers=self.headers,
            json={"id": "domicile-certificate", "category": "Domicile", "label": "Domicile certificate", "status": "uploaded"},
        )
        self.assertEqual(document.status_code, 201, document.text)
        with database.get_session_factory()() as db:
            requirement = self._add_requirement(
                db,
                self.scholarship_id,
                field="state",
                label="Karnataka domicile evidence",
                expected_value="Karnataka",
            )
            requirement.operator = "equals"
            requirement.required_document_id = "domicile-certificate"
            db.commit()

        def result_status():
            response = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}/eligibility")
            self.assertEqual(response.status_code, 200, response.text)
            return next(item["status"] for item in response.json()["results"] if item["label"] == "Karnataka domicile evidence")

        self.assertEqual(result_status(), "needs_verification")
        confirmed = self.client.patch(
            "/api/grantly/documents/domicile-certificate",
            headers=self.headers,
            json={"status": "user_confirmed"},
        )
        self.assertEqual(confirmed.status_code, 200, confirmed.text)
        self.assertEqual(result_status(), "needs_verification")

        with database.get_session_factory()() as db:
            stored = db.get(database.StudentDocument, "domicile-certificate")
            stored.verification_status = "issuer_verified"
            db.commit()
        self.assertEqual(result_status(), "matched")

        with database.get_session_factory()() as db:
            stored = db.get(database.StudentDocument, "domicile-certificate")
            stored.expiry_date = (date.today() - timedelta(days=1)).isoformat()
            db.commit()
        self.assertEqual(result_status(), "document_missing")

    def test_private_document_upload_signature_and_cross_user_access(self):
        document = self.client.post(
            "/api/grantly/documents",
            headers=self.headers,
            json={"id": "vault-test", "category": "Identity", "label": "Identity card", "status": "missing"},
        )
        self.assertEqual(document.status_code, 201, document.text)

        spoof = self.client.post(
            "/api/grantly/documents/vault-test/upload",
            headers=self.headers,
            files={"file": ("fake.pdf", b"<html>not a pdf</html>", "application/pdf")},
        )
        self.assertEqual(spoof.status_code, 415)

        valid = self.client.post(
            "/api/grantly/documents/vault-test/upload",
            headers=self.headers,
            files={"file": ("identity.pdf", b"%PDF-1.4\nsynthetic", "application/pdf")},
        )
        self.assertEqual(valid.status_code, 201, valid.text)
        payload = valid.json()
        self.assertEqual(payload["status"], "needs_review")
        self.assertNotEqual(payload["verificationStatus"], "issuer_verified")
        self.assertTrue(payload["sha256"])

        other = self.client.post(
            "/api/auth/register",
            headers=self.headers,
            json={"email": "second-vault-user@example.test", "password": "another correct horse"},
        )
        self.assertEqual(other.status_code, 201)
        other_csrf = other.json()["csrf_token"]

        other_headers = {"X-CSRF-Token": other_csrf}
        response = self.client.get("/api/grantly/documents/vault-test/download", headers=other_headers)
        self.assertEqual(response.status_code, 404)
        deletion = self.client.delete("/api/grantly/documents/vault-test", headers=other_headers)
        self.assertEqual(deletion.status_code, 404)

    def test_other_users_cannot_read_or_save_owned_scholarships(self):
        other_user_id = str(uuid4())
        other_scholarship_id = str(uuid4())
        with database.get_session_factory()() as db:
            db.add(UserAccount(
                id=other_user_id,
                email="other@example.test",
                normalized_email="other@example.test",
                password_hash="not-used",
                is_active=True,
            ))
            db.commit()
        self._create_scholarship(other_user_id, other_scholarship_id, "Private opportunity")

        response = self.client.get(f"/api/grantly/scholarships/{other_scholarship_id}")
        self.assertEqual(response.status_code, 404)
        save = self.client.post(
            "/api/grantly/saved-scholarships",
            headers=self.headers,
            json={"scholarship_id": other_scholarship_id},
        )
        self.assertEqual(save.status_code, 404)

    def test_scale_mismatch_remains_unresolved(self):
        self.client.patch(
            "/api/grantly/profile",
            headers=self.headers,
            json={"gpa": 8.1, "gpaScale": "4"},
        )
        eligibility = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}/eligibility")
        self.assertEqual(eligibility.status_code, 200, eligibility.text)
        self.assertEqual(eligibility.json()["decisionStatus"], "insufficient_information")
        self.assertEqual(eligibility.json()["results"][0]["status"], "unresolved")

    def test_superseded_requirement_is_excluded_from_current_eligibility(self):
        with database.get_session_factory()() as db:
            stale = db.scalar(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.scholarship_id == self.scholarship_id
                )
            )
            stale.compilation_status = "superseded"
            db.add(ScholarshipRequirementRecord(
                id=str(uuid4()),
                scholarship_id=self.scholarship_id,
                project_id=None,
                source_id=None,
                claim_id="current-income-claim",
                fingerprint=str(uuid4()).replace("-", "") * 2,
                requirement_key="eligibility",
                label="Annual family income must be at most ₹5 lakh.",
                field="familyIncome",
                operator="less_than_or_equal",
                expected_value=500000,
                original_claim_text="Annual family income must be at most ₹5 lakh.",
                required_document_id=None,
                failure_action=None,
                validation_status="exact_match",
                compilation_status="compiled",
                source_url=None,
                source_name="official-notice.pdf",
                quotation="Annual family income must be at most ₹5 lakh.",
                page_number=1,
                application_cycle="2026-27",
                applicant_category=None,
                normalized_value="500000",
                normalization_details={},
                expected_value_scale=None,
                expected_period="annual",
                expected_currency="INR",
                expected_as_of_date=None,
                original_machine_value="5",
                reviewer_override=None,
                reviewed_by_user_id=None,
                reviewed_at=None,
                review_reason=None,
                compiler_version="1",
            ))
            db.commit()

        profile = self.client.patch(
            "/api/grantly/profile",
            headers=self.headers,
            json={"familyIncome": 100000, "incomePeriod": "annual", "incomeCurrency": "INR"},
        )
        self.assertEqual(profile.status_code, 200, profile.text)
        scholarship = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}")
        self.assertEqual(scholarship.status_code, 200, scholarship.text)
        self.assertEqual([item["field"] for item in scholarship.json()["requirements"]], ["familyIncome"])
        self.assertEqual(
            [item["compilationStatus"] for item in scholarship.json()["requirementHistory"]],
            ["superseded"],
        )

        eligibility = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}/eligibility")
        self.assertEqual(eligibility.status_code, 200, eligibility.text)
        self.assertEqual(eligibility.json()["decisionStatus"], "eligible")
        self.assertEqual(len(eligibility.json()["results"]), 1)

    def test_requirement_review_override_is_audited_separately_from_compiler_value(self):
        scholarship = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}")
        requirement_id = scholarship.json()["requirements"][0]["id"]
        review_url = (
            f"/api/grantly/scholarships/{self.scholarship_id}"
            f"/requirements/{requirement_id}/review"
        )
        self.assertEqual(
            self.client.patch(review_url, headers=self.headers, json={"reason": "A reason with enough detail."}).status_code,
            422,
        )
        self.assertEqual(
            self.client.patch(
                review_url,
                headers=self.headers,
                json={"expected_value": 9, "reason": "        "},
            ).status_code,
            422,
        )
        response = self.client.patch(
            review_url,
            headers=self.headers,
            json={"expected_value": 9, "reason": "Confirmed against the current official source."},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["requirement"]["expectedValue"], 9)
        self.assertEqual(payload["original_machine_value"], 7.5)
        self.assertEqual(payload["reviewed_by_user_id"], self.user_id)
        self.assertTrue(payload["reviewed_at"])

        with database.get_session_factory()() as db:
            stored = db.get(ScholarshipRequirementRecord, requirement_id)
        self.assertEqual(stored.expected_value, 7.5)
        self.assertEqual(stored.reviewer_override, {"expected_value": 9})
        self.assertTrue(stored.is_user_overridden)
        self.assertEqual(stored.review_reason, "Confirmed against the current official source.")
        with database.get_session_factory()() as db:
            audit = db.scalar(
                select(RequirementOverrideAudit).where(
                    RequirementOverrideAudit.requirement_id == requirement_id
                )
            )
        self.assertEqual(audit.actor_user_id, self.user_id)
        self.assertEqual(audit.actor_type, "user")
        self.assertEqual(audit.old_value["value"], 7.5)
        self.assertEqual(audit.new_value["value"], 9)

        reset = self.client.patch(
            review_url,
            headers=self.headers,
            json={"reset_to_source_value": True, "reason": "Reset after checking the original notice."},
        )
        self.assertEqual(reset.status_code, 200, reset.text)
        self.assertEqual(reset.json()["requirement"]["expectedValue"], 7.5)
        self.assertFalse(reset.json()["requirement"]["isUserOverridden"])
        with database.get_session_factory()() as db:
            stored = db.get(ScholarshipRequirementRecord, requirement_id)
            audits = db.scalars(
                select(RequirementOverrideAudit).where(
                    RequirementOverrideAudit.requirement_id == requirement_id
                )
            ).all()
        self.assertEqual(stored.reviewer_override, None)
        self.assertEqual(stored.expected_value, 7.5)
        self.assertEqual(len(audits), 2)

    def test_requirement_review_rejects_invalid_operator_and_value(self):
        requirement_id = self.client.get(
            f"/api/grantly/scholarships/{self.scholarship_id}"
        ).json()["requirements"][0]["id"]
        url = f"/api/grantly/scholarships/{self.scholarship_id}/requirements/{requirement_id}/review"
        csrf_denied = self.client.patch(
            url,
            json={"expected_value": 8, "reason": "Missing CSRF test."},
        )
        invalid_operator = self.client.patch(
            url,
            headers=self.headers,
            json={"operator": "contains", "reason": "Invalid operator test."},
        )
        invalid_value = self.client.patch(
            url,
            headers=self.headers,
            json={"value": 11, "reason": "Value exceeds the declared scale."},
        )
        self.assertEqual(csrf_denied.status_code, 403)
        self.assertEqual(invalid_operator.status_code, 422)
        self.assertEqual(invalid_value.status_code, 422)

    def test_disabling_requirement_excludes_it_from_eligibility(self):
        requirement_id = self.client.get(
            f"/api/grantly/scholarships/{self.scholarship_id}"
        ).json()["requirements"][0]["id"]
        url = f"/api/grantly/scholarships/{self.scholarship_id}/requirements/{requirement_id}/review"
        response = self.client.patch(
            url,
            headers=self.headers,
            json={"is_disabled": True, "reason": "This condition was withdrawn by the source."},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["requirement"]["isDisabled"])
        assessment = self.client.get(
            f"/api/grantly/scholarships/{self.scholarship_id}/eligibility"
        )
        self.assertEqual(assessment.status_code, 200, assessment.text)
        self.assertEqual(assessment.json()["results"], [])
        self.assertEqual(assessment.json()["decisionStatus"], "insufficient_information")

    def test_another_user_cannot_override_a_requirement(self):
        requirement_id = self.client.get(
            f"/api/grantly/scholarships/{self.scholarship_id}"
        ).json()["requirements"][0]["id"]
        other_client = TestClient(app)
        try:
            registered = other_client.post(
                "/api/auth/register",
                json={"email": "other-reviewer@example.test", "password": "another correct horse"},
            )
            self.assertEqual(registered.status_code, 201, registered.text)
            denied = other_client.patch(
                f"/api/grantly/scholarships/{self.scholarship_id}/requirements/{requirement_id}/review",
                headers={"X-CSRF-Token": registered.json()["csrf_token"]},
                json={"expected_value": 8, "reason": "Attempt by another user."},
            )
            self.assertIn(denied.status_code, {403, 404})
        finally:
            other_client.close()

    def test_project_token_can_review_through_project_scoped_alias(self):
        project_id = str(uuid4())
        token = secrets.token_urlsafe(32)
        with database.get_session_factory()() as db:
            project = ResearchProject(
                id=project_id,
                access_token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
                owner_user_id=self.user_id,
                scholarship_name="Owned opportunity",
                input_version=1,
            )
            scholarship = db.get(ScholarshipRecord, self.scholarship_id)
            requirement = db.scalar(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.scholarship_id == self.scholarship_id
                )
            )
            scholarship.project_id = project_id
            requirement.project_id = project_id
            db.add(project)
            db.commit()
        self.client.cookies.clear()
        response = self.client.patch(
            f"/api/projects/{project_id}/requirements/{requirement.id}",
            headers={"X-Project-Token": token},
            json={"value": 8, "reason": "Verified with project capability token."},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["requirement"]["expectedValue"], 8)
        with database.get_session_factory()() as db:
            audit = db.scalar(
                select(RequirementOverrideAudit).where(
                    RequirementOverrideAudit.requirement_id == requirement.id
                )
            )
        self.assertEqual(audit.actor_type, "project_token")
        self.assertEqual(audit.actor_user_id, None)
        self.assertEqual(audit.actor_token_hash, hashlib.sha256(token.encode("utf-8")).hexdigest())

    def test_project_scholarship_reports_outdated_and_cross_source_conflicts(self):
        project_id = str(uuid4())
        run_id = str(uuid4())
        token = secrets.token_urlsafe(32)
        source_ids = [str(uuid4()), str(uuid4())]
        with database.get_session_factory()() as db:
            project = ResearchProject(
                id=project_id,
                access_token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
                owner_user_id=self.user_id,
                scholarship_name="Owned opportunity",
                input_version=2,
                latest_completed_run_id=run_id,
            )
            run = AnalysisRun(
                id=run_id,
                project_id=project_id,
                status="completed",
                input_version=1,
                input_snapshot={},
                model_name="test-model",
                prompt_version="test-prompt",
                report_json={},
            )
            db.add(project)
            db.flush()
            db.add(run)
            for index, source_id in enumerate(source_ids):
                db.add(ProjectSource(
                    id=source_id,
                    project_id=project_id,
                    source_type="pdf",
                    source_name=f"notice-{index}.pdf",
                    source_url=f"https://example.test/notice-{index}",
                    source_hash=f"{index:064x}",
                    pages_reviewed=1,
                    pages_with_text=1,
                    pages_without_text=0,
                    review_completeness="complete",
                    processing_status="ready",
                    page_texts=[],
                ))
            db.flush()
            scholarship = db.get(ScholarshipRecord, self.scholarship_id)
            scholarship.project_id = project_id
            requirement = db.scalar(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.scholarship_id == scholarship.id
                )
            )
            requirement.project_id = project_id
            requirement.source_id = source_ids[0]
            for index, source_id in enumerate(source_ids):
                db.add(CompiledScholarshipFact(
                    id=str(uuid4()),
                    scholarship_id=scholarship.id,
                    project_id=project_id,
                    source_id=source_id,
                    claim_id=f"amount-{index}",
                    fingerprint=f"{index + 1:064x}",
                    fact_type="award_amount",
                    value=str(50000 + index * 10000),
                    currency="INR",
                    payment_period="annual",
                    source_url=f"https://example.test/notice-{index}",
                    source_name=f"notice-{index}.pdf",
                    quotation=f"The annual award is ₹{50000 + index * 10000}.",
                    page_number=1,
                    validation_status="exact_match",
                    original_claim_text="The annual award is stated.",
                    application_cycle="2026-27",
                    applicant_category=None,
                    compiler_version="3",
                ))
            db.commit()
        response = self.client.get(
            f"/api/projects/{project_id}/scholarship",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertTrue(payload["is_outdated"])
        self.assertIsNone(payload["amount"])
        self.assertTrue(any("Conflicting award amount" in warning for warning in payload["warnings"]))
        self.assertEqual(payload["requirements"][0]["sourceEvidence"]["quotation"], "Applicants need a score of at least 7.5.")
        self.assertFalse(payload["requirements"][0]["isUserOverridden"])
        owner_session_response = self.client.get(f"/api/projects/{project_id}/scholarship")
        self.assertEqual(owner_session_response.status_code, 200, owner_session_response.text)

    def test_project_scholarship_without_completed_analysis_is_not_available(self):
        project_id = str(uuid4())
        token = secrets.token_urlsafe(32)
        with database.get_session_factory()() as db:
            db.add(ResearchProject(
                id=project_id,
                access_token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
                owner_user_id=self.user_id,
                scholarship_name="Not analyzed yet",
                input_version=1,
            ))
            db.commit()
        response = self.client.get(
            f"/api/projects/{project_id}/scholarship",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(response.status_code, 404)

    def test_user_scholarship_list_contains_only_owned_completed_projects_and_demo_seeds(self):
        own_project_id = str(uuid4())
        own_run_id = str(uuid4())
        other_project_id = str(uuid4())
        other_run_id = str(uuid4())
        other_scholarship_id = str(uuid4())
        with database.get_session_factory()() as db:
            other_user_id = str(uuid4())
            db.add(UserAccount(
                id=other_user_id,
                email="other-project-owner@example.test",
                normalized_email="other-project-owner@example.test",
                password_hash="test-hash",
            ))
            db.flush()
            for project_id, run_id, owner_id, name in [
                (own_project_id, own_run_id, self.user_id, "A's compiled record"),
                (other_project_id, other_run_id, other_user_id, "B's private record"),
            ]:
                db.add(ResearchProject(
                    id=project_id,
                    access_token_hash=hashlib.sha256(project_id.encode("utf-8")).hexdigest(),
                    owner_user_id=owner_id,
                    scholarship_name=name,
                    input_version=1,
                    latest_completed_run_id=run_id,
                ))
            db.flush()
            for project_id, run_id, _owner_id, _name in [
                (own_project_id, own_run_id, self.user_id, "A's compiled record"),
                (other_project_id, other_run_id, other_user_id, "B's private record"),
            ]:
                db.add(AnalysisRun(
                    id=run_id,
                    project_id=project_id,
                    status="completed",
                    input_version=1,
                    input_snapshot={},
                    model_name="test-model",
                    prompt_version="test-prompt",
                    report_json={},
                ))
            db.add(ScholarshipRecord(
                id=str(uuid4()),
                owner_user_id=self.user_id,
                project_id=own_project_id,
                title="A's compiled record",
                category="other",
                description="Owned",
                provenance="proofpath_compiled",
                is_demo=False,
            ))
            db.add(ScholarshipRecord(
                id=other_scholarship_id,
                owner_user_id=other_user_id,
                project_id=other_project_id,
                title="B's private record",
                category="other",
                description="Private",
                provenance="proofpath_compiled",
                is_demo=False,
            ))
            db.commit()

        response = self.client.get("/api/scholarships")
        self.assertEqual(response.status_code, 200, response.text)
        items = response.json()["scholarships"]
        titles = {item["title"] for item in items}
        self.assertIn("A's compiled record", titles)
        self.assertNotIn("B's private record", titles)
        self.assertNotIn("Owned opportunity", titles)
        self.assertTrue(all(item["is_demo"] for item in items if item["provenance"] == "fictional_demo"))

    def test_user_scholarship_list_empty_private_state_still_labels_demos(self):
        response = self.client.get("/api/scholarships")
        self.assertEqual(response.status_code, 200, response.text)
        items = response.json()["scholarships"]
        self.assertTrue(items)
        self.assertTrue(all(item["is_demo"] for item in items))

    def test_review_only_requirement_is_unscored_and_cannot_outrank_unverified_listing(self):
        empty_scholarship_id = str(uuid4())
        self._create_scholarship(self.user_id, empty_scholarship_id, "No verified requirements")
        with database.get_session_factory()() as db:
            review_requirement = db.scalar(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.scholarship_id == self.scholarship_id
                )
            )
            review_requirement.compilation_status = "needs_review"
            review_requirement.original_machine_value = 5
            review_requirement.normalized_value = "500000"
            review_requirement.normalization_details = {
                "raw_value": "5",
                "extracted_unit": "rupees per annum",
                "verification_note": "The extracted value and unit conflict with the source quotation.",
            }
            empty_requirement = db.scalar(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.scholarship_id == empty_scholarship_id
                )
            )
            empty_requirement.compilation_status = "superseded"
            db.commit()

        scholarship_response = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}")
        self.assertEqual(scholarship_response.status_code, 200, scholarship_response.text)
        serialized_requirement = scholarship_response.json()["requirements"][0]
        self.assertEqual(serialized_requirement["compilationStatus"], "needs_review")
        self.assertEqual(serialized_requirement["originalMachineValue"], 5)
        self.assertEqual(serialized_requirement["normalizedValue"], "500000")
        self.assertEqual(serialized_requirement["extractedUnit"], "rupees per annum")
        self.assertIn("conflict with the source quotation", serialized_requirement["verificationNote"])

        eligibility = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}/eligibility")
        self.assertEqual(eligibility.status_code, 200, eligibility.text)
        self.assertEqual(eligibility.json()["decisionStatus"], "insufficient_information")
        self.assertIsNone(eligibility.json()["readinessScore"])
        self.assertEqual(eligibility.json()["results"][0]["status"], "needs_review")

        response = self.client.get("/api/grantly/recommendations")
        self.assertEqual(response.status_code, 200, response.text)
        recommendations = {
            item["scholarship"]["id"]: item
            for item in response.json()["recommendations"]
            if item["scholarship"]["id"] in {self.scholarship_id, empty_scholarship_id}
        }
        review_only = recommendations[self.scholarship_id]
        no_verified_requirements = recommendations[empty_scholarship_id]
        self.assertIsNone(review_only["fitScore"])
        self.assertEqual(review_only["fitLabel"], "Insufficient information")
        self.assertEqual(review_only["reviewCount"], 1)
        self.assertIn("conflict with the source quotation", review_only["reviewWarnings"][0])
        self.assertIsNone(no_verified_requirements["fitScore"])
        self.assertEqual(review_only["fitLabel"], no_verified_requirements["fitLabel"])

    def test_review_only_requirement_does_not_change_approved_requirement_score(self):
        with database.get_session_factory()() as db:
            self._add_requirement(
                db,
                self.scholarship_id,
                field="familyIncome",
                label="Annual family income limit",
                expected_value=500000,
                compilation_status="needs_review",
                expected_currency="INR",
                expected_period="annual",
                normalization_details={"verification_note": "Confirm the source-derived amount."},
                original_machine_value=5,
            )
            db.commit()

        profile = self.client.patch(
            "/api/grantly/profile",
            headers=self.headers,
            json={"gpa": 8.1, "gpaScale": "10", "familyIncome": 400000, "incomePeriod": "annual", "incomeCurrency": "INR"},
        )
        self.assertEqual(profile.status_code, 200, profile.text)
        eligibility = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}/eligibility")
        self.assertEqual(eligibility.status_code, 200, eligibility.text)
        assessment = eligibility.json()
        self.assertEqual([result["status"] for result in assessment["results"]], ["matched", "needs_review"])
        self.assertEqual(assessment["readinessScore"], 100)
        self.assertEqual(assessment["decisionStatus"], "insufficient_information")

        response = self.client.get("/api/grantly/recommendations")
        recommendation = next(
            item for item in response.json()["recommendations"]
            if item["scholarship"]["id"] == self.scholarship_id
        )
        self.assertEqual(recommendation["fitScore"], 100)
        self.assertEqual(recommendation["reviewCount"], 1)
        self.assertTrue(any("1 of 1 active compiled requirements" in reason for reason in recommendation["reasons"]))

    def test_superseded_facts_are_separate_from_current_scholarship_values(self):
        with database.get_session_factory()() as db:
            for fact_type, value, cycle, quotation in (
                ("award_amount", "10000", "2024-25", "Original award for 2024-25: INR 10000."),
                ("award_amount", "50000", "2026-27", "Revised award for 2026-27: INR 50000."),
                ("deadline", "2025-10-15", "2024-25", "Original deadline for 2024-25: 15 October 2025."),
                ("deadline", "2026-12-15", "2026-27", "Extended deadline for 2026-27: 15 December 2026."),
            ):
                db.add(CompiledScholarshipFact(
                    id=str(uuid4()),
                    scholarship_id=self.scholarship_id,
                    project_id=None,
                    source_id=None,
                    claim_id=f"claim-{fact_type}-{cycle}",
                    fingerprint=str(uuid4()).replace("-", "") * 2,
                    fact_type=fact_type,
                    value=value,
                    currency="INR" if fact_type == "award_amount" else None,
                    payment_period="one_time" if fact_type == "award_amount" else None,
                    source_url="https://example.test/award",
                    source_name="official-notice.pdf",
                    quotation=quotation,
                    page_number=1,
                    validation_status="exact_match",
                    original_claim_text=quotation,
                    application_cycle=cycle,
                    applicant_category=None,
                    compiler_version="1",
                ))
            db.commit()

        response = self.client.get(f"/api/grantly/scholarships/{self.scholarship_id}")
        self.assertEqual(response.status_code, 200, response.text)
        scholarship = response.json()
        self.assertEqual(scholarship["amount"], 50000)
        self.assertNotEqual(scholarship["deadline"], "2025-10-15")
        self.assertEqual(
            {(fact["factType"], fact["value"], fact["status"]) for fact in scholarship["factHistory"]},
            {
                ("award_amount", "10000", "superseded"),
                ("deadline", "2025-10-15", "superseded"),
            },
        )
        self.assertTrue(all(fact["sourceEvidence"]["quotation"] for fact in scholarship["factHistory"]))

    def test_explicit_reviewer_approval_activates_a_review_requirement(self):
        with database.get_session_factory()() as db:
            requirement = db.scalar(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.scholarship_id == self.scholarship_id
                )
            )
            requirement.compilation_status = "needs_review"
            db.commit()
        response = self.client.patch(
            f"/api/grantly/scholarships/{self.scholarship_id}/requirements/{requirement.id}/review",
            headers=self.headers,
            json={"expected_value": 8, "reason": "Confirmed against the current official source."},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["requirement"]["compilationStatus"], "compiled")
        self.assertEqual(response.json()["requirement"]["expectedValue"], 8)

    def test_demo_catalogue_remains_explicitly_fictional_and_is_persistable(self):
        response = self.client.get("/api/grantly/scholarships")
        self.assertEqual(response.status_code, 200, response.text)
        opportunities = response.json()["scholarships"]
        self.assertEqual(len([item for item in opportunities if item["isDemo"]]), 6)
        demo = next(item for item in opportunities if item["id"] == "future-engineers")
        self.assertEqual(demo["provenance"], "fictional_demo")
        self.assertTrue(demo["title"])
        self.assertNotIn("sourceEvidence", demo["requirements"][0])

        saved = self.client.post(
            "/api/grantly/saved-scholarships",
            headers=self.headers,
            json={"scholarship_id": "future-engineers"},
        )
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual(
            self.client.get("/api/grantly/saved-scholarships").json()["scholarships"][0]["provenance"],
            "fictional_demo",
        )

    def test_authenticated_project_creation_links_owner_without_changing_token_access(self):
        response = self.client.post(
            "/api/projects",
            headers=self.headers,
            json={
                "scholarship_name": "Owned audit project",
                "enabled_requirement_keys": ["application_deadline"],
                "selected_subfields": {"application_deadline": ["Closing date"]},
            },
        )
        self.assertEqual(response.status_code, 201, response.text)
        project_id = response.json()["project"]["id"]
        with database.get_session_factory()() as db:
            project = db.get(ResearchProject, project_id)
        self.assertEqual(project.owner_user_id, self.user_id)
        loaded = self.client.get(
            f"/api/projects/{project_id}",
            headers={"X-Project-Token": response.json()["access_token"]},
        )
        self.assertEqual(loaded.status_code, 200, loaded.text)

    def test_anonymous_audit_can_be_claimed_by_authenticated_owner(self):
        anonymous_client = TestClient(app)
        try:
            response = anonymous_client.post(
                "/api/projects",
                json={
                    "scholarship_name": "Audited opportunity",
                    "enabled_requirement_keys": ["application_deadline"],
                    "selected_subfields": {"application_deadline": ["Closing date"]},
                },
            )
        finally:
            anonymous_client.close()
        self.assertEqual(response.status_code, 201, response.text)
        project_id = response.json()["project"]["id"]
        project_token = response.json()["access_token"]
        scholarship_id = str(uuid4())
        with database.get_session_factory()() as db:
            db.add(ScholarshipRecord(
                id=scholarship_id,
                owner_user_id=None,
                project_id=project_id,
                title="Audited opportunity",
                provider="Source-backed provider",
                amount=None,
                currency=None,
                deadline=None,
                study_level="all",
                category="other",
                description="Compiled from a saved audit.",
                source_url=None,
                provenance="proofpath_compiled",
                is_demo=False,
            ))
            db.commit()

        claim_url = f"/api/projects/{project_id}/claim"
        claim_headers = {"X-Project-Token": project_token}
        csrf_denied = self.client.post(claim_url, headers=claim_headers)
        self.assertEqual(csrf_denied.status_code, 403)
        claimed = self.client.post(claim_url, headers={**claim_headers, **self.headers})
        self.assertEqual(claimed.status_code, 200, claimed.text)
        self.assertEqual(claimed.json(), {"project_id": project_id, "scholarship_id": scholarship_id})
        with database.get_session_factory()() as db:
            project = db.get(ResearchProject, project_id)
            scholarship = db.get(ScholarshipRecord, scholarship_id)
        self.assertEqual(project.owner_user_id, self.user_id)
        self.assertEqual(scholarship.owner_user_id, self.user_id)

        retry = self.client.post(claim_url, headers={**claim_headers, **self.headers})
        self.assertEqual(retry.status_code, 200, retry.text)

        other_user_id = str(uuid4())
        with database.get_session_factory()() as db:
            db.add(UserAccount(
                id=other_user_id,
                email="other-owner@example.test",
                normalized_email="other-owner@example.test",
                password_hash="not-used",
                is_active=True,
            ))
            db.commit()
        anonymous_client = TestClient(app)
        try:
            other_project = anonymous_client.post(
                "/api/projects",
                json={
                    "scholarship_name": "Another user's audit",
                    "enabled_requirement_keys": ["application_deadline"],
                    "selected_subfields": {"application_deadline": ["Closing date"]},
                },
            )
        finally:
            anonymous_client.close()
        self.assertEqual(other_project.status_code, 201, other_project.text)
        other_project_id = other_project.json()["project"]["id"]
        other_project_token = other_project.json()["access_token"]
        with database.get_session_factory()() as db:
            db.get(ResearchProject, other_project_id).owner_user_id = other_user_id
            db.commit()
        denied_claim = self.client.post(
            f"/api/projects/{other_project_id}/claim",
            headers={"X-Project-Token": other_project_token, **self.headers},
        )
        self.assertEqual(denied_claim.status_code, 404)
        with database.get_session_factory()() as db:
            still_other_owned = db.get(ResearchProject, other_project_id)
        self.assertEqual(still_other_owned.owner_user_id, other_user_id)

if __name__ == "__main__":
    unittest.main()
