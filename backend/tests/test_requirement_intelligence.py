import unittest
from types import SimpleNamespace

from app.ai_extraction import ExtractedClaim, GeminiExtraction
from app.analysis_engine import build_multi_source_report


class Phase4IntelligenceTests(unittest.TestCase):
    def make_source(self, source_id: str, text: str, *, status: str = "ready", pages_without_text: int = 0):
        return SimpleNamespace(
            source_id=source_id,
            source_name=f"{source_id}.pdf",
            source_url=None,
            page_texts=[(1, text)] if status == "ready" else [],
            processing_status=status,
            pages_without_text=pages_without_text,
            pages_reviewed=1,
            error_message="Source unavailable" if status != "ready" else None,
        )

    def make_claim(self, requirement: str, source_id: str, quote: str, *, subfield: str = "Closing date",
                   value_type: str = "date", value: str = "2026-12-15", currency=None,
                   period=None, cycle="2026-27", category="Undergraduate", date_role="closing"):
        return ExtractedClaim(
            requirement_key=requirement,
            source_id=source_id,
            subfield=subfield,
            claim_text=quote,
            evidence_quote=quote,
            page_number=1,
            value_type=value_type,
            value=value,
            currency=currency,
            unit_or_period=period,
            application_cycle=cycle,
            applicant_category=category,
            date_role=date_role,
        )

    def build(self, claims, sources, key="application_deadline", subfields=None, cycle="2026-27", category="Undergraduate"):
        extraction = GeminiExtraction(claims=claims)
        selected = {key: (subfields if subfields is not None else ["Closing date", "Opening date"])}
        return build_multi_source_report(
            extraction, sources, [key], sources, selected_subfields=selected,
            target_application_cycle=cycle, applicant_category=category,
        )

    def test_partial_subfield_coverage_is_not_reported_as_complete(self):
        quote = "Applications close on 15 December 2026."
        source = self.make_source("source-1", quote)
        report = self.build(
            [self.make_claim("application_deadline", "source-1", quote)], [source],
            subfields=["Closing date", "Opening date"],
        )
        assessment = report.requirements[0]
        self.assertEqual(assessment.coverage, "partially_answered")
        statuses = {item.subfield: item.coverage for item in assessment.subfield_assessments}
        self.assertEqual(statuses["Closing date"], "evidence_found")
        self.assertEqual(statuses["Opening date"], "not_identified_in_reviewed_material")
        self.assertTrue(any(task.task_id == "partial-application_deadline" for task in report.verification_tasks))

    def test_all_selected_subfields_have_evidence(self):
        q1 = "Applications open on 1 November 2026."
        q2 = "Applications close on 15 December 2026."
        s1, s2 = self.make_source("source-1", q1), self.make_source("source-2", q2)
        report = self.build([
            self.make_claim("application_deadline", "source-1", q1, subfield="Opening date", value="2026-11-01", date_role="opening"),
            self.make_claim("application_deadline", "source-2", q2, subfield="Closing date", value="2026-12-15", date_role="closing"),
        ], [s1, s2])
        self.assertEqual(report.requirements[0].coverage, "evidence_found")
        self.assertEqual(len(report.requirements[0].subfield_assessments), 2)

    def test_comparable_deadline_values_create_potential_conflict(self):
        q1, q2 = "Applications close on 15 December 2026.", "Applications close on 20 December 2026."
        sources = [self.make_source("source-1", q1), self.make_source("source-2", q2)]
        report = self.build([
            self.make_claim("application_deadline", "source-1", q1, value="2026-12-15"),
            self.make_claim("application_deadline", "source-2", q2, value="2026-12-20"),
        ], sources, subfields=["Closing date"])
        self.assertIn("potential_conflict", [item.finding_type for item in report.findings])
        self.assertEqual(report.requirements[0].conflict_status, "potential_conflict")
        self.assertTrue(any(task.priority == "high" for task in report.verification_tasks))

    def test_different_cycles_are_not_called_a_conflict(self):
        q1, q2 = "Applications close on 15 December 2025.", "Applications close on 20 December 2026."
        sources = [self.make_source("source-1", q1), self.make_source("source-2", q2)]
        report = self.build([
            self.make_claim("application_deadline", "source-1", q1, value="2025-12-15", cycle="2025-26"),
            self.make_claim("application_deadline", "source-2", q2, value="2026-12-20", cycle="2026-27"),
        ], sources, subfields=["Closing date"])
        self.assertNotIn("potential_conflict", [item.finding_type for item in report.findings])
        self.assertIn("comparison_context_mismatch", [item.finding_type for item in report.findings])
        self.assertIn("earlier_cycle", [item.finding_type for item in report.findings])


    def test_different_applicant_categories_are_not_compared_as_same_scope(self):
        q1, q2 = "Applications close on 15 December 2026.", "Applications close on 20 December 2026."
        sources = [self.make_source("source-1", q1), self.make_source("source-2", q2)]
        claims = [
            self.make_claim("application_deadline", "source-1", q1, value="2026-12-15", category="Undergraduate"),
            self.make_claim("application_deadline", "source-2", q2, value="2026-12-20", category="Postgraduate"),
        ]
        report = self.build(claims, sources, subfields=["Closing date"])
        self.assertNotIn("potential_conflict", [item.finding_type for item in report.findings])
        self.assertIn("comparison_context_mismatch", [item.finding_type for item in report.findings])

    def test_unknown_cycle_produces_context_unclear_not_conflict(self):
        q1, q2 = "Applications close on 15 December 2026.", "Applications close on 20 December 2026."
        sources = [self.make_source("source-1", q1), self.make_source("source-2", q2)]
        report = self.build([
            self.make_claim("application_deadline", "source-1", q1, value="2026-12-15", cycle=""),
            self.make_claim("application_deadline", "source-2", q2, value="2026-12-20", cycle=""),
        ], sources, subfields=["Closing date"])
        self.assertIn("comparison_context_unclear", [item.finding_type for item in report.findings])
        self.assertNotIn("potential_conflict", [item.finding_type for item in report.findings])

    def test_opening_and_closing_dates_are_not_compared_as_conflicting(self):
        q1, q2 = "Applications open on 1 November 2026.", "Applications close on 15 December 2026."
        sources = [self.make_source("source-1", q1), self.make_source("source-2", q2)]
        report = self.build([
            self.make_claim("application_deadline", "source-1", q1, subfield="Opening date", value="2026-11-01", date_role="opening"),
            self.make_claim("application_deadline", "source-2", q2, subfield="Closing date", value="2026-12-15", date_role="closing"),
        ], sources, subfields=["Opening date", "Closing date"])
        self.assertNotIn("potential_conflict", [item.finding_type for item in report.findings])

    def test_earlier_cycle_is_flagged_against_target(self):
        quote = "Applications close on 15 December 2025."
        source = self.make_source("source-1", quote)
        report = self.build([
            self.make_claim("application_deadline", "source-1", quote, value="2025-12-15", cycle="2025-26")
        ], [source], subfields=["Closing date"])
        assessment = report.requirements[0]
        self.assertEqual(assessment.freshness_status, "earlier_cycle")
        self.assertIn("Earlier-cycle information", assessment.signals)

    def test_monetary_conflict_requires_matching_currency_period_and_context(self):
        q1, q2 = "Award amount is INR 20,000 per year.", "Award amount is INR 25,000 per year."
        sources = [self.make_source("source-1", q1), self.make_source("source-2", q2)]
        claims = [
            self.make_claim("scholarship_amount", "source-1", q1, subfield="Award amount", value_type="money", value="20000", currency="INR", period="per year"),
            self.make_claim("scholarship_amount", "source-2", q2, subfield="Award amount", value_type="money", value="25000", currency="INR", period="per year"),
        ]
        report = self.build(claims, sources, key="scholarship_amount", subfields=["Award amount"], cycle="2026-27")
        self.assertIn("potential_conflict", [item.finding_type for item in report.findings])

    def test_different_currencies_are_not_directly_compared(self):
        q1, q2 = "Award amount is INR 20,000 per year.", "Award amount is USD 250 per year."
        sources = [self.make_source("source-1", q1), self.make_source("source-2", q2)]
        claims = [
            self.make_claim("scholarship_amount", "source-1", q1, subfield="Award amount", value_type="money", value="20000", currency="INR", period="per year"),
            self.make_claim("scholarship_amount", "source-2", q2, subfield="Award amount", value_type="money", value="250", currency="USD", period="per year"),
        ]
        report = self.build(claims, sources, key="scholarship_amount", subfields=["Award amount"], cycle="2026-27")
        self.assertNotIn("potential_conflict", [item.finding_type for item in report.findings])
        self.assertIn("comparison_context_mismatch", [item.finding_type for item in report.findings])


    def test_next_academic_cycle_for_renewal_is_not_marked_stale(self):
        quote = "Renewal applications for the 2027-28 academic year require an updated mark sheet."
        source = self.make_source("source-1", quote)
        claim = self.make_claim(
            "renewal_conditions", "source-1", quote, subfield="Continuation conditions",
            value_type="text", value="updated mark sheet", cycle="2027-28", date_role="renewal",
        )
        report = self.build(
            [claim], [source], key="renewal_conditions",
            subfields=["Continuation conditions"], cycle="2026-27",
        )
        assessment = report.requirements[0]
        self.assertEqual(assessment.freshness_status, "following_renewal_cycle")
        self.assertIn("Subsequent renewal cycle", assessment.signals)
        self.assertNotIn("cycle_mismatch", [item.finding_type for item in report.findings])

    def test_unknown_cycle_without_a_target_does_not_create_cycle_task(self):
        quote = "The scholarship award is INR 20,000."
        source = self.make_source("source-1", quote)
        claim = self.make_claim(
            "scholarship_amount", "source-1", quote, subfield="Award amount",
            value_type="money", value="20000", currency="INR", period="single payment", cycle="",
        )
        report = self.build(
            [claim], [source], key="scholarship_amount", subfields=["Award amount"], cycle=None,
        )
        self.assertFalse(any(task.task_id.startswith("cycle-unknown-") for task in report.verification_tasks))

    def test_different_money_payment_periods_are_not_direct_conflicts(self):
        q1, q2 = "Award amount is INR 20,000 per year.", "Award amount is INR 20,000 per semester."
        sources = [self.make_source("source-1", q1), self.make_source("source-2", q2)]
        claims = [
            self.make_claim("scholarship_amount", "source-1", q1, subfield="Award amount", value_type="money", value="20000", currency="INR", period="per year"),
            self.make_claim("scholarship_amount", "source-2", q2, subfield="Award amount", value_type="money", value="20000", currency="INR", period="per semester"),
        ]
        report = self.build(claims, sources, key="scholarship_amount", subfields=["Award amount"], cycle="2026-27")
        self.assertNotIn("potential_conflict", [item.finding_type for item in report.findings])
        self.assertIn("comparison_context_mismatch", [item.finding_type for item in report.findings])

    def test_rejected_candidate_marks_only_its_subfield_unable_to_assess(self):
        valid_quote = "Applications close on 15 December 2026."
        invalid_quote = "Applications open on 1 November 2026."
        source = self.make_source("source-1", valid_quote)
        report = self.build([
            self.make_claim(
                "application_deadline", "source-1", valid_quote,
                subfield="Closing date", value="2026-12-15", date_role="closing",
            ),
            self.make_claim(
                "application_deadline", "source-1", invalid_quote,
                subfield="Opening date", value="2026-11-01", date_role="opening",
            ),
        ], [source], subfields=["Closing date", "Opening date"])

        assessment = report.requirements[0]
        statuses = {item.subfield: item.coverage for item in assessment.subfield_assessments}
        self.assertEqual(statuses["Closing date"], "evidence_found")
        self.assertEqual(statuses["Opening date"], "unable_to_assess")
        self.assertEqual(assessment.coverage, "partially_answered")
        rejected = report.rejected_claims[0]
        self.assertEqual(rejected.subfield, "Opening date")
        self.assertEqual(rejected.source_id, "source-1")

    def test_failed_source_makes_uncovered_subfield_unable_to_assess(self):
        q1 = "Applications close on 15 December 2026."
        ready = self.make_source("source-1", q1)
        failed = self.make_source("source-2", "", status="failed")
        report = self.build([
            self.make_claim("application_deadline", "source-1", q1, value="2026-12-15")
        ], [ready, failed], subfields=["Closing date", "Opening date"])
        assessment = report.requirements[0]
        statuses = {item.subfield: item.coverage for item in assessment.subfield_assessments}
        self.assertEqual(statuses["Opening date"], "not_identified_in_reviewed_material")
        self.assertIn("limited to the successfully analyzed material", next(item for item in assessment.subfield_assessments if item.subfield == "Opening date").explanation)


if __name__ == "__main__":
    unittest.main()
