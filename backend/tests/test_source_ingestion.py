import asyncio
import json
import os
import socket
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import pymupdf
from fastapi.testclient import TestClient

from app.ai_extraction import ExtractedClaim, GeminiExtraction, build_multi_source_extraction_prompt
from app.main import app
from app.source_ingestion import (
    _PinnedNetworkBackend,
    _PinnedHTTPTransport,
    SourceIngestionError,
    _ReadableHTMLParser,
    _ValidatedURL,
    _validate_public_http_url,
    extract_pdf_source,
    fetch_url_source,
)


class Phase3SourceIngestionTests(unittest.TestCase):
    def make_pdf(self, text: str) -> bytes:
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 80), text)
        content = document.tobytes()
        document.close()
        return content

    def test_extracts_pdf_with_source_provenance(self):
        source = extract_pdf_source(self.make_pdf("Applications close on 15 December 2026."), "notice.pdf", "source-7")
        self.assertEqual(source.source_id, "source-7")
        self.assertEqual(source.source_type, "pdf")
        self.assertEqual(source.page_texts[0][0], 1)
        self.assertIn("15 December 2026", source.page_texts[0][1])

    def test_localhost_is_rejected_before_network_access(self):
        with self.assertRaisesRegex(SourceIngestionError, "local-network"):
            _validate_public_http_url("http://localhost/admin")

    def test_loopback_ip_is_rejected(self):
        with self.assertRaisesRegex(SourceIngestionError, "non-public"):
            _validate_public_http_url("http://127.0.0.1:8000/api/health")

    def test_private_network_ip_is_rejected(self):
        with self.assertRaisesRegex(SourceIngestionError, "non-public"):
            _validate_public_http_url("http://192.168.1.10/notice")

    def test_embedded_credentials_are_rejected(self):
        with self.assertRaisesRegex(SourceIngestionError, "credentials"):
            _validate_public_http_url("https://user:pass@example.com/private")

    def test_hostname_resolving_to_private_ip_is_rejected(self):
        fake_info = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.8", 443))]
        with patch("app.source_ingestion.socket.getaddrinfo", return_value=fake_info):
            with self.assertRaisesRegex(SourceIngestionError, "non-public"):
                _validate_public_http_url("https://public-looking.example/notice")

    def test_validated_public_address_is_pinned_for_the_http_connection(self):
        fake_info = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))]
        with patch("app.source_ingestion.socket.getaddrinfo", return_value=fake_info):
            validated = _validate_public_http_url("https://public-looking.example/notice")

        class FakeBackend:
            destination = None

            async def connect_tcp(self, host, port, **kwargs):
                self.destination = (host, port)
                return "connected"

        backend = FakeBackend()
        pinned = _PinnedNetworkBackend(validated, backend)
        connected = asyncio.run(pinned.connect_tcp("public-looking.example", 443))

        self.assertEqual(validated.address, "93.184.216.34")
        self.assertEqual(backend.destination, ("93.184.216.34", 443))
        self.assertEqual(connected, "connected")

    def test_pinned_transport_rejects_unvalidated_host_or_port(self):
        pinned = _PinnedNetworkBackend(
            _ValidatedURL("https://example.org/", "example.org", 443, "93.184.216.34"),
        )
        with self.assertRaisesRegex(OSError, "unvalidated destination"):
            asyncio.run(pinned.connect_tcp("other.example", 443))
        with self.assertRaisesRegex(OSError, "unvalidated destination"):
            asyncio.run(pinned.connect_tcp("example.org", 8443))

    def test_html_extractor_ignores_script_and_style_content(self):
        parser = _ReadableHTMLParser()
        parser.feed("<html><head><title>Scholarship Notice</title><script>ignore me</script><style>.x{}</style></head><body><h1>Eligibility</h1><p>Students must be enrolled.</p></body></html>")
        self.assertEqual(parser.title, "Scholarship Notice")
        self.assertIn("Students must be enrolled", parser.text)
        self.assertNotIn("ignore me", parser.text)
        self.assertNotIn(".x", parser.text)


