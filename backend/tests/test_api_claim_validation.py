import io
import os
import unittest
from unittest.mock import patch

import pymupdf as fitz
from fastapi.testclient import TestClient

from app.ai_extraction import ExtractedClaim, GeminiExtraction
from app.main import app


class MultiRequirementApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.original_key = os.environ.get("GEMINI_API_KEY")

    def tearDown(self):
        if self.original_key is None:
            os.environ.pop("GEMINI_API_KEY", None)
        else:
            os.environ["GEMINI_API_KEY"] = self.original_key

    @staticmethod
    def make_pdf() -> bytes:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Scholarship Notice")
        page.insert_text((72, 100), "Applications must be submitted by 15 December 2026.")
        page.insert_text((72, 128), "Eligible students must be enrolled in an accredited institution.")
        data = document.tobytes()
        document.close()
        return data

    def test_config_does_not_disclose_api_key(self):
        os.environ["GEMINI_API_KEY"] = "do-not-return-this-secret"
        response = self.client.get("/api/config")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["gemini_configured"])
        self.assertNotIn("do-not-return-this-secret", response.text)

    def test_analyze_endpoint_returns_only_page_validated_claims(self):
        os.environ["GEMINI_API_KEY"] = "test-key"
        model_result = GeminiExtraction(claims=[
            ExtractedClaim(
                requirement_key="application_deadline",
                claim_text="Applications close on 15 December 2026.",
                evidence_quote="Applications must be submitted by 15 December 2026.",
                page_number=1,
                value_type="date",
                value="2026-12-15",
                date_role="application_deadline",
            ),
            ExtractedClaim(
                requirement_key="eligibility",
                claim_text="Applicants must be enrolled in an accredited institution.",
                evidence_quote="Eligible students must be enrolled in an accredited institution.",
                page_number=1,
            ),
            ExtractedClaim(
                requirement_key="renewal_conditions",
                claim_text="Renewal is available.",
                evidence_quote="Renewal is available to all applicants.",
                page_number=1,
            ),
        ])
        with patch("app.main.extract_claims_with_gemini", return_value=model_result):
            response = self.client.post(
                "/api/audit/pdf/analyze",
                files={"file": ("notice.pdf", self.make_pdf(), "application/pdf")},
            )

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["analysis_status"], "completed")
        self.assertEqual(payload["claim_count"], 2)
        self.assertEqual(payload["rejected_claim_count"], 1)
        self.assertEqual(len(payload["requirements"]), 6)
        self.assertEqual(payload["requirements"][0]["coverage"], "evidence_found")
        self.assertEqual(payload["requirements"][-1]["coverage"], "unable_to_assess")
        self.assertEqual(payload["claims"][0]["page_number"], 1)
        self.assertEqual(payload["claims"][0]["validation_status"], "exact_match")


    def test_analyze_endpoint_classifies_gemini_invalid_argument(self):
        os.environ["GEMINI_API_KEY"] = "test-key"

        class ProviderError(Exception):
            code = 400
            message = "Request contains an invalid argument."

        with patch("app.main.extract_claims_with_gemini", side_effect=ProviderError()):
            response = self.client.post(
                "/api/audit/pdf/analyze",
                files={"file": ("notice.pdf", self.make_pdf(), "application/pdf")},
            )

        self.assertEqual(response.status_code, 502)
        self.assertIn("400 INVALID_ARGUMENT", response.json()["detail"])
        self.assertIn("response schema", response.json()["detail"])

    def test_analyze_endpoint_preserves_gemini_temporary_unavailability(self):
        os.environ["GEMINI_API_KEY"] = "test-key"

        class ProviderError(Exception):
            code = 503
            message = "Service unavailable"

        with patch("app.main.extract_claims_with_gemini", side_effect=ProviderError()):
            response = self.client.post(
                "/api/audit/pdf/analyze",
                files={"file": ("notice.pdf", self.make_pdf(), "application/pdf")},
            )

        self.assertEqual(response.status_code, 503)
        self.assertIn("temporarily unavailable", response.json()["detail"])

    def test_analyze_endpoint_explains_missing_api_key(self):
        os.environ.pop("GEMINI_API_KEY", None)
        response = self.client.post(
            "/api/audit/pdf/analyze",
            files={"file": ("notice.pdf", self.make_pdf(), "application/pdf")},
        )
        self.assertEqual(response.status_code, 503)
        self.assertIn("GEMINI_API_KEY", response.json()["detail"])


if __name__ == "__main__":
    unittest.main()
