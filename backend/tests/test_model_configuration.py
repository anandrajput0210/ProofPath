import json
import os
import sys
import types as pytypes
import unittest
from unittest.mock import patch

from app.ai_extraction import GEMINI_RESPONSE_SCHEMA, ExtractedClaim, GeminiExtraction, extract_claims_with_gemini


class GeminiSchemaConfigurationTests(unittest.TestCase):
    def test_uses_raw_json_schema_path_and_keeps_local_pydantic_validation(self):
        captured = {}

        class FakeModels:
            def generate_content(self, **kwargs):
                captured.update(kwargs)
                return pytypes.SimpleNamespace(text='{"claims": []}', parsed=None)

        class FakeClient:
            def __init__(self, api_key):
                self.api_key = api_key
                self.models = FakeModels()

        google_module = pytypes.ModuleType("google")
        google_module.__path__ = []
        genai_module = pytypes.ModuleType("google.genai")
        types_module = pytypes.ModuleType("google.genai.types")
        genai_module.Client = FakeClient
        types_module.GenerateContentConfig = lambda **kwargs: kwargs
        genai_module.types = types_module
        google_module.genai = genai_module

        fake_modules = {
            "google": google_module,
            "google.genai": genai_module,
            "google.genai.types": types_module,
        }
        old_key = os.environ.get("GEMINI_API_KEY")
        os.environ["GEMINI_API_KEY"] = "test-key"
        try:
            with patch.dict(sys.modules, fake_modules):
                result = extract_claims_with_gemini([(1, "Applications close on 15 December 2026.")])
        finally:
            if old_key is None:
                os.environ.pop("GEMINI_API_KEY", None)
            else:
                os.environ["GEMINI_API_KEY"] = old_key

        config = captured["config"]
        self.assertIn("response_json_schema", config)
        self.assertNotIn("response_schema", config)
        self.assertEqual(config["response_json_schema"], GEMINI_RESPONSE_SCHEMA)
        self.assertEqual(result, GeminiExtraction(claims=[]))

    def test_provider_schema_is_flat_and_avoids_complex_pydantic_constructs(self):
        schema = GEMINI_RESPONSE_SCHEMA
        self.assertEqual(schema["type"], "object")
        self.assertIn("claims", schema["properties"])
        serialized = json.dumps(schema)
        for unsupported_or_unneeded in ("$defs", "$ref", "anyOf", "maxItems", "minimum", "additionalProperties"):
            self.assertNotIn(unsupported_or_unneeded, serialized)
        claim_schema = schema["properties"]["claims"]["items"]
        self.assertEqual(set(claim_schema["required"]), set(claim_schema["properties"]))


    def test_model_validates_json_with_blank_optional_fields(self):
        payload = {
            "claims": [{
                "requirement_key": "application_deadline",
                "subfield": "",
                "claim_text": "Applications close on 15 December 2026.",
                "evidence_quote": "Applications close on 15 December 2026.",
                "page_number": 1,
                "value_type": "date",
                "value": "2026-12-15",
                "currency": "",
                "unit_or_period": "",
                "application_cycle": "",
                "applicant_category": "",
                "date_role": "application_deadline",
            }]
        }
        parsed = GeminiExtraction.model_validate_json(json.dumps(payload))
        self.assertEqual(len(parsed.claims), 1)
        self.assertIsNone(parsed.claims[0].subfield)
        self.assertIsNone(parsed.claims[0].currency)

    def test_empty_optional_values_are_normalized_by_pydantic(self):
        claim = ExtractedClaim(
            requirement_key="application_deadline",
            subfield="",
            claim_text="Applications close on 15 December 2026.",
            evidence_quote="Applications close on 15 December 2026.",
            page_number=1,
            value_type="date",
            value="2026-12-15",
            currency="",
            unit_or_period="",
            application_cycle="",
            applicant_category="",
            date_role="application_deadline",
        )
        self.assertIsNone(claim.subfield)
        self.assertIsNone(claim.currency)
        self.assertIsNone(claim.application_cycle)


if __name__ == "__main__":
    unittest.main()