class Phase3PromptTests(unittest.TestCase):
    def test_prompt_carries_source_and_scholarship_context(self):
        prompt = build_multi_source_extraction_prompt(
            [
                {
                    "source_id": "source-2",
                    "source_name": "official-notice.pdf",
                    "source_url": None,
                    "page_texts": [(2, "Applications close on 15 December 2026.")],
                }
            ],
            "State Merit Scholarship",
            "2026-27",
            "Undergraduate",
            ["application_deadline"],
            {"application_deadline": ["Closing date", "Application cycle"]},
        )
        self.assertIn("Scholarship name: State Merit Scholarship", prompt)
        self.assertIn("Target application cycle: 2026-27", prompt)
        self.assertIn("Target applicant category: Undergraduate", prompt)
        self.assertIn("SOURCE ID: source-2", prompt)
        self.assertIn("PAGE 2 BEGIN", prompt)
        self.assertIn("Closing date, Application cycle", prompt)
        self.assertNotIn("- eligibility:", prompt)


class Phase3MultiSourceApiTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        os.environ["GEMINI_API_KEY"] = "test-key"
        os.environ["GEMINI_MODEL"] = "test-model"

    def tearDown(self):
        os.environ.pop("GEMINI_API_KEY", None)
        os.environ.pop("GEMINI_MODEL", None)

    def make_pdf(self, text: str) -> bytes:
        document = pymupdf.open()
        page = document.new_page()
        page.insert_text((72, 80), text)
        content = document.tobytes()
        document.close()
        return content

    def post_payload(self, files, **overrides):
        data = {
            "scholarship_name": "State Merit Scholarship",
            "target_application_cycle": "2026-27",
            "applicant_category": "Undergraduate",
            "enabled_requirement_keys_json": json.dumps(["eligibility", "application_deadline"]),
            "selected_subfields_json": json.dumps({
                "eligibility": ["Academic qualifications"],
                "application_deadline": ["Closing date", "Application cycle"],
            }),
            "urls_json": "[]",
        }
        data.update(overrides)
        return self.client.post("/api/audit/scholarship/analyze", data=data, files=files)

    def test_multiple_pdfs_keep_claims_attached_to_correct_sources(self):
        pdf_a = self.make_pdf("Applications must be submitted by 15 December 2026.")
        pdf_b = self.make_pdf("Eligible students must be enrolled full-time.")
        extraction = GeminiExtraction(claims=[
            ExtractedClaim(
                source_id="source-1",
                requirement_key="application_deadline",
                claim_text="The application deadline is 15 December 2026.",
                evidence_quote="Applications must be submitted by 15 December 2026.",
                page_number=1,
                value_type="date",
                value="2026-12-15",
                date_role="application_deadline",
            ),
            ExtractedClaim(
                source_id="source-2",
                requirement_key="eligibility",
                claim_text="Applicants must be enrolled full-time.",
                evidence_quote="Eligible students must be enrolled full-time.",
                page_number=1,
            ),
        ])
        with patch("app.main.extract_claims_for_sources_with_gemini", return_value=extraction) as mock_extract:
            response = self.post_payload([
                ("files", ("deadline.pdf", pdf_a, "application/pdf")),
                ("files", ("eligibility.pdf", pdf_b, "application/pdf")),
            ])

        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["scholarship_name"], "State Merit Scholarship")
        self.assertEqual(payload["target_application_cycle"], "2026-27")
        self.assertEqual(payload["applicant_category"], "Undergraduate")
        self.assertEqual(len(payload["sources"]), 2)
        self.assertEqual(len(payload["requirements"]), 2)
        self.assertEqual(payload["claim_count"], 2)
        self.assertEqual(payload["claims"][0]["source_id"], "source-1")
        self.assertEqual(payload["claims"][0]["source_name"], "deadline.pdf")
        self.assertEqual(payload["claims"][1]["source_id"], "source-2")
        self.assertEqual(payload["claims"][1]["source_name"], "eligibility.pdf")
        self.assertIn("findings", payload)
        self.assertIn("verification_tasks", payload)
        self.assertIsInstance(payload["findings"], list)
        self.assertIsInstance(payload["verification_tasks"], list)
        called_sources = mock_extract.call_args.args[0]
        self.assertEqual([item["source_id"] for item in called_sources], ["source-1", "source-2"])
        self.assertEqual(mock_extract.call_args.kwargs["scholarship_name"], "State Merit Scholarship")

    def test_editable_checklist_returns_only_enabled_requirements(self):
        pdf = self.make_pdf("Applications must be submitted by 15 December 2026.")
        extraction = GeminiExtraction(claims=[
            ExtractedClaim(
                source_id="source-1",
                requirement_key="application_deadline",
                claim_text="The deadline is 15 December 2026.",
                evidence_quote="Applications must be submitted by 15 December 2026.",
                page_number=1,
            )
        ])
        with patch("app.main.extract_claims_for_sources_with_gemini", return_value=extraction):
            response = self.post_payload(
                [("files", ("notice.pdf", pdf, "application/pdf"))],
                enabled_requirement_keys_json='["application_deadline"]',
                selected_subfields_json='{"application_deadline":["Closing date"]}',
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual([item["requirement_key"] for item in response.json()["requirements"]], ["application_deadline"])

    def test_failed_local_url_is_reported_and_does_not_erase_valid_pdf_evidence(self):
        pdf = self.make_pdf("Applications must be submitted by 15 December 2026.")
        extraction = GeminiExtraction(claims=[
            ExtractedClaim(
                source_id="source-1",
                requirement_key="application_deadline",
                claim_text="The deadline is 15 December 2026.",
                evidence_quote="Applications must be submitted by 15 December 2026.",
                page_number=1,
                subfield="Closing date",
            )
        ])
        with patch("app.main.extract_claims_for_sources_with_gemini", return_value=extraction):
            response = self.post_payload(
                [("files", ("notice.pdf", pdf, "application/pdf"))],
                urls_json='["http://127.0.0.1:8000/api/health"]',
            )
        self.assertEqual(response.status_code, 200, response.text)
        payload = response.json()
        self.assertEqual(payload["review_completeness"], "partial")
        self.assertEqual(payload["sources"][1]["processing_status"], "failed")
        deadline = next(item for item in payload["requirements"] if item["requirement_key"] == "application_deadline")
        self.assertEqual(deadline["coverage"], "partially_answered")
        self.assertEqual(len(deadline["claims"]), 1)
        subfield_statuses = {item["subfield"]: item["coverage"] for item in deadline["subfield_assessments"]}
        self.assertEqual(subfield_statuses["Closing date"], "evidence_found")
        self.assertEqual(subfield_statuses["Application cycle"], "not_identified_in_reviewed_material")

    def test_all_failed_sources_return_clear_422(self):
        response = self.post_payload([], urls_json='["http://127.0.0.1:8000/api/health"]')
        self.assertEqual(response.status_code, 422)
        self.assertIn("No selected source could be analyzed", response.json()["detail"])

    def test_rejects_more_than_three_sources(self):
        pdf = self.make_pdf("Example scholarship text.")
        response = self.post_payload(
            [
                ("files", ("one.pdf", pdf, "application/pdf")),
                ("files", ("two.pdf", pdf, "application/pdf")),
                ("files", ("three.pdf", pdf, "application/pdf")),
            ],
            urls_json='["https://example.org/scholarship"]',
        )
        self.assertEqual(response.status_code, 413)

    def test_rejects_unknown_requirement_key(self):
        pdf = self.make_pdf("Example scholarship text.")
        response = self.post_payload(
            [("files", ("notice.pdf", pdf, "application/pdf"))],
            enabled_requirement_keys_json='["invented_requirement"]',
        )
        self.assertEqual(response.status_code, 422)

    def test_config_exposes_editable_checklist_subfields_without_secrets(self):
        response = self.client.get("/api/config")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(len(payload["requirements"]), 6)
        eligibility = next(item for item in payload["requirements"] if item["key"] == "eligibility")
        self.assertIn("Academic qualifications", eligibility["subfields"])
        self.assertNotIn("GEMINI_API_KEY", response.text)


    def test_multi_source_report_rejects_quote_when_source_id_is_wrong(self):
        from app.analysis_engine import build_multi_source_report
        from app.source_ingestion import SourceMaterial

        source = SourceMaterial(
            source_id="source-1", source_name="notice.pdf", source_type="pdf", source_url=None,
            pages_reviewed=1, pages_with_text=1, pages_without_text=0,
            page_texts=[(1, "Applications close on 15 December 2026.")],
        )
        extraction = GeminiExtraction(claims=[
            ExtractedClaim(
                source_id="source-2", requirement_key="application_deadline",
                claim_text="The deadline is 15 December 2026.",
                evidence_quote="Applications close on 15 December 2026.", page_number=1,
            )
        ])
        report = build_multi_source_report(extraction, [source], ["application_deadline"], [source])
        self.assertEqual(report.claims, [])
        self.assertEqual(len(report.rejected_claims), 1)
        self.assertIn("source ID", report.rejected_claims[0].reason)

    def test_html_url_fetch_extracts_visible_text_and_title(self):
        clients = []

        class FakeStreamResponse:
            status_code = 200
            headers = {"content-type": "text/html; charset=utf-8", "content-length": "170"}
            url = "https://example.org/scholarship"

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def aiter_bytes(self):
                yield b"<html><head><title>Official Scholarship</title><script>ignore</script></head><body><p>Applications close on 15 December 2026.</p></body></html>"

        class FakeClient:
            def __init__(self, **kwargs):
                clients.append(self)
                self.kwargs = kwargs

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            def stream(self, method, url):
                self.method = method
                self.url_requested = url
                return FakeStreamResponse()

        validated = _ValidatedURL("https://example.org/scholarship", "example.org", 443, "93.184.216.34")
        with patch("app.source_ingestion._validate_public_http_url", return_value=validated), \
             patch("app.source_ingestion.httpx.AsyncClient", FakeClient):
            source = asyncio.run(fetch_url_source("https://example.org/scholarship", "source-9"))

        self.assertEqual(source.source_id, "source-9")
        self.assertEqual(source.source_name, "Official Scholarship")
        self.assertEqual(source.source_type, "url")
        self.assertIsInstance(clients[0].kwargs["transport"], _PinnedHTTPTransport)
        self.assertIn("Applications close on 15 December 2026", source.page_texts[0][1])
        self.assertNotIn("ignore", source.page_texts[0][1])

    def test_redirect_response_is_rejected(self):
        class FakeStreamResponse:
            status_code = 302
            headers = {"location": "http://127.0.0.1/admin"}
            url = "https://example.org/redirect"

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            async def aiter_bytes(self):
                if False:
                    yield b""

        class FakeClient:
            def __init__(self, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, exc_type, exc, tb):
                return False

            def stream(self, method, url):
                return FakeStreamResponse()

        validated = _ValidatedURL("https://example.org/redirect", "example.org", 443, "93.184.216.34")
        with patch("app.source_ingestion._validate_public_http_url", return_value=validated), \
             patch("app.source_ingestion.httpx.AsyncClient", FakeClient):
            with self.assertRaisesRegex(SourceIngestionError, "Redirects are disabled"):
                asyncio.run(fetch_url_source("https://example.org/redirect", "source-1"))


if __name__ == "__main__":
    unittest.main()
