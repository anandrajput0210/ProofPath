from __future__ import annotations

import unittest
import os
from unittest.mock import patch

from app.analysis_engine import VerifiedClaim
from app.requirement_compiler import SourceContext, compile_verified_claims


class VerifiedRequirementCompilerTests(unittest.TestCase):
    source_id = "source-7"

    def source(self, text: str) -> SourceContext:
        return SourceContext(
            source_id=self.source_id,
            source_name="official-notice.pdf",
            source_url="https://example.org/notice",
            page_texts=[(2, text)],
        )

    def claim(self, quotation: str, **overrides) -> VerifiedClaim:
        fields = {
            "claim_id": "claim-7",
            "requirement_key": "eligibility",
            "requirement_name": "Eligibility criteria",
            "source_name": "official-notice.pdf",
            "subfield": "Annual family income",
            "claim_text": "The annual family income must be at most ₹5 lakh.",
            "page_number": 2,
            "quotation": quotation,
            "validation_status": "exact_match",
            "value_type": "money",
            "value": "5",
            "currency": "INR",
            "unit_or_period": "lakh per annum",
            "application_cycle": "2026-27",
            "applicant_category": None,
            "date_role": None,
            "source_id": self.source_id,
            "source_url": "https://example.org/notice",
        }
        fields.update(overrides)
        return VerifiedClaim(**fields)

    def compile(self, claim: VerifiedClaim, quotation: str | None = None, gemini_caller=None):
        source_text = quotation if quotation is not None else claim.quotation
        return compile_verified_claims([claim], [self.source(source_text)], gemini_caller=gemini_caller)

    def fallback_claim(self, quote: str) -> VerifiedClaim:
        return self.claim(
            quote,
            subfield="Income limits",
            claim_text=quote,
            value_type="text",
            value=None,
            currency=None,
            unit_or_period=None,
        )

    def test_exact_income_claim_compiles_with_traceable_source_and_inr_conversion(self):
        quote = "Applicants whose annual family income is at most ₹5 lakh may apply."
        result = self.compile(self.claim(quote))
        self.assertEqual(len(result.requirements), 1)
        requirement = result.requirements[0]
        self.assertEqual(requirement.field, "familyIncome")
        self.assertEqual(requirement.operator, "less_than_or_equal")
        self.assertEqual(requirement.expected_value, "500000")
        self.assertEqual(requirement.expected_currency, "INR")
        self.assertEqual(requirement.expected_period, "annual")
        self.assertEqual(requirement.source_id, self.source_id)
        self.assertEqual(requirement.source_url, "https://example.org/notice")
        self.assertEqual(requirement.page_number, 2)
        self.assertEqual(requirement.quotation, quote)
        self.assertEqual(requirement.validation_status, "exact_match")
        self.assertEqual(requirement.compiler_version, "3")
        self.assertEqual(result.unresolved_claims, [])

    def test_gemini_fallback_derives_numeric_value_from_source_snippets(self):
        quote = "Annual family income should not exceed ₹5 lakh per annum."
        claim = self.fallback_claim(quote)
        response = {
            "claim_id": claim.claim_id,
            "field": "familyIncome",
            "operator": "less_than_or_equal",
            "source_snippets": ["Annual family income should not exceed ₹5 lakh per annum."],
            "label": "Annual family income",
            "expected_value": 1,
        }
        result = self.compile(claim, gemini_caller=lambda _claim: response)

        self.assertEqual(len(result.requirements), 1)
        requirement = result.requirements[0]
        self.assertEqual(requirement.expected_value, "500000")
        self.assertEqual(requirement.parse_method, "gemini")
        self.assertTrue(requirement.needs_verification)
        self.assertEqual(requirement.normalization_details["parse_method"], "gemini")
        self.assertEqual(result.unresolved_claims, [])

    def test_gemini_fallback_rejects_hallucinated_source_snippets(self):
        quote = "Annual family income should not exceed ₹5 lakh per annum."
        claim = self.fallback_claim(quote)
        response = {
            "claim_id": claim.claim_id,
            "field": "familyIncome",
            "operator": "less_than_or_equal",
            "source_snippets": ["income must be below ₹1 crore"],
            "label": "Annual family income",
        }
        result = self.compile(claim, gemini_caller=lambda _claim: response)

        self.assertEqual(result.requirements, [])
        self.assertIn("not verbatim", result.unresolved_claims[0].reason)

    def test_gemini_fallback_is_skipped_when_no_api_key_is_configured(self):
        quote = "Annual family income should not exceed ₹5 lakh per annum."
        claim = self.fallback_claim(quote)
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}), patch(
            "app.requirement_compiler._call_gemini_requirement_fallback"
        ) as caller:
            result = self.compile(claim)

        caller.assert_not_called()
        self.assertEqual(result.requirements, [])
        self.assertEqual(len(result.unresolved_claims), 1)

    def test_gemini_fallback_recompile_keeps_the_same_fingerprint(self):
        quote = "Annual family income should not exceed ₹5 lakh per annum."
        claim = self.fallback_claim(quote)
        response = {
            "claim_id": claim.claim_id,
            "field": "familyIncome",
            "operator": "less_than_or_equal",
            "source_snippets": ["Annual family income should not exceed ₹5 lakh per annum."],
            "label": "Annual family income",
        }
        caller = lambda _claim: response

        first = self.compile(claim, gemini_caller=caller).requirements[0]
        retry = self.compile(claim, gemini_caller=caller).requirements[0]

        self.assertEqual(first.fingerprint, retry.fingerprint)

    def test_normalized_match_compiles_only_after_quote_revalidation(self):
        quote = "Annual family income at most ₹5 lakh."
        page = "Annual family income at most   ₹5 lakh."
        result = self.compile(self.claim(
            quote,
            claim_text="Annual income must be at most ₹5 lakh.",
            validation_status="normalized_match",
        ), page)
        self.assertEqual(result.requirements[0].validation_status, "normalized_match")

    def test_monthly_income_period_is_preserved_and_not_changed_to_annual(self):
        quote = "Monthly household income must not exceed ₹42,000 per month."
        claim = self.claim(
            quote,
            claim_text="Monthly household income must not exceed ₹42,000 per month.",
            value="42000",
            unit_or_period="monthly",
        )
        requirement = self.compile(claim).requirements[0]
        self.assertEqual(requirement.expected_value, "42000")
        self.assertEqual(requirement.expected_period, "monthly")

    def test_crore_conversion_is_normalized_to_inr(self):
        quote = "The annual family income must be below ₹1 crore."
        claim = self.claim(
            quote,
            claim_text=quote,
            value="1",
            unit_or_period="crore annual",
        )
        requirement = self.compile(claim).requirements[0]
        self.assertEqual(requirement.expected_value, "10000000")

    def test_money_scale_must_match_the_source_quote(self):
        quote = "Annual family income must be below ₹5 crore."
        claim = self.claim(
            quote,
            claim_text=quote,
            unit_or_period="lakh annual",
        )
        result = self.compile(claim)
        self.assertEqual(len(result.requirements), 1)
        requirement = result.requirements[0]
        self.assertEqual(requirement.expected_value, "50000000")
        self.assertEqual(requirement.expected_currency, "INR")
        self.assertTrue(requirement.needs_verification)
        self.assertIn("conflicts with the source-derived", requirement.normalization_details["verification_note"])

    def test_rupee_extraction_conflicting_with_lakh_source_is_reviewable(self):
        quote = "Annual family income must not exceed ₹5 lakh."
        claim = self.claim(
            quote,
            claim_text=quote,
            value="5",
            unit_or_period="rupees per annum",
        )
        result = self.compile(claim)

        self.assertEqual(len(result.requirements), 1)
        requirement = result.requirements[0]
        self.assertEqual(requirement.quotation, quote)
        self.assertEqual(requirement.expected_value, "500000")
        self.assertEqual(requirement.expected_currency, "INR")
        self.assertEqual(requirement.normalized_value, "500000")
        self.assertTrue(requirement.needs_verification)
        self.assertEqual(requirement.normalization_details["raw_value"], "5")
        self.assertEqual(requirement.normalization_details["extracted_unit"], "rupees per annum")
        self.assertIn("conflicts with the source-derived", requirement.normalization_details["verification_note"])
        self.assertEqual(result.unresolved_claims, [])

    def test_missing_period_or_currency_keeps_income_unresolved(self):
        quote = "Annual household income must be below 5 lakh."
        claim = self.claim(quote, unit_or_period="lakh")
        result = self.compile(claim)
        self.assertEqual(result.requirements, [])
        self.assertIn("currency", result.unresolved_claims[0].reason)

        with_currency = "Annual household income must be below ₹5 lakh."
        missing_currency = self.claim(with_currency, currency=None)
        self.assertEqual(self.compile(missing_currency).requirements, [])

        no_period_quote = "Household income must be below ₹5 lakh."
        no_period = self.claim(no_period_quote, unit_or_period="lakh")
        self.assertIn("period", self.compile(no_period).unresolved_claims[0].reason)

    def test_academic_threshold_requires_explicit_scale_and_operator(self):
        quote = "Applicants must have a minimum academic score of 7.5 out of 10."
        claim = self.claim(
            quote,
            subfield="Academic score",
            claim_text=quote,
            value_type="number",
            value="7.5",
            currency=None,
            unit_or_period=None,
        )
        requirement = self.compile(claim).requirements[0]
        self.assertEqual(requirement.field, "gpa")
        self.assertEqual(requirement.operator, "greater_than_or_equal")
        self.assertEqual(requirement.expected_value_scale, "10")

        no_scale = self.claim(
            "Applicants need a minimum academic score of 7.5.",
            subfield="Academic score",
            claim_text="Applicants need a minimum academic score of 7.5.",
            value_type="number",
            value="7.5",
            currency=None,
            unit_or_period=None,
        )
        self.assertEqual(self.compile(no_scale).requirements, [])

    def test_age_rule_requires_an_explicit_as_of_date(self):
        quote = "Applicants must be at least 18 years of age as on 2026-03-31."
        claim = self.claim(
            quote,
            subfield="Age limit",
            claim_text=quote,
            value_type="number",
            value="18",
            currency=None,
            unit_or_period=None,
        )
        requirement = self.compile(claim).requirements[0]
        self.assertEqual(requirement.field, "age")
        self.assertEqual(requirement.expected_as_of_date, "2026-03-31")

        no_date = claim.model_copy(update={"quotation": "Applicants must be at least 18 years of age."})
        self.assertEqual(self.compile(no_date).requirements, [])

    def test_category_is_normalized_only_when_the_category_is_in_the_quote(self):
        quote = "Applicants in the OBC category are eligible to apply."
        claim = self.claim(
            quote,
            subfield="Applicant category",
            claim_text=quote,
            value_type="text",
            value=None,
            currency=None,
            unit_or_period=None,
            applicant_category="Other Backward Classes",
        )
        requirement = self.compile(claim).requirements[0]
        self.assertEqual(requirement.field, "category")
        self.assertEqual(requirement.expected_value, "obc")

        missing_source_value = claim.model_copy(update={"quotation": "Applicants are eligible to apply."})
        self.assertEqual(self.compile(missing_source_value).requirements, [])

    def test_state_requirement_uses_only_a_recognized_explicit_state(self):
        quote = "Applicants residing in Karnataka or Kerala may apply."
        claim = self.claim(
            quote,
            subfield="Residency",
            claim_text=quote,
            value_type="text",
            value=None,
            currency=None,
            unit_or_period=None,
        )
        requirement = self.compile(claim).requirements[0]
        self.assertEqual(requirement.field, "state")
        self.assertEqual(requirement.operator, "one_of")
        self.assertEqual(requirement.expected_value, ["Karnataka", "Kerala"])

    def test_unrepresentable_state_negation_remains_unresolved_and_category_exclusion_is_negative(self):
        state_quote = "Applicants not residing in Karnataka may apply."
        state_claim = self.claim(
            state_quote,
            subfield="Residency",
            claim_text=state_quote,
            value_type="text",
            value=None,
            currency=None,
            unit_or_period=None,
        )
        state_result = self.compile(state_claim)
        self.assertEqual(state_result.requirements, [])
        self.assertIn("exclusionary", state_result.unresolved_claims[0].reason)

        category_quote = "Applicants in all categories except SC may apply."
        category_claim = self.claim(
            category_quote,
            subfield="Applicant category",
            claim_text=category_quote,
            value_type="text",
            value=None,
            currency=None,
            unit_or_period=None,
            applicant_category="SC",
        )
        category_result = self.compile(category_claim)
        self.assertEqual(category_result.requirements[0].operator, "not_equals")
        self.assertEqual(category_result.requirements[0].expected_value, "sc")

    def test_state_exclusion_save_for_does_not_emit_positive_inclusion(self):
        quote = "Open to students from all states save for Karnataka."
        claim = self.claim(
            quote,
            subfield="Residency",
            claim_text=quote,
            value_type="text",
            value=None,
            currency=None,
            unit_or_period=None,
        )
        requirement = self.compile(claim).requirements[0]
        self.assertEqual(requirement.operator, "not_equals")
        self.assertEqual(requirement.expected_value, "Karnataka")

    def test_conflicting_rupee_and_lakh_units_flags_needs_verification(self):
        quote = "Annual family income must not exceed Rs. 2,50,000 (25 lakh)."
        claim = self.claim(
            quote,
            claim_text=quote,
            value="250000",
            unit_or_period="rupees per annum",
        )
        result = self.compile(claim)
        self.assertEqual(len(result.requirements), 1)
        requirement = result.requirements[0]
        self.assertEqual(requirement.expected_currency, "INR")
        self.assertEqual(requirement.expected_value, "250000")
        self.assertTrue(requirement.needs_verification)
        self.assertIn("Conflicting INR amounts", requirement.normalization_details["verification_note"])

    def test_superseded_income_or_deadline_prefers_revised_claim(self):
        old_quote = "For 2024-25, annual family income must not exceed Rs. 2,00,000."
        revised_quote = "Revised for 2026-27, annual family income must not exceed Rs. 2,50,000."
        page_text = f"{old_quote} {revised_quote}"
        old_claim = self.claim(
            old_quote,
            claim_id="income-2024",
            claim_text=old_quote,
            value="200000",
            unit_or_period="rupees per annum",
            application_cycle="2024-25",
        )
        revised_claim = self.claim(
            revised_quote,
            claim_id="income-2026",
            claim_text=revised_quote,
            value="250000",
            unit_or_period="rupees per annum",
            application_cycle="2026-27",
        )
        result = compile_verified_claims(
            [old_claim, revised_claim],
            [self.source(page_text)],
        )
        active = [requirement for requirement in result.requirements if not requirement.is_disabled]
        superseded = [requirement for requirement in result.requirements if requirement.is_disabled]
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0].expected_value, "250000")
        self.assertEqual(active[0].application_cycle, "2026-27")
        self.assertFalse(active[0].needs_verification)
        self.assertEqual(len(superseded), 1)
        self.assertEqual(superseded[0].expected_value, "200000")

    def test_mandatory_document_claim_creates_structured_document_requirement(self):
        quote = "Applicants must submit an income certificate with the form."
        claim = self.claim(
            quote,
            requirement_key="required_documents",
            requirement_name="Required documents",
            subfield="Income certificate",
            claim_text=quote,
            value_type="text",
            value=None,
            currency=None,
            unit_or_period=None,
        )
        requirement = self.compile(claim).requirements[0]
        self.assertEqual(requirement.field, "__document__")
        self.assertEqual(requirement.operator, "exists")
        self.assertTrue(requirement.required_document_id.startswith("doc-"))

    def test_unverified_and_failed_claims_are_never_compiled(self):
        quote = "Annual family income must be at most ₹5 lakh."
        for status in ("unverified", "failed", "candidate"):
            result = self.compile(self.claim(quote, validation_status=status))
            self.assertEqual(result.requirements, [])
            self.assertIn("validation status", result.unresolved_claims[0].reason)

    def test_missing_source_ids_and_unknown_sources_are_rejected(self):
        quote = "Annual family income must be at most ₹5 lakh."
        raw = self.claim(quote).model_dump()
        raw.pop("source_id")
        missing = compile_verified_claims([raw], [self.source(quote)])
        self.assertIn("missing its source ID", missing.unresolved_claims[0].reason)

        unknown = self.compile(self.claim(quote, source_id="missing-source"))
        self.assertIn("no source", unknown.unresolved_claims[0].reason)

    def test_wrong_page_and_untraceable_quote_are_rejected(self):
        quote = "Annual family income must be at most ₹5 lakh."
        wrong_page = self.compile(self.claim(quote, page_number=3))
        self.assertIn("valid page reference", wrong_page.unresolved_claims[0].reason)
        wrong_quote = self.compile(self.claim(quote), "A different source passage.")
        self.assertIn("could not be revalidated", wrong_quote.unresolved_claims[0].reason)

    def test_deadline_claim_requires_a_valid_source_backed_closing_date(self):
        quote = "Applications close on 15 December 2026."
        claim = self.claim(
            quote,
            requirement_key="application_deadline",
            requirement_name="Application deadline and cycle",
            subfield="Closing date",
            claim_text=quote,
            value_type="date",
            value="2026-12-15",
            currency=None,
            unit_or_period=None,
            date_role="closing",
        )
        result = self.compile(claim)
        self.assertEqual(result.requirements, [])
        self.assertEqual(result.scholarship_facts[0].fact_type, "deadline")
        self.assertEqual(result.scholarship_facts[0].source_id, self.source_id)

        invalid = claim.model_copy(update={"value": "2026-02-30"})
        self.assertEqual(self.compile(invalid).scholarship_facts, [])
        opening = claim.model_copy(update={"date_role": "opening"})
        self.assertEqual(self.compile(opening).scholarship_facts, [])

    def test_opening_date_cannot_be_compiled_as_a_deadline(self):
        quote = "Applications open on 1 December 2026 and close on 15 December 2026."
        claim = self.claim(
            quote,
            requirement_key="application_deadline",
            requirement_name="Application deadline and cycle",
            subfield="Closing date",
            claim_text=quote,
            value_type="date",
            value="2026-12-01",
            currency=None,
            unit_or_period=None,
            date_role="closing",
        )
        result = self.compile(claim)
        self.assertEqual(result.scholarship_facts, [])
        self.assertIn("does not identify this date", result.unresolved_claims[0].reason)

    def test_award_amount_is_a_fact_not_an_eligibility_rule(self):
        quote = "The scholarship award is ₹5 lakh paid annually."
        claim = self.claim(
            quote,
            requirement_key="scholarship_amount",
            requirement_name="Scholarship amount",
            subfield="Award amount",
            claim_text=quote,
            value_type="money",
            value="5",
            currency="₹",
            unit_or_period="lakh annually",
        )
        result = self.compile(claim)
        self.assertEqual(result.requirements, [])
        self.assertEqual(result.scholarship_facts[0].value, "500000")
        self.assertEqual(result.scholarship_facts[0].currency, "INR")
        self.assertEqual(result.scholarship_facts[0].payment_period, "annual")

    def test_fingerprints_are_stable_and_change_with_evidence(self):
        quote = "Annual family income must be at most ₹5 lakh."
        claim = self.claim(quote)
        first = self.compile(claim).requirements[0]
        retry = self.compile(claim).requirements[0]
        self.assertEqual(first.fingerprint, retry.fingerprint)
        changed_quote = "Annual family income must be at most ₹6 lakh."
        changed = self.compile(claim.model_copy(update={
            "quotation": changed_quote,
            "claim_text": changed_quote,
            "value": "6",
        }), changed_quote).requirements[0]
        self.assertNotEqual(first.fingerprint, changed.fingerprint)

    def test_duplicate_claims_are_idempotent_with_source_id_in_every_record(self):
        quote = "Annual family income must be at most ₹5 lakh."
        claim = self.claim(quote)
        result = compile_verified_claims([claim, claim], [self.source(quote)])
        self.assertEqual(len(result.requirements), 1)
        self.assertEqual(result.requirements[0].source_id, self.source_id)


if __name__ == "__main__":
    unittest.main()
