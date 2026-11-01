from __future__ import annotations

import os
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

import pymupdf
from fastapi.testclient import TestClient

from app import database
from app.ai_extraction import ExtractedClaim, GeminiExtraction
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

    def add_pdf(self, project_id: str, token: str):
        text = "Applications must be submitted by 15 December 2026."
        response = self.client.post(
            f"/api/projects/{project_id}/sources",
            headers={"X-Project-Token": token},
            files={"files": ("deadline-notice.pdf", self.pdf_bytes(text), "application/pdf")},
            data={"urls_json": "[]"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["sources"][0], text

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

        history = self.client.get(
            f"/api/projects/{project['id']}/analysis-runs",
            headers={"X-Project-Token": token},
        )
        self.assertEqual(history.status_code, 200)
        self.assertEqual(len(history.json()["runs"]), 1)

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
