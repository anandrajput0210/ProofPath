from __future__ import annotations

import os
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import database
from app.ai_extraction import ExtractedClaim, GeminiExtraction
from app.database import CompiledScholarshipFact, RunClaim, ScholarshipRecord
from app.main import app


class Phase5PersistenceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "phase5-test.db"
        database.reset_database_for_tests(f"sqlite:///{db_path.as_posix()}")
        os.environ["GEMINI_API_KEY"] = "test-key-not-real"
        os.environ["GEMINI_MODEL"] = "test-model"
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        database.reset_database_for_tests("sqlite:///:memory:")
        self.temp_dir.cleanup()
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ.pop("GEMINI_MODEL", None)

    @staticmethod
    def pdf_bytes(text: str) -> bytes:
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 72), text)
        data = document.tobytes()
        document.close()
        return data

    @staticmethod
    def pdf_pages_bytes(texts: list[str]) -> bytes:
        document = pymupdf.open()
        for text in texts:
            page = document.new_page()
            page.insert_text((72, 72), text)
        data = document.tobytes()
        document.close()
        return data

    def create_project(self):
        response = self.client.post("/api/projects", json={
            "scholarship_name": "Phase Five Demo Scholarship",
            "target_application_cycle": "2026-27",
            "applicant_category": "Undergraduate",
            "enabled_requirement_keys": ["application_deadline"],
            "selected_subfields": {"application_deadline": ["Closing date"]},
        })
        self.assertEqual(response.status_code, 201, response.text)
        payload = response.json()
        return payload["project"], payload["access_token"]

    def add_pdf(self, project_id: str, token: str, text: str = "Applications must be submitted by 15 December 2026."):
        response = self.client.post(
            f"/api/projects/{project_id}/sources",
            headers={"X-Project-Token": token},
            files={"files": ("deadline-notice.pdf", self.pdf_bytes(text), "application/pdf")},
            data={"urls_json": "[]"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["sources"][0], text

    def add_pdf_pages(self, project_id: str, token: str, pages: list[str]):
        response = self.client.post(
            f"/api/projects/{project_id}/sources",
            headers={"X-Project-Token": token},
            files={"files": ("facts-notice.pdf", self.pdf_pages_bytes(pages), "application/pdf")},
            data={"urls_json": "[]"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["sources"][0]

    def mocked_extraction(self, sources, model_name=None, **kwargs):
        source = sources[0]
        page_number, page_text = source["page_texts"][0]
        quote = "Applications must be submitted by 15 December 2026."
        self.assertIn(quote, page_text)
        return GeminiExtraction(claims=[ExtractedClaim(
            requirement_key="application_deadline",
            source_id=source["source_id"],
            subfield="Closing date",
            claim_text="The closing date is 15 December 2026.",
            evidence_quote=quote,
            page_number=page_number,
            value_type="date",
            value="2026-12-15",
            currency="",
            unit_or_period="",
            application_cycle="2026-27",
            applicant_category="Undergraduate",
            date_role="closing",
        )])

    def test_create_project_token_auth_and_source_persistence(self):
        project, token = self.create_project()
        self.assertTrue(project["id"])
        self.assertEqual(len(token), 43)

        denied = self.client.get(f"/api/projects/{project['id']}", headers={"X-Project-Token": "wrong-token"})
        self.assertEqual(denied.status_code, 403)

        source, _ = self.add_pdf(project["id"], token)
        self.assertEqual(source["processing_status"], "ready")
        self.assertEqual(source["pages_with_text"], 1)

        loaded = self.client.get(f"/api/projects/{project['id']}", headers={"X-Project-Token": token})
        self.assertEqual(loaded.status_code, 200, loaded.text)
        self.assertEqual(len(loaded.json()["sources"]), 1)
        compiled = self.client.get(
            f"/api/projects/{project['id']}/compiled-requirements",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(compiled.status_code, 200, compiled.text)
        self.assertIsNone(compiled.json()["scholarship_id"])
        deadline_requirement = next(item for item in loaded.json()["requirements"] if item["requirement_key"] == "application_deadline")
        self.assertEqual(deadline_requirement["selected_subfields"], ["Closing date"])

    def test_analysis_run_persists_report_and_history(self):
        project, token = self.create_project()
        self.add_pdf(project["id"], token)
        with patch("app.project_api.extract_claims_for_sources_with_gemini", side_effect=self.mocked_extraction):
            started = self.client.post(
                f"/api/projects/{project['id']}/analysis-runs",
                headers={"X-Project-Token": token},
            )
        self.assertEqual(started.status_code, 202, started.text)
        run_id = started.json()["run_id"]

        run_response = self.client.get(
            f"/api/projects/{project['id']}/analysis-runs/{run_id}",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(run_response.status_code, 200)
        self.assertEqual(run_response.json()["status"], "completed")

        report_response = self.client.get(
            f"/api/projects/{project['id']}/report",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(report_response.status_code, 200, report_response.text)
        payload = report_response.json()
        self.assertFalse(payload["is_outdated"])
        self.assertEqual(payload["report"]["claim_count"], 1)
        self.assertEqual(payload["report"]["claims"][0]["validation_status"], "exact_match")

        compiled = self.client.get(
            f"/api/projects/{project['id']}/compiled-requirements",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(compiled.status_code, 200, compiled.text)
        self.assertEqual(compiled.json()["facts"][0]["fact_type"], "deadline")
        self.assertEqual(compiled.json()["facts"][0]["quotation"], "Applications must be submitted by 15 December 2026.")

        with database.get_session_factory()() as db:
            scholarship = db.scalar(
                select(ScholarshipRecord).where(ScholarshipRecord.project_id == project["id"])
            )
        self.assertIsNotNone(scholarship)
        self.assertEqual(compiled.json()["scholarship_id"], scholarship.id)
        with database.get_session_factory()() as db:
            facts = db.scalars(
                select(CompiledScholarshipFact).where(
                    CompiledScholarshipFact.scholarship_id == scholarship.id
                )
            ).all()
        self.assertEqual(scholarship.deadline, "2026-12-15")
        self.assertEqual(len(facts), 1)
        self.assertEqual(facts[0].fact_type, "deadline")
        self.assertEqual(facts[0].validation_status, "exact_match")

        history = self.client.get(
            f"/api/projects/{project['id']}/analysis-runs",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json()["runs"]), 1)

    def test_new_compilation_supersedes_requirements_absent_from_current_run(self):
        from app.analysis_engine import VerifiedClaim
        from app.database import ProjectSource, ResearchProject, ScholarshipRequirementRecord
        from app.grantly_api import RequirementReviewPatch, _apply_requirement_review
        from app.project_api import _persist_compilation, _row_to_source

        project, token = self.create_project()
        source_text = (
            "Applicants residing in Karnataka may apply. "
            "Annual family income must be at most INR 5 lakh."
        )
        source, _ = self.add_pdf(project["id"], token, source_text)
        residency_quote = "Applicants residing in Karnataka may apply."
        income_quote = "Annual family income must be at most INR 5 lakh."

        def claim(claim_id: str, quote: str, subfield: str, value_type: str, value: str | None, unit: str | None):
            return VerifiedClaim(
                claim_id=claim_id,
                requirement_key="eligibility",
                requirement_name="Eligibility criteria",
                source_name=source["source_name"],
                subfield=subfield,
                claim_text=quote,
                page_number=1,
                quotation=quote,
                validation_status="exact_match",
                value_type=value_type,
                value=value,
                currency="INR" if value_type == "money" else None,
                unit_or_period=unit,
                application_cycle="2026-27",
                applicant_category=None,
                date_role=None,
                source_id=source["id"],
                source_url=source.get("source_url"),
            )

        residency_claim = claim(
            "residency-claim", residency_quote, "Residency", "text", None, None,
        )
        income_claim = claim(
            "income-claim", income_quote, "Annual family income", "money", "5", "lakh per annum",
        )

        with database.get_session_factory()() as db:
            project_row = db.get(ResearchProject, project["id"])
            source_row = db.get(ProjectSource, source["id"])
            source_material = _row_to_source(source_row)
            _persist_compilation(
                db, project_row, "run-1", [residency_claim], [source_material],
                project["scholarship_name"], "2026-27", None,
            )
            db.commit()
            _persist_compilation(
                db, project_row, "run-2", [income_claim], [source_material],
                project["scholarship_name"], "2026-27", None,
            )
            db.commit()
            requirements = db.scalars(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.project_id == project["id"]
                )
            ).all()
            status_by_field = {item.field: item.compilation_status for item in requirements}
            self.assertEqual(status_by_field, {"state": "superseded", "familyIncome": "compiled"})

        response = self.client.get(
            f"/api/projects/{project['id']}/compiled-requirements",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item["field"] for item in response.json()["requirements"]], ["familyIncome"])
        self.assertEqual(
            [(item["field"], item["compilation_status"]) for item in response.json()["history"]["requirements"]],
            [("state", "superseded")],
        )

        with database.get_session_factory()() as db:
            project_row = db.get(ResearchProject, project["id"])
            scholarship_row = db.query(ScholarshipRecord).filter_by(project_id=project["id"]).one()
            income_requirement = db.scalar(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.project_id == project["id"],
                    ScholarshipRequirementRecord.field == "familyIncome",
                )
            )
            _apply_requirement_review(
                db,
                scholarship_row,
                income_requirement,
                RequirementReviewPatch(
                    expected_value=400000,
                    reason="Confirmed against the current source quotation.",
                ),
                user=None,
                actor_type="project_token",
                actor_token_hash="test-token-hash",
            )
            _persist_compilation(
                db, project_row, "run-3", [income_claim], [source_material],
                project["scholarship_name"], "2026-27", None,
            )
            db.commit()
            all_requirements = db.scalars(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.project_id == project["id"]
                )
            ).all()
        self.assertEqual(len(all_requirements), 2)
        self.assertEqual(
            sum(item.compilation_status == "compiled" for item in all_requirements),
            1,
        )
        current_income = next(item for item in all_requirements if item.field == "familyIncome")
        self.assertEqual(current_income.expected_value, "500000")
        self.assertEqual(current_income.original_machine_value, "5")
        self.assertEqual(current_income.reviewer_override, {"expected_value": 400000})
        self.assertTrue(current_income.is_user_overridden)

    def test_income_unit_conflict_is_persisted_with_review_evidence(self):
        from app.analysis_engine import VerifiedClaim
        from app.database import ProjectSource, ResearchProject, ScholarshipRequirementRecord
        from app.project_api import _persist_compilation, _row_to_source

        project, token = self.create_project()
        quote = "Annual family income must not exceed INR 5 lakh."
        source, _ = self.add_pdf(project["id"], token, quote)
        claim = VerifiedClaim(
            claim_id="income-unit-conflict",
            requirement_key="eligibility",
            requirement_name="Eligibility criteria",
            source_name=source["source_name"],
            subfield="Annual family income",
            claim_text=quote,
            page_number=1,
            quotation=quote,
            validation_status="exact_match",
            value_type="money",
            value="5",
            currency="INR",
            unit_or_period="rupees per annum",
            application_cycle="2026-27",
            applicant_category=None,
            date_role=None,
            source_id=source["id"],
            source_url=source.get("source_url"),
        )

        with database.get_session_factory()() as db:
            project_row = db.get(ResearchProject, project["id"])
            source_row = db.get(ProjectSource, source["id"])
            _persist_compilation(
                db,
                project_row,
                "review-run",
                [claim],
                [_row_to_source(source_row)],
                project["scholarship_name"],
                "2026-27",
                None,
            )
            db.commit()
            stored = db.scalar(
                select(ScholarshipRequirementRecord).where(
                    ScholarshipRequirementRecord.project_id == project["id"]
                )
            )
            self.assertEqual(stored.compilation_status, "needs_review")
            self.assertEqual(stored.original_machine_value, "5")
            self.assertEqual(stored.normalized_value, "500000")
            self.assertEqual(stored.quotation, quote)
            self.assertEqual(stored.normalization_details["extracted_unit"], "rupees per annum")
            self.assertIn("conflicts with the source-derived", stored.normalization_details["verification_note"])
            scholarship = db.scalar(
                select(ScholarshipRecord).where(ScholarshipRecord.project_id == project["id"])
            )
            self.assertIsNone(scholarship.amount)
            self.assertIsNone(scholarship.deadline)

        response = self.client.get(
            f"/api/projects/{project['id']}/compiled-requirements",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(response.status_code, 200, response.text)
        requirement = response.json()["requirements"][0]
        self.assertEqual(requirement["compilation_status"], "needs_review")
        self.assertEqual(requirement["original_machine_value"], "5")
        self.assertEqual(requirement["normalized_value"], "500000")
        self.assertEqual(requirement["normalization_details"]["extracted_unit"], "rupees per annum")
        self.assertEqual(requirement["quotation"], quote)
        self.assertIn("conflicts with the source-derived", requirement["normalization_details"]["verification_note"])

    def test_superseded_facts_are_separate_from_current_values_and_idempotent(self):
        from app.analysis_engine import VerifiedClaim
        from app.database import CompiledScholarshipFact, ProjectSource, ResearchProject, ScholarshipRecord
        from app.project_api import _persist_compilation, _row_to_source

        project, token = self.create_project()
        source_texts = [
            "Original 2024-25 award amount: INR 100000.",
            "Revised 2026-27 award amount: INR 200000.",
            "Original 2024-25 application deadline: 2025-10-15.",
            "Extended 2026-27 application deadline: 2026-12-15.",
        ]
        source = self.add_pdf_pages(project["id"], token, source_texts)

        def claim(claim_id, requirement_key, quote, value_type, value, cycle, page_number, currency=None, unit=None, date_role=None):
            return VerifiedClaim(
                claim_id=claim_id,
                requirement_key=requirement_key,
                requirement_name="Scholarship details",
                source_name=source["source_name"],
                subfield="Award amount" if requirement_key == "scholarship_amount" else "Closing date",
                claim_text=quote,
                page_number=page_number,
                quotation=quote,
                validation_status="exact_match",
                value_type=value_type,
                value=value,
                currency=currency,
                unit_or_period=unit,
                application_cycle=cycle,
                applicant_category=None,
                date_role=date_role,
                source_id=source["id"],
                source_url=source.get("source_url"),
            )

        old_claims = [
            claim("old-award", "scholarship_amount", source_texts[0], "money", "100000", "2024-25", 1, "INR"),
            claim("old-deadline", "application_deadline", source_texts[2], "date", "2025-10-15", "2024-25", 3, date_role="closing"),
        ]
        current_claims = [
            claim("new-award", "scholarship_amount", source_texts[1], "money", "200000", "2026-27", 2, "INR"),
            claim("new-deadline", "application_deadline", source_texts[3], "date", "2026-12-15", "2026-27", 4, date_role="closing"),
        ]

        with database.get_session_factory()() as db:
            project_row = db.get(ResearchProject, project["id"])
            source_row = db.get(ProjectSource, source["id"])
            material = _row_to_source(source_row)
            _persist_compilation(
                db, project_row, "old-facts", old_claims, [material],
                project["scholarship_name"], "2024-25", None,
            )
            db.commit()
            _persist_compilation(
                db, project_row, "current-facts", current_claims, [material],
                project["scholarship_name"], "2026-27", None,
            )
            db.commit()
            _persist_compilation(
                db, project_row, "retry-current-facts", current_claims, [material],
                project["scholarship_name"], "2026-27", None,
            )
            db.commit()
            scholarship = db.scalar(select(ScholarshipRecord).where(ScholarshipRecord.project_id == project["id"]))
            facts = db.scalars(
                select(CompiledScholarshipFact).where(CompiledScholarshipFact.scholarship_id == scholarship.id)
            ).all()
            self.assertEqual(scholarship.amount, 200000)
            self.assertEqual(scholarship.deadline, "2026-12-15")
            self.assertEqual(len(facts), 4)

        response = self.client.get(
            f"/api/projects/{project['id']}/compiled-requirements",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(len(payload["facts"]), 4)
        self.assertEqual(
            {(fact["fact_type"], fact["value"]) for fact in payload["active_facts"]},
            {("award_amount", "200000"), ("deadline", "2026-12-15")},
        )
        self.assertEqual(
            {(fact["fact_type"], fact["value"]) for fact in payload["history"]["facts"]},
            {("award_amount", "100000"), ("deadline", "2025-10-15")},
        )

    def test_edit_marks_last_report_outdated_but_preserves_it(self):
        project, token = self.create_project()
        self.add_pdf(project["id"], token)
        with patch("app.project_api.extract_claims_for_sources_with_gemini", side_effect=self.mocked_extraction):
            start = self.client.post(f"/api/projects/{project['id']}/analysis-runs", headers={"X-Project-Token": token})
        self.assertEqual(start.status_code, 202)

        update = self.client.patch(
            f"/api/projects/{project['id']}",
            headers={"X-Project-Token": token},
            json={
                "scholarship_name": "Phase Five Demo Scholarship Updated",
                "target_application_cycle": "2027-28",
                "applicant_category": "Undergraduate",
                "enabled_requirement_keys": ["application_deadline"],
                "selected_subfields": {"application_deadline": ["Closing date"]},
            },
        )
        self.assertEqual(update.status_code, 200, update.text)
        report = self.client.get(f"/api/projects/{project['id']}/report", headers={"X-Project-Token": token})
        self.assertEqual(report.status_code, 200)
        self.assertTrue(report.json()["is_outdated"])
        self.assertEqual(report.json()["report"]["scholarship_name"], "Phase Five Demo Scholarship")

    def test_compilation_failure_rolls_back_report_records_and_marks_run_failed(self):
        project, token = self.create_project()
        self.add_pdf(project["id"], token)
        with (
            patch("app.project_api.extract_claims_for_sources_with_gemini", side_effect=self.mocked_extraction),
            patch("app.project_api._persist_compilation", side_effect=RuntimeError("compiler persistence failed")),
        ):
            started = self.client.post(
                f"/api/projects/{project['id']}/analysis-runs",
                headers={"X-Project-Token": token},
            )
        self.assertEqual(started.status_code, 202, started.text)
        run_id = started.json()["run_id"]

        run_response = self.client.get(
            f"/api/projects/{project['id']}/analysis-runs/{run_id}",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(run_response.json()["status"], "failed")
        with database.get_session_factory()() as db:
            claims = db.scalars(select(RunClaim).where(RunClaim.run_id == run_id)).all()
            scholarship = db.scalar(
                select(ScholarshipRecord).where(ScholarshipRecord.project_id == project["id"])
            )
        self.assertEqual(claims, [])
        self.assertIsNone(scholarship)

    def test_inquiry_draft_uses_only_validated_claims_from_selected_completed_run(self):
        project, token = self.create_project()
        self.add_pdf(project["id"], token)
        with patch("app.project_api.extract_claims_for_sources_with_gemini", side_effect=self.mocked_extraction):
            started = self.client.post(
                f"/api/projects/{project['id']}/analysis-runs",
                headers={"X-Project-Token": token},
            )
        self.assertEqual(started.status_code, 202, started.text)
        run_id = started.json()["run_id"]

        # Editing current inputs after this run must not rewrite the historical email context.
        update = self.client.patch(
            f"/api/projects/{project['id']}",
            headers={"X-Project-Token": token},
            json={
                "scholarship_name": "Updated Scholarship Name",
                "target_application_cycle": "2027-28",
                "applicant_category": "Postgraduate",
                "enabled_requirement_keys": ["application_deadline"],
                "selected_subfields": {"application_deadline": ["Closing date"]},
            },
        )
        self.assertEqual(update.status_code, 200, update.text)

        with patch("app.project_api._generate_inquiry_email", return_value={
            "subject": "Clarification requested: application deadline",
            "body": "Dear Scholarship Team,\n\nPlease confirm the current closing date for the 2026-27 cycle.\n\nRegards,\n[Your name]",
        }) as generate:
            response = self.client.post(
                f"/api/projects/{project['id']}/analysis-runs/{run_id}/inquiry-draft",
                headers={"X-Project-Token": token},
                json={"requirement_key": "application_deadline", "finding_ids": [], "subfield": "Closing date"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["requirement_name"], "Application deadline and cycle")
        self.assertIn("Clarification requested", payload["subject"])
        self.assertTrue(payload["has_validated_evidence"])
        self.assertEqual(payload["subfield_name"], "Closing date")
        self.assertEqual(payload["evidence_references"], [{"source_name": "deadline-notice.pdf", "page_number": 1, "quotation": "Applications must be submitted by 15 December 2026.", "validation_status": "exact_match"}])
        kwargs = generate.call_args.kwargs
        self.assertEqual(len(kwargs["claims"]), 1)
        self.assertEqual(kwargs["claims"][0]["validation_status"], "exact_match")
        self.assertEqual(kwargs["claims"][0]["page_number"], 1)
        self.assertEqual(kwargs["scholarship_name"], "Phase Five Demo Scholarship")
        self.assertEqual(kwargs["target_cycle"], "2026-27")
        self.assertEqual(kwargs["applicant_category"], "Undergraduate")

    def test_inquiry_draft_marks_no_validated_evidence_truthfully(self):
        project, token = self.create_project()
        self.add_pdf(project["id"], token)
        with patch("app.project_api.extract_claims_for_sources_with_gemini", return_value=GeminiExtraction(claims=[])):
            started = self.client.post(
                f"/api/projects/{project['id']}/analysis-runs",
                headers={"X-Project-Token": token},
            )
        self.assertEqual(started.status_code, 202, started.text)
        run_id = started.json()["run_id"]

        with patch("app.project_api._generate_inquiry_email", return_value={
            "subject": "Clarification requested: closing date",
            "body": "Dear Scholarship Team, please confirm the current closing date for this requirement. Regards, [Your name]",
        }) as generate:
            response = self.client.post(
                f"/api/projects/{project['id']}/analysis-runs/{run_id}/inquiry-draft",
                headers={"X-Project-Token": token},
                json={"requirement_key": "application_deadline", "finding_ids": [], "subfield": "Closing date"},
            )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertFalse(payload["has_validated_evidence"])
        self.assertEqual(payload["evidence_references"], [])
        self.assertEqual(generate.call_args.kwargs["claims"], [])
        self.assertEqual(generate.call_args.kwargs["subfield_name"], "Closing date")

    def test_inquiry_draft_requires_project_access_token(self):
        project, token = self.create_project()
        response = self.client.post(
            f"/api/projects/{project['id']}/analysis-runs/not-a-run/inquiry-draft",
            json={"requirement_key": "application_deadline"},
        )
        self.assertEqual(response.status_code, 401)

    def test_failed_rerun_does_not_overwrite_last_successful_report(self):
        project, token = self.create_project()
        self.add_pdf(project["id"], token)
        with patch("app.project_api.extract_claims_for_sources_with_gemini", side_effect=self.mocked_extraction):
            first = self.client.post(f"/api/projects/{project['id']}/analysis-runs", headers={"X-Project-Token": token})
        self.assertEqual(first.status_code, 202)
        first_run_id = first.json()["run_id"]

        with patch("app.project_api.extract_claims_for_sources_with_gemini", side_effect=RuntimeError("Synthetic model failure")):
            second = self.client.post(f"/api/projects/{project['id']}/analysis-runs", headers={"X-Project-Token": token})
        self.assertEqual(second.status_code, 202)
        second_run_id = second.json()["run_id"]
        second_status = self.client.get(
            f"/api/projects/{project['id']}/analysis-runs/{second_run_id}",
            headers={"X-Project-Token": token},
        ).json()
        self.assertEqual(second_status["status"], "failed")

        latest = self.client.get(f"/api/projects/{project['id']}/report", headers={"X-Project-Token": token})
        self.assertEqual(latest.status_code, 200)
        self.assertEqual(latest.json()["run_id"], first_run_id)
        self.assertNotEqual(latest.json()["run_id"], second_run_id)

    def test_failed_source_is_persisted_and_does_not_count_as_analyzed(self):
        project, token = self.create_project()
        response = self.client.post(
            f"/api/projects/{project['id']}/sources",
            headers={"X-Project-Token": token},
            files={"files": ("broken.pdf", b"not-a-pdf", "application/pdf")},
            data={"urls_json": "[]"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.assertEqual(response.json()["sources"][0]["processing_status"], "failed")

    def test_pdf_binary_not_returned_but_extracted_source_survives(self):
        project, token = self.create_project()
        source, _ = self.add_pdf(project["id"], token)
        self.assertNotIn("page_texts", source)
        loaded = self.client.get(f"/api/projects/{project['id']}", headers={"X-Project-Token": token}).json()
        self.assertEqual(loaded["sources"][0]["source_name"], source["source_name"])

    def test_persistence_status_reports_local_sqlite_without_secrets(self):
        response = self.client.get("/api/persistence/status")
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertTrue(payload["database_ready"])
        self.assertEqual(payload["database_dialect"], "sqlite")
        self.assertFalse(payload["original_pdf_binaries_retained"])

    def test_active_run_prevents_duplicate_run_and_input_mutation(self):
        from app.database import AnalysisRun, get_session_factory, utc_now
        project, token = self.create_project()
        session = get_session_factory()()
        try:
            session.add(AnalysisRun(
                id="active-run-test", project_id=project["id"], status="running", input_version=1,
                input_snapshot={"source_ids": [], "enabled_requirement_keys": ["application_deadline"], "selected_subfields": {}},
                model_name="test-model", prompt_version="test", started_at=utc_now(),
            ))
            session.commit()
        finally:
            session.close()
        run_response = self.client.post(f"/api/projects/{project['id']}/analysis-runs", headers={"X-Project-Token": token})
        self.assertEqual(run_response.status_code, 409)
        patch_response = self.client.patch(
            f"/api/projects/{project['id']}", headers={"X-Project-Token": token},
            json={
                "scholarship_name": "Changed While Running",
                "target_application_cycle": "2026-27",
                "applicant_category": "Undergraduate",
                "enabled_requirement_keys": ["application_deadline"],
                "selected_subfields": {"application_deadline": ["Closing date"]},
            },
        )
        self.assertEqual(patch_response.status_code, 409)

    def test_persisted_record_ids_fit_postgresql_varchar_36_and_link_correctly(self):
        from app.database import (
            AnalysisRun, FindingClaim, RunClaim, RunFinding,
            RunVerificationTask, get_session_factory, utc_now,
        )
        from app.project_api import _persist_report_records

        project, token = self.create_project()
        source, _ = self.add_pdf(project["id"], token)
        run_id = "a3e94a12-6054-4f1e-9a3f-4a52c7c7f0e1"
        session = get_session_factory()()
        try:
            session.add(AnalysisRun(
                id=run_id, project_id=project["id"], status="running", input_version=1,
                input_snapshot={}, model_name="test-model", prompt_version="test", started_at=utc_now(),
            ))
            session.flush()

            class FakeRecord:
                def __init__(self, payload, **fields):
                    self._payload = payload
                    for name, value in fields.items():
                        setattr(self, name, value)

                def model_dump(self, mode="json"):
                    return self._payload

            claim = FakeRecord(
                {"claim_id": "claim-1"}, claim_id="claim-1", source_id=source["id"],
                requirement_key="application_deadline", page_number=1, validation_status="exact_match",
            )
            finding = FakeRecord(
                {"finding_id": "finding-1"}, finding_id="finding-1",
                requirement_key="application_deadline", finding_type="potential_conflict",
                severity="medium", claim_ids=["claim-1"],
            )
            task = FakeRecord(
                {"task_id": "task-1"}, task_id="task-1",
                requirement_key="application_deadline", priority="high",
            )
            report = SimpleNamespace(claims=[claim], findings=[finding], verification_tasks=[task])
            _persist_report_records(session, project["id"], run_id, report)
            session.commit()

            claim_row = session.query(RunClaim).one()
            finding_row = session.query(RunFinding).one()
            task_row = session.query(RunVerificationTask).one()
            relation = session.query(FindingClaim).one()
            self.assertLessEqual(len(claim_row.id), 36)
            self.assertLessEqual(len(finding_row.id), 36)
            self.assertLessEqual(len(task_row.id), 36)
            self.assertLessEqual(len(relation.id), 36)
            self.assertEqual(relation.claim_id, claim_row.id)
            self.assertEqual(relation.finding_id, finding_row.id)
        finally:
            session.close()

    def test_delete_project_cascades_sources_runs_and_claim_records(self):
        from app.database import (
            AnalysisRun, ProjectSource, ResearchProject, RunClaim,
            get_session_factory,
        )

        project, token = self.create_project()
        self.add_pdf(project["id"], token)
        with patch("app.project_api.extract_claims_for_sources_with_gemini", side_effect=self.mocked_extraction):
            started = self.client.post(
                f"/api/projects/{project['id']}/analysis-runs",
                headers={"X-Project-Token": token},
            )
        self.assertEqual(started.status_code, 202, started.text)

        deleted = self.client.delete(
            f"/api/projects/{project['id']}",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(deleted.status_code, 200, deleted.text)
        missing = self.client.get(
            f"/api/projects/{project['id']}",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(missing.status_code, 404)

        session = get_session_factory()()
        try:
            self.assertIsNone(session.get(ResearchProject, project["id"]))
            self.assertEqual(session.query(ProjectSource).filter_by(project_id=project["id"]).count(), 0)
            self.assertEqual(session.query(AnalysisRun).filter_by(project_id=project["id"]).count(), 0)
            self.assertEqual(session.query(RunClaim).filter_by(project_id=project["id"]).count(), 0)
        finally:
            session.close()

    def test_restart_recovery_marks_queued_run_failed(self):
        from app.database import AnalysisRun, get_session_factory, utc_now
        from app.project_api import recover_interrupted_runs
        project, _token = self.create_project()
        session = get_session_factory()()
        try:
            session.add(AnalysisRun(
                id="interrupted-run-test", project_id=project["id"], status="queued", input_version=1,
                input_snapshot={"source_ids": [], "enabled_requirement_keys": ["application_deadline"], "selected_subfields": {}},
                model_name="test-model", prompt_version="test", created_at=utc_now(),
            ))
            session.commit()
        finally:
            session.close()
        recover_interrupted_runs()
        session = get_session_factory()()
        try:
            run = session.get(AnalysisRun, "interrupted-run-test")
            self.assertEqual(run.status, "failed")
            self.assertIn("server restarted", run.error_message.lower())
        finally:
            session.close()


if __name__ == "__main__":
    unittest.main()
