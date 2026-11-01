from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.ai_extraction import ExtractedClaim, GeminiExtraction
from app.analysis_engine import build_multi_source_report
from app.main import app
from app.source_ingestion import extract_pdf_source

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = PROJECT_ROOT / "sample-data"


def load_source(filename: str, source_id: str):
    path = SAMPLE_DIR / filename
    return extract_pdf_source(path.read_bytes(), filename, source_id)


def claim(
    *,
    requirement_key: str,
    source_id: str,
    subfield: str,
    quote: str,
    claim_text: str,
    value_type: str,
    value: str,
    cycle: str,
    category: str = "Undergraduate",
    currency: str | None = None,
    period: str | None = None,
    date_role: str | None = None,
    page_number: int = 1,
) -> ExtractedClaim:
    return ExtractedClaim(
        requirement_key=requirement_key,
        source_id=source_id,
        subfield=subfield,
        claim_text=claim_text,
        evidence_quote=quote,
        page_number=page_number,
        value_type=value_type,
        value=value,
        currency=currency,
        unit_or_period=period,
        application_cycle=cycle,
        applicant_category=category,
        date_role=date_role,
    )


class Phase4ValidationFixtureTests(unittest.TestCase):
    """Deterministic rule tests using the actual synthetic PDFs shipped with the app.

    These tests bypass Gemini intentionally: they validate PDF quote provenance and
    Phase 4 comparison rules. They do not test model extraction quality or live API
    availability.
    """

    def test_same_cycle_deadline_and_award_conflicts_are_detected_from_fixture_pdfs(self):
        baseline = load_source("sample-scholarship-notice.pdf", "source-1")
        alternate = load_source("sample-scholarship-conflict-notice.pdf", "source-2")

        baseline_deadline = (
            "For undergraduate applicants in the 2026-27 cycle, applications open on "
            "1 November 2026 and must be submitted by 15 December 2026."
        )
        alternate_deadline = (
            "For undergraduate applicants in the 2026-27 cycle, applications open on "
            "1 November 2026 and must be submitted by 20 December 2026."
        )
        baseline_amount = (
            "For undergraduate applicants in the 2026-27 cycle, selected recipients will "
            "receive INR 20,000 as a single payment for the academic year."
        )
        alternate_amount = (
            "For undergraduate applicants in the 2026-27 cycle, selected recipients will "
            "receive INR 25,000 as a single payment for the academic year."
        )

        extraction = GeminiExtraction(claims=[
            claim(
                requirement_key="application_deadline", source_id="source-1", subfield="Closing date",
                quote=baseline_deadline, claim_text="The closing date is 15 December 2026.",
                value_type="date", value="2026-12-15", cycle="2026-27", date_role="closing",
            ),
            claim(
                requirement_key="application_deadline", source_id="source-2", subfield="Closing date",
                quote=alternate_deadline, claim_text="The closing date is 20 December 2026.",
                value_type="date", value="2026-12-20", cycle="2026-27", date_role="closing",
            ),
            claim(
                requirement_key="scholarship_amount", source_id="source-1", subfield="Award amount",
                quote=baseline_amount, claim_text="The award is INR 20,000 as a single payment.",
                value_type="money", value="20000", cycle="2026-27", currency="INR",
                period="single payment", page_number=2,
            ),
            claim(
                requirement_key="scholarship_amount", source_id="source-2", subfield="Award amount",
                quote=alternate_amount, claim_text="The award is INR 25,000 as a single payment.",
                value_type="money", value="25000", cycle="2026-27", currency="INR",
                period="single payment",
            ),
        ])

        report = build_multi_source_report(
            extraction,
            [baseline, alternate],
            ["application_deadline", "scholarship_amount"],
            [baseline, alternate],
            selected_subfields={
                "application_deadline": ["Closing date"],
                "scholarship_amount": ["Award amount"],
            },
            target_application_cycle="2026-27",
            applicant_category="Undergraduate",
        )

        self.assertEqual(len(report.claims), 4)
        self.assertEqual(len(report.rejected_claims), 0)
        conflicts = [finding for finding in report.findings if finding.finding_type == "potential_conflict"]
        self.assertEqual({finding.requirement_key for finding in conflicts}, {"application_deadline", "scholarship_amount"})
        self.assertTrue(all(len(finding.claim_ids) == 2 for finding in conflicts))
        self.assertTrue(any(task.priority == "high" for task in report.verification_tasks))
        self.assertTrue(all(claim.source_id in {"source-1", "source-2"} for claim in report.claims))

    def test_earlier_cycle_fixture_is_flagged_without_false_same_cycle_conflict(self):
        baseline = load_source("sample-scholarship-notice.pdf", "source-1")
        earlier = load_source("sample-scholarship-earlier-cycle.pdf", "source-2")
        current_quote = (
            "For undergraduate applicants in the 2026-27 cycle, applications open on "
            "1 November 2026 and must be submitted by 15 December 2026."
        )
        older_quote = (
            "For undergraduate applicants in the 2025-26 cycle, applications open on "
            "1 November 2025 and must be submitted by 15 December 2025."
        )
        report = build_multi_source_report(
            GeminiExtraction(claims=[
                claim(
                    requirement_key="application_deadline", source_id="source-1", subfield="Closing date",
                    quote=current_quote, claim_text="The current-cycle closing date is 15 December 2026.",
                    value_type="date", value="2026-12-15", cycle="2026-27", date_role="closing",
                ),
                claim(
                    requirement_key="application_deadline", source_id="source-2", subfield="Closing date",
                    quote=older_quote, claim_text="The earlier-cycle closing date is 15 December 2025.",
                    value_type="date", value="2025-12-15", cycle="2025-26", date_role="closing",
                ),
            ]),
            [baseline, earlier],
            ["application_deadline"],
            [baseline, earlier],
            selected_subfields={"application_deadline": ["Closing date"]},
            target_application_cycle="2026-27",
            applicant_category="Undergraduate",
        )

        finding_types = [finding.finding_type for finding in report.findings]
        self.assertIn("earlier_cycle", finding_types)
        self.assertIn("comparison_context_mismatch", finding_types)
        self.assertNotIn("potential_conflict", finding_types)
        self.assertTrue(any(task.task_id.startswith("verify-earlier_cycle-") for task in report.verification_tasks))

    def test_missing_age_and_income_subfields_produce_partial_coverage_and_actions(self):
        baseline = load_source("sample-scholarship-notice.pdf", "source-1")
        academic_quote = "Applicants must have achieved at least 70 percent in the previous academic year."
        report = build_multi_source_report(
            GeminiExtraction(claims=[
                claim(
                    requirement_key="eligibility", source_id="source-1", subfield="Academic qualifications",
                    quote=academic_quote, claim_text="Applicants need at least 70 percent in the previous academic year.",
                    value_type="number", value="70", cycle="2026-27",
                )
            ]),
            [baseline],
            ["eligibility"],
            [baseline],
            selected_subfields={"eligibility": ["Academic qualifications", "Age limits", "Income limits"]},
            target_application_cycle="2026-27",
            applicant_category="Undergraduate",
        )

        assessment = report.requirements[0]
        self.assertEqual(assessment.coverage, "partially_answered")
        status_by_field = {item.subfield: item.coverage for item in assessment.subfield_assessments}
        self.assertEqual(status_by_field["Academic qualifications"], "evidence_found")
        self.assertEqual(status_by_field["Age limits"], "not_identified_in_reviewed_material")
        self.assertEqual(status_by_field["Income limits"], "not_identified_in_reviewed_material")
        task = next(task for task in report.verification_tasks if task.task_id == "partial-eligibility")
        self.assertIn("Age limits", task.reason)
        self.assertIn("Income limits", task.reason)

    def test_conflict_fixture_flows_through_multi_source_api_contract(self):
        baseline_path = SAMPLE_DIR / "sample-scholarship-notice.pdf"
        conflict_path = SAMPLE_DIR / "sample-scholarship-conflict-notice.pdf"
        baseline_deadline = (
            "For undergraduate applicants in the 2026-27 cycle, applications open on "
            "1 November 2026 and must be submitted by 15 December 2026."
        )
        alternate_deadline = (
            "For undergraduate applicants in the 2026-27 cycle, applications open on "
            "1 November 2026 and must be submitted by 20 December 2026."
        )
        baseline_amount = (
            "For undergraduate applicants in the 2026-27 cycle, selected recipients will "
            "receive INR 20,000 as a single payment for the academic year."
        )
        alternate_amount = (
            "For undergraduate applicants in the 2026-27 cycle, selected recipients will "
            "receive INR 25,000 as a single payment for the academic year."
        )
        extraction = GeminiExtraction(claims=[
            claim(requirement_key="application_deadline", source_id="source-1", subfield="Closing date",
                  quote=baseline_deadline, claim_text="The closing date is 15 December 2026.",
                  value_type="date", value="2026-12-15", cycle="2026-27", date_role="closing"),
            claim(requirement_key="application_deadline", source_id="source-2", subfield="Closing date",
                  quote=alternate_deadline, claim_text="The closing date is 20 December 2026.",
                  value_type="date", value="2026-12-20", cycle="2026-27", date_role="closing"),
            claim(requirement_key="scholarship_amount", source_id="source-1", subfield="Award amount",
                  quote=baseline_amount, claim_text="The award is INR 20,000 as a single payment.",
                  value_type="money", value="20000", cycle="2026-27", currency="INR",
                  period="single payment", page_number=2),
            claim(requirement_key="scholarship_amount", source_id="source-2", subfield="Award amount",
                  quote=alternate_amount, claim_text="The award is INR 25,000 as a single payment.",
                  value_type="money", value="25000", cycle="2026-27", currency="INR",
                  period="single payment"),
        ])
        data = {
            "scholarship_name": "Demo Scholarship",
            "target_application_cycle": "2026-27",
            "applicant_category": "Undergraduate",
            "enabled_requirement_keys_json": '["application_deadline", "scholarship_amount"]',
            "selected_subfields_json": '{"application_deadline": ["Closing date"], "scholarship_amount": ["Award amount"]}',
            "urls_json": "[]",
        }
        old_key = os.environ.get("GEMINI_API_KEY")
        old_model = os.environ.get("GEMINI_MODEL")
        os.environ["GEMINI_API_KEY"] = "synthetic-test-key"
        os.environ["GEMINI_MODEL"] = "mocked-test-model"
        try:
            with patch("app.main.extract_claims_for_sources_with_gemini", return_value=extraction):
                response = TestClient(app).post(
                    "/api/audit/scholarship/analyze",
                    data=data,
                    files=[
                        ("files", (baseline_path.name, baseline_path.read_bytes(), "application/pdf")),
                        ("files", (conflict_path.name, conflict_path.read_bytes(), "application/pdf")),
                    ],
                )
        finally:
            if old_key is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = old_key
            if old_model is None:
                os.environ.pop("GEMINI_MODEL", None)
            else:
                os.environ["GEMINI_MODEL"] = old_model

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["review_completeness"], "complete")
        self.assertEqual(payload["claim_count"], 4)
        self.assertEqual(payload["rejected_claim_count"], 0)
        conflict_requirements = {
            item["requirement_key"]
            for item in payload["findings"]
            if item["finding_type"] == "potential_conflict"
        }
        self.assertEqual(conflict_requirements, {"application_deadline", "scholarship_amount"})
        self.assertTrue(any(task["priority"] == "high" for task in payload["verification_tasks"]))


if __name__ == "__main__":
    unittest.main()
