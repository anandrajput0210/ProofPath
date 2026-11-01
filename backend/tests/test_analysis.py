import unittest

from app.main import extract_deadline_claim, validate_quote


class DeadlineExtractionTests(unittest.TestCase):
    def test_extracts_day_month_year_deadline(self):
        text = "Applications must be submitted by 15 December 2026. Please read the rules."
        claim = extract_deadline_claim([(2, text)], "notice.pdf")
        self.assertIsNotNone(claim)
        self.assertEqual(claim.normalized_value, "2026-12-15")
        self.assertEqual(claim.evidence.page_number, 2)
        self.assertEqual(claim.evidence.quotation, "Applications must be submitted by 15 December 2026.")

    def test_extracts_iso_deadline(self):
        claim = extract_deadline_claim([(1, "Application deadline: 2026-12-15.")], "notice.pdf")
        self.assertIsNotNone(claim)
        self.assertEqual(claim.normalized_value, "2026-12-15")

    def test_does_not_infer_deadline_from_unrelated_date(self):
        claim = extract_deadline_claim([(1, "The notice was published on 15 December 2026.")], "notice.pdf")
        self.assertIsNone(claim)

    def test_quote_validation_allows_whitespace_normalization_only(self):
        self.assertTrue(validate_quote("Applications must be submitted by 15 December 2026.", "Applications must be\nsubmitted by 15 December 2026."))
        self.assertFalse(validate_quote("Applications close on 15 December 2026.", "Applications must be submitted by 15 December 2026."))


if __name__ == "__main__":
    unittest.main()
