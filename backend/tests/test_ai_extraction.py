import unittest

from app.ai_extraction import ExtractedClaim, GeminiExtraction
from app.analysis_engine import build_report, validate_quote_on_page


class EvidenceValidationTests(unittest.TestCase):
    def test_exact_quote_match(self):
        self.assertEqual(
            validate_quote_on_page("Applications close on 15 December 2026.", "Applications close on 15 December 2026."),
            "exact_match",
        )

    def test_whitespace_normalized_quote_match(self):
        self.assertEqual(
            validate_quote_on_page("Applications must be submitted by 15 December 2026.", "Applications must be\nsubmitted by 15 December 2026."),
            "normalized_match",
        )

    def test_quote_must_exist_on_cited_page(self):
        self.assertIsNone(
            validate_quote_on_page("Applications close on 15 December 2026.", "Applications close on 20 December 2026.")
        )

    def test_empty_quote_is_rejected(self):
        self.assertIsNone(validate_quote_on_page("  ", "Any source text"))


class ReportBuilderTests(unittest.TestCase):
    def setUp(self):
        self.page_text = """DEMO SCHOLARSHIP NOTICE
Applications must be submitted by 15 December 2026.
Eligible students must be enrolled in an accredited institution.
The award provides INR 20,000 per academic year.
"""

    def test_builds_multiple_verified_claims(self):
        extraction = GeminiExtraction(claims=[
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
                claim_text="Applicants must be enrolled at an accredited institution.",
                evidence_quote="Eligible students must be enrolled in an accredited institution.",
                page_number=1,
            ),
            ExtractedClaim(
                requirement_key="scholarship_amount",
                claim_text="The award is INR 20,000 per academic year.",
                evidence_quote="The award provides INR 20,000 per academic year.",
                page_number=1,
                value_type="money",
                value="20000",
                currency="INR",
                unit_or_period="per academic year",
            ),
        ])
        report = build_report(extraction, [(1, self.page_text)], "notice.pdf", "complete")
        self.assertEqual(len(report.claims), 3)
        self.assertEqual(report.claims[0].validation_status, "exact_match")
        self.assertEqual(report.claims[0].source_name, "notice.pdf")
        coverage = {item.requirement_key: item.coverage for item in report.requirements}
        self.assertEqual(coverage["application_deadline"], "evidence_found")
        self.assertEqual(coverage["eligibility"], "evidence_found")
        self.assertEqual(coverage["scholarship_amount"], "evidence_found")
        self.assertEqual(coverage["renewal_conditions"], "not_identified_in_reviewed_material")
        self.assertEqual(len(report.requirements), 6)

    def test_supports_all_six_standard_requirements(self):
        text = "\n".join([
            "Applicants must be enrolled full-time at an accredited institution.",
            "Applications must be submitted by 15 December 2026.",
            "Applicants must upload an identity proof and income certificate.",
            "The award amount is INR 20,000 per academic year.",
            "Submit the application through https://example.org/apply.",
            "Renewal requires a minimum 75 percent score in the current academic year.",
        ])
        keys_and_quotes = [
            ("eligibility", "Applicants must be enrolled full-time at an accredited institution."),
            ("application_deadline", "Applications must be submitted by 15 December 2026."),
            ("required_documents", "Applicants must upload an identity proof and income certificate."),
            ("scholarship_amount", "The award amount is INR 20,000 per academic year."),
            ("application_process", "Submit the application through https://example.org/apply."),
            ("renewal_conditions", "Renewal requires a minimum 75 percent score in the current academic year."),
        ]
        extraction = GeminiExtraction(claims=[
            ExtractedClaim(
                requirement_key=key,
                claim_text=quote,
                evidence_quote=quote,
                page_number=1,
            )
            for key, quote in keys_and_quotes
        ])
        report = build_report(extraction, [(1, text)], "full-demo.pdf", "complete")
        self.assertEqual(len(report.claims), 6)
        self.assertTrue(all(item.coverage == "evidence_found" for item in report.requirements))

    def test_rejects_quote_not_found_on_cited_page(self):
        extraction = GeminiExtraction(claims=[
            ExtractedClaim(
                requirement_key="application_deadline",
                claim_text="The deadline is 20 December 2026.",
                evidence_quote="Applications close on 20 December 2026.",
                page_number=1,
            )
        ])
        report = build_report(extraction, [(1, self.page_text)], "notice.pdf", "complete")
        self.assertEqual(report.claims, [])
        self.assertEqual(len(report.rejected_claims), 1)
        self.assertEqual(
            report.requirements[1].coverage,
            "unable_to_assess",
        )

    def test_rejects_invalid_page_reference(self):
        extraction = GeminiExtraction(claims=[
            ExtractedClaim(
                requirement_key="eligibility",
                claim_text="An eligibility claim.",
                evidence_quote="Eligible students must be enrolled in an accredited institution.",
                page_number=2,
            )
        ])
        report = build_report(extraction, [(1, self.page_text)], "notice.pdf", "complete")
        self.assertEqual(len(report.claims), 0)
        self.assertIn("cited page", report.rejected_claims[0].reason)

    def test_partial_document_does_not_mark_unseen_requirements_missing(self):
        report = build_report(GeminiExtraction(claims=[]), [(1, self.page_text)], "notice.pdf", "partial")
        self.assertTrue(all(item.coverage == "unable_to_assess" for item in report.requirements))

    def test_custom_requirement_is_not_accepted_by_ai_schema(self):
        with self.assertRaises(ValueError):
            ExtractedClaim(
                requirement_key="general_advice",
                claim_text="Some advice.",
                evidence_quote="Some advice.",
                page_number=1,
            )


if __name__ == "__main__":
    unittest.main()
