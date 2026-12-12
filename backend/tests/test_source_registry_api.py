from __future__ import annotations

import os
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from app import database
from app.database import ScholarshipRecord, ScholarshipSource
from app.main import app
from app.source_ingestion import SourceIngestionError, SourceMaterial


class ScholarshipSourceRegistryApiTests(unittest.TestCase):
    def setUp(self):
        self.previous_cookie_secure = os.environ.get("SESSION_COOKIE_SECURE")
        self.previous_reviewers = os.environ.get("SOURCE_REGISTRY_REVIEWER_EMAILS")
        os.environ["SESSION_COOKIE_SECURE"] = "false"
        os.environ["SOURCE_REGISTRY_REVIEWER_EMAILS"] = "registry-reviewer@example.test"
        self.temp_dir = tempfile.TemporaryDirectory()
        db_path = Path(self.temp_dir.name) / "source-registry-test.db"
        database.reset_database_for_tests(f"sqlite:///{db_path.as_posix()}")
        self.client = TestClient(app)
        response = self.client.post(
            "/api/auth/register",
            json={"email": "registry-reviewer@example.test", "password": "correct horse battery"},
        )
        self.assertEqual(response.status_code, 201, response.text)
        self.csrf = response.json()["csrf_token"]
        self.headers = {"X-CSRF-Token": self.csrf}

    def tearDown(self):
        self.client.close()
        database.reset_database_for_tests("sqlite:///:memory:")
        self.temp_dir.cleanup()
        if self.previous_cookie_secure is None:
            os.environ.pop("SESSION_COOKIE_SECURE", None)
        else:
            os.environ["SESSION_COOKIE_SECURE"] = self.previous_cookie_secure
        if self.previous_reviewers is None:
            os.environ.pop("SOURCE_REGISTRY_REVIEWER_EMAILS", None)
        else:
            os.environ["SOURCE_REGISTRY_REVIEWER_EMAILS"] = self.previous_reviewers

    def _create_and_approve_source(self):
        created = self.client.post(
            "/api/grantly/sources",
            headers=self.headers,
            json={
                "organization": "Synthetic Example Foundation",
                "official_website": "https://example.test",
                "source_type": "foundation",
                "jurisdiction": "India",
                "supported_schemes": [],
                "access_notes": "Synthetic test source only.",
            },
        )
        self.assertEqual(created.status_code, 201, created.text)
        source_id = created.json()["id"]
        before_approval = self.client.post(
            f"/api/grantly/sources/{source_id}/ingestions",
            headers=self.headers,
            json={"url": "https://example.test/award"},
        )
        self.assertEqual(before_approval.status_code, 409)
        approved = self.client.patch(
            f"/api/grantly/sources/{source_id}/review",
            headers=self.headers,
            json={
                "verification_status": "verified",
                "ingestion_method": "public_html",
                "reliability_metadata": {"status": "reviewed", "official_host_match": True},
                "access_notes": "Synthetic fixture source; public HTML ingestion allowed for this test.",
            },
        )
        self.assertEqual(approved.status_code, 200, approved.text)
        return source_id

    def test_initial_source_coverage_is_cautious_and_unsupported_methods_stay_disabled(self):
        response = self.client.get("/api/grantly/sources/coverage")
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(len(data["coverage"]), 4)
        national = next(item for item in data["sources"] if item["organization"] == "National Scholarship Portal")
        self.assertEqual(national["verificationStatus"], "unverified")
        self.assertEqual(national["ingestionMethod"], "manual_review_only")

    def test_source_registration_ingestion_deduplication_and_retry(self):
        source_id = self._create_and_approve_source()
        material = SourceMaterial(
            source_id="fixture",
            source_name="Synthetic Award",
            source_type="url",
            source_url="https://example.test/award",
            pages_reviewed=1,
            pages_with_text=1,
            pages_without_text=0,
            page_texts=[(1, "Synthetic Award is listed by Example Foundation.")],
        )
        with patch("app.source_registry_api.fetch_url_source", new_callable=AsyncMock) as fetch:
            fetch.side_effect = SourceIngestionError("temporary synthetic retrieval failure")
            failed = self.client.post(
                f"/api/grantly/sources/{source_id}/ingestions",
                headers=self.headers,
                json={"url": "https://example.test/award"},
            )
            self.assertEqual(failed.status_code, 502)
            self.assertTrue(failed.json()["detail"]["retryable"])
            failed_id = failed.json()["detail"]["ingestionId"]
            failed_row = self.client.get(f"/api/grantly/sources/{source_id}/ingestions")
            self.assertEqual(failed_row.json()["ingestions"][0]["id"], failed_id)
            self.assertEqual(failed_row.json()["ingestions"][0]["status"], "failed")

            fetch.side_effect = None
            fetch.return_value = material
            succeeded = self.client.post(
                f"/api/grantly/sources/{source_id}/ingestions",
                headers=self.headers,
                json={"url": "https://example.test/award"},
            )
            self.assertEqual(succeeded.json()["status"], "succeeded")
            duplicate = self.client.post(
                f"/api/grantly/sources/{source_id}/ingestions",
                headers=self.headers,
                json={"url": "https://example.test/award"},
            )
            self.assertEqual(duplicate.json()["status"], "duplicate")
            self.assertEqual(duplicate.json()["duplicateOf"], succeeded.json()["id"])

        rejected_host = self.client.post(
            f"/api/grantly/sources/{source_id}/ingestions",
            headers=self.headers,
            json={"url": "https://other.example.test/award"},
        )
        self.assertEqual(rejected_host.status_code, 422)

    def test_reviewed_evidence_publishes_and_enters_existing_eligibility_flow(self):
        source_id = self._create_and_approve_source()
        source_text = (
            "Synthetic Award is offered by Synthetic Foundation for academic year 2026-27. "
            "Applications close on 2026-12-30. Minimum CGPA is 7.5 out of 10."
        )
        material = SourceMaterial(
            source_id="fixture",
            source_name="Synthetic Award Notice",
            source_type="url",
            source_url="https://example.test/award",
            pages_reviewed=1,
            pages_with_text=1,
            pages_without_text=0,
            page_texts=[(1, source_text)],
        )
        with patch("app.source_registry_api.fetch_url_source", new_callable=AsyncMock, return_value=material):
            ingestion = self.client.post(
                f"/api/grantly/sources/{source_id}/ingestions",
                headers=self.headers,
                json={"url": "https://example.test/award"},
            )
        self.assertEqual(ingestion.json()["status"], "succeeded")
        draft = self.client.post(
            f"/api/grantly/sources/{source_id}/scholarships",
            headers=self.headers,
            json={
                "ingestion_id": ingestion.json()["id"],
                "title": "Synthetic Award",
                "provider": "Synthetic Foundation",
                "academic_year": "2026-27",
                "deadline": "2026-12-30",
                "scheme_status": "open",
                "requirements": [{
                    "label": "Minimum CGPA 7.5 / 10",
                    "field": "gpa",
                    "operator": "greater_than_or_equal",
                    "expected_value": 7.5,
                    "expected_value_scale": "10",
                    "original_wording": "Minimum CGPA is 7.5 out of 10.",
                    "quotation": "Minimum CGPA is 7.5 out of 10.",
                }],
                "evidence": [
                    {"field_name": "title", "original_wording": "Synthetic Award", "quotation": "Synthetic Award", "normalized_value": "Synthetic Award"},
                    {"field_name": "provider", "original_wording": "Synthetic Foundation", "quotation": "Synthetic Foundation", "normalized_value": "Synthetic Foundation"},
                    {"field_name": "academicYear", "original_wording": "academic year 2026-27", "quotation": "academic year 2026-27", "normalized_value": "2026-27"},
                    {"field_name": "deadline", "original_wording": "Applications close on 2026-12-30.", "quotation": "Applications close on 2026-12-30.", "normalized_value": "2026-12-30"},
                    {"field_name": "schemeStatus", "original_wording": "Applications close on 2026-12-30.", "quotation": "Applications close on 2026-12-30.", "normalized_value": "open"},
                    {"field_name": "requirement:0", "original_wording": "Minimum CGPA is 7.5 out of 10.", "quotation": "Minimum CGPA is 7.5 out of 10.", "normalized_value": 7.5},
                ],
            },
        )
        self.assertEqual(draft.status_code, 201, draft.text)
        not_published = self.client.get(f"/api/grantly/scholarships/{draft.json()['id']}")
        self.assertEqual(not_published.status_code, 404)
        refused_publish = self.client.post(
            f"/api/grantly/sources/scholarships/{draft.json()['id']}/publish",
            headers=self.headers,
        )
        self.assertEqual(refused_publish.status_code, 409)

        queue = self.client.get("/api/grantly/sources/review-queue")
        self.assertEqual(queue.status_code, 200)
        pending = queue.json()["scholarships"][0]
        self.assertEqual(len(pending["evidence"]), 6)
        for item in pending["evidence"]:
            response = self.client.patch(
                f"/api/grantly/sources/evidence/{item['id']}/review",
                headers=self.headers,
                json={"verification_status": "verified", "reason": "Confirmed against synthetic quoted source text."},
            )
            self.assertEqual(response.status_code, 200, response.text)
        published = self.client.post(
            f"/api/grantly/sources/scholarships/{draft.json()['id']}/publish",
            headers=self.headers,
        )
        self.assertEqual(published.status_code, 200, published.text)
        opportunity = self.client.get(f"/api/grantly/scholarships/{draft.json()['id']}")
        self.assertEqual(opportunity.status_code, 200)
        self.assertEqual(opportunity.json()["academicYear"], "2026-27")
        self.assertEqual(opportunity.json()["requirements"][0]["compilationStatus"], "compiled")
        eligibility = self.client.get(f"/api/grantly/scholarships/{draft.json()['id']}/eligibility")
        self.assertEqual(eligibility.status_code, 200)
        self.assertEqual(eligibility.json()["decisionStatus"], "insufficient_information")
        recommendation = next(
            item for item in self.client.get("/api/grantly/recommendations").json()["recommendations"]
            if item["scholarship"]["id"] == draft.json()["id"]
        )
        self.assertIsNone(recommendation["fitScore"])

        revision_text = (
            "Synthetic Award is offered by Synthetic Foundation for academic year 2026-27. "
            "Applications close on 2027-06-30. Applications are open. Revised 2026-11-25. "
            "Minimum CGPA is 7.5 out of 10."
        )
        revision_material = SourceMaterial(
            source_id="fixture-revision",
            source_name="Synthetic Award Revised Notice",
            source_type="url",
            source_url="https://example.test/award-revised",
            pages_reviewed=1,
            pages_with_text=1,
            pages_without_text=0,
            page_texts=[(1, revision_text)],
        )
        with patch("app.source_registry_api.fetch_url_source", new_callable=AsyncMock, return_value=revision_material):
            revision_ingestion = self.client.post(
                f"/api/grantly/sources/{source_id}/ingestions",
                headers=self.headers,
                json={"url": "https://example.test/award-revised", "publication_date": "2026-11-25"},
            )
        revision = self.client.post(
            f"/api/grantly/sources/{source_id}/scholarships",
            headers=self.headers,
            json={
                "ingestion_id": revision_ingestion.json()["id"],
                "revises_scholarship_id": draft.json()["id"],
                "title": "Synthetic Award",
                "provider": "Synthetic Foundation",
                "academic_year": "2026-27",
                "deadline": "2027-06-30",
                "scheme_status": "open",
                "source_revision_date": "2026-11-25",
                "requirements": [{
                    "label": "Minimum CGPA 7.5 / 10",
                    "field": "gpa",
                    "operator": "greater_than_or_equal",
                    "expected_value": 7.5,
                    "expected_value_scale": "10",
                    "original_wording": "Minimum CGPA is 7.5 out of 10.",
                    "quotation": "Minimum CGPA is 7.5 out of 10.",
                }],
                "evidence": [
                    {"field_name": "title", "original_wording": "Synthetic Award", "quotation": "Synthetic Award", "normalized_value": "Synthetic Award"},
                    {"field_name": "provider", "original_wording": "Synthetic Foundation", "quotation": "Synthetic Foundation", "normalized_value": "Synthetic Foundation"},
                    {"field_name": "academicYear", "original_wording": "academic year 2026-27", "quotation": "academic year 2026-27", "normalized_value": "2026-27"},
                    {"field_name": "deadline", "original_wording": "Applications close on 2027-06-30.", "quotation": "Applications close on 2027-06-30.", "normalized_value": "2027-06-30"},
                    {"field_name": "schemeStatus", "original_wording": "Applications are open.", "quotation": "Applications are open.", "normalized_value": "open"},
                    {"field_name": "sourceRevisionDate", "original_wording": "Revised 2026-11-25.", "quotation": "Revised 2026-11-25.", "normalized_value": "2026-11-25"},
                    {"field_name": "requirement:0", "original_wording": "Minimum CGPA is 7.5 out of 10.", "quotation": "Minimum CGPA is 7.5 out of 10.", "normalized_value": 7.5},
                ],
            },
        )
        self.assertEqual(revision.status_code, 201, revision.text)
        revision_queue = self.client.get("/api/grantly/sources/review-queue").json()["scholarships"]
        revision_item = next(item for item in revision_queue if item["id"] == revision.json()["id"])
        for item in revision_item["evidence"]:
            self.client.patch(
                f"/api/grantly/sources/evidence/{item['id']}/review",
                headers=self.headers,
                json={"verification_status": "verified", "reason": "Confirmed against revised synthetic notice."},
            )
        republished = self.client.post(
            f"/api/grantly/sources/scholarships/{revision.json()['id']}/publish",
            headers=self.headers,
        )
        self.assertEqual(republished.status_code, 200, republished.text)
        old_revision = self.client.get(f"/api/grantly/scholarships/{draft.json()['id']}")
        self.assertEqual(old_revision.json()["reviewStatus"], "superseded")
        current_revision = self.client.get(f"/api/grantly/scholarships/{revision.json()['id']}")
        self.assertEqual(current_revision.json()["revisionHistory"][0]["id"], draft.json()["id"])

    def test_ordinary_student_cannot_register_or_review_sources(self):
        other = self.client.post(
            "/api/auth/register",
            headers=self.headers,
            json={"email": "ordinary-student@example.test", "password": "correct horse battery"},
        )
        self.assertEqual(other.status_code, 201)
        status = self.client.get("/api/grantly/sources/reviewer/status")
        self.assertEqual(status.json()["canReviewSources"], False)
        denied = self.client.post(
            "/api/grantly/sources",
            headers={"X-CSRF-Token": other.json()["csrf_token"]},
            json={
                "organization": "Synthetic Organization",
                "official_website": "https://other.example.test",
                "source_type": "other",
                "jurisdiction": "India",
            },
        )
        self.assertEqual(denied.status_code, 403)

    def test_expired_and_missing_deadlines_are_not_shown_as_open(self):
        source_id = str(uuid4())
        records = [
            ("Expired Synthetic Opportunity", (date.today() - timedelta(days=1)).isoformat()),
            ("Undated Synthetic Opportunity", None),
        ]
        with database.get_session_factory()() as db:
            db.add(ScholarshipSource(
                id=source_id,
                organization="Synthetic Test Source",
                official_website="https://synthetic.example.test",
                source_type="foundation",
                jurisdiction="India",
                supported_schemes=[],
                ingestion_method="manual_review_only",
                verification_status="verified",
                reliability_metadata={"status": "synthetic"},
                access_notes="Synthetic source fixture.",
            ))
            db.flush()
            for title, deadline in records:
                db.add(ScholarshipRecord(
                    id=str(uuid4()),
                    owner_user_id=None,
                    project_id=None,
                    title=title,
                    provider="Synthetic Test Source",
                    amount=None,
                    currency=None,
                    deadline=deadline,
                    study_level=None,
                    category="other",
                    description="Synthetic test record.",
                    source_url="https://synthetic.example.test/opportunity",
                    provenance="verified_import",
                    is_demo=False,
                    application_cycle=None,
                    academic_year=None,
                    scheme_status="open",
                    source_registry_id=source_id,
                    source_verification_status="verified",
                    review_status="published",
                ))
            db.commit()
        response = self.client.get("/api/grantly/recommendations")
        self.assertEqual(response.status_code, 200, response.text)
        recommendations = {
            item["scholarship"]["title"]: item for item in response.json()["recommendations"]
        }
        expired = recommendations["Expired Synthetic Opportunity"]
        self.assertTrue(expired["deadline"]["label"].startswith("Closed"))
        self.assertFalse(expired["assessment"]["canApply"])
        undated = recommendations["Undated Synthetic Opportunity"]
        self.assertEqual(undated["deadline"]["label"], "Date unavailable")
        self.assertIsNone(undated["fitScore"])
        self.assertEqual(undated["assessment"]["decisionStatus"], "insufficient_information")


if __name__ == "__main__":
    unittest.main()
