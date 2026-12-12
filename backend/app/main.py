from __future__ import annotations

import json
import logging
import os
import re
from datetime import date
from pathlib import Path
from typing import Any

import pymupdf as fitz  # PyMuPDF
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from app.ai_extraction import extract_claims_for_sources_with_gemini, extract_claims_with_gemini
from app.analysis_engine import (
    REQUIREMENTS, IntelligenceFinding, RejectedClaim, RequirementAssessment,
    VerificationTask, VerifiedClaim, build_multi_source_report, build_report,
)
from app.source_ingestion import (
    MAX_SOURCE_BYTES, SourceIngestionError, SourceMaterial, extract_pdf_source, fetch_url_source,
)

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    # Environment variables supplied by the host remain supported without python-dotenv.
    pass

MAX_FILE_BYTES = 10 * 1024 * 1024
MAX_PDF_PAGES = 30
MAX_ANALYSIS_TEXT_CHARS = 100_000
logger = logging.getLogger("proofpath.analysis")

app = FastAPI(
    title="ProofPath API",
    description="Multi-source, evidence-backed scholarship information audit.",
    version="0.5.0",
)

# Local development defaults. Tighten this list to the deployed frontend origin.
_configured_cors_origins = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]
if "*" in _configured_cors_origins:
    raise RuntimeError("CORS_ORIGINS must list explicit origins when credentialed sessions are enabled.")
if not _configured_cors_origins:
    raise RuntimeError("CORS_ORIGINS must contain at least one explicit origin.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=_configured_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-Project-Token", "X-CSRF-Token"],
)


class Evidence(BaseModel):
    source_name: str
    page_number: int
    quotation: str
    validation_status: str


class DeadlineClaim(BaseModel):
    requirement: str = "application_deadline"
    claim_text: str
    normalized_value: str | None
    evidence: Evidence


class AuditResponse(BaseModel):
    source_name: str
    pages_reviewed: int
    pages_with_text: int
    pages_without_text: int
    review_completeness: str
    extraction_status: str
    claim: DeadlineClaim | None
    message: str


_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_DATE_PATTERNS = [
    # 15 December 2026 / 15 Dec 2026
    re.compile(
        r"\b(?P<day>\d{1,2})\s+(?P<month>January|February|March|April|May|June|July|August|September|Sept|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\.?\s*,?\s*(?P<year>20\d{2})\b",
        re.IGNORECASE,
    ),
    # December 15, 2026 / Dec 15 2026
    re.compile(
        r"\b(?P<month>January|February|March|April|May|June|July|August|September|Sept|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\.?\s+(?P<day>\d{1,2}),?\s+(?P<year>20\d{2})\b",
        re.IGNORECASE,
    ),
    # ISO date
    re.compile(r"\b(?P<year>20\d{2})-(?P<month>\d{2})-(?P<day>\d{2})\b"),
    # Unambiguous numeric form DD/MM/YYYY (not MM/DD/YYYY)
    re.compile(r"\b(?P<day>\d{1,2})/(?P<month>\d{1,2})/(?P<year>20\d{2})\b"),
]

_DEADLINE_TERMS = re.compile(
    r"\b(deadline|last date|closing date|application closes|applications close|submit(?:ted)?\s+by|apply\s+by|due date)\b",
    re.IGNORECASE,
)


def _normalize_date(match: re.Match[str]) -> str | None:
    try:
        day_raw = match.group("day")
        month_raw = match.group("month")
        year = int(match.group("year"))
        if month_raw.isdigit():
            month = int(month_raw)
        else:
            month = _MONTHS[month_raw.lower().rstrip(".")]
        return date(year, month, int(day_raw)).isoformat()
    except (ValueError, KeyError):
        return None


def _sentences_with_offsets(text: str):
    """Yield sentence-like spans, retaining exact offsets into extracted text."""
    for match in re.finditer(r"[^.!?\n]+(?:[.!?]+|$)", text):
        start, end = match.span()
        raw = text[start:end]
        left_trim = len(raw) - len(raw.lstrip())
        right_trimmed = raw.rstrip()
        if not right_trimmed.strip():
            continue
        yield start + left_trim, start + left_trim + len(right_trimmed.lstrip())


def extract_deadline_claim(page_texts: list[tuple[int, str]], source_name: str) -> DeadlineClaim | None:
    """Extract one conservative deadline claim from a sentence containing a date and cue."""
    for page_number, text in page_texts:
        for start, end in _sentences_with_offsets(text):
            sentence = text[start:end].strip()
            if not _DEADLINE_TERMS.search(sentence):
                continue
            for pattern in _DATE_PATTERNS:
                match = pattern.search(sentence)
                if not match:
                    continue
                normalized = _normalize_date(match)
                if normalized is None:
                    continue
                # Keep the complete sentence as the evidence quotation.
                quote = sentence
                if quote not in text:
                    continue
                return DeadlineClaim(
                    claim_text=sentence,
                    normalized_value=normalized,
                    evidence=Evidence(
                        source_name=source_name,
                        page_number=page_number,
                        quotation=quote,
                        validation_status="exact_match",
                    ),
                )
    return None


def validate_quote(quote: str, extracted_text: str) -> bool:
    """Validate literal presence after only whitespace/line-break normalization."""
    def normalize(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip()

    return bool(quote.strip()) and normalize(quote) in normalize(extracted_text)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "proofpath-api"}


@app.post("/api/audit/pdf", response_model=AuditResponse)
async def audit_pdf(file: UploadFile = File(...)) -> AuditResponse:
    filename = Path(file.filename or "uploaded.pdf").name
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Upload a PDF file.")

    content = await file.read(MAX_FILE_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="PDF exceeds the 10 MB MVP limit.")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="The file does not have a valid PDF signature.")

    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise HTTPException(status_code=400, detail="The PDF could not be opened. It may be damaged or encrypted.") from exc

    try:
        if document.needs_pass:
            raise HTTPException(status_code=415, detail="Encrypted PDFs are not supported in this MVP.")
        if document.page_count == 0:
            raise HTTPException(status_code=422, detail="The PDF contains no pages.")
        if document.page_count > MAX_PDF_PAGES:
            raise HTTPException(status_code=413, detail="PDF exceeds the 30-page MVP limit.")

        page_texts: list[tuple[int, str]] = []
        for index, page in enumerate(document):
            try:
                text = page.get_text("text") or ""
            except Exception:
                text = ""
            if text.strip():
                page_texts.append((index + 1, text))

        if not page_texts:
            raise HTTPException(
                status_code=422,
                detail="No selectable text was found. Scanned/image-only PDFs are not supported in this MVP.",
            )

        all_text = "\n".join(text for _, text in page_texts)
        claim = extract_deadline_claim(page_texts, filename)
        if claim is not None:
            if not validate_quote(claim.evidence.quotation, all_text):
                claim.evidence.validation_status = "rejected"
                claim = None
            else:
                claim.evidence.validation_status = "exact_match"

        pages_without_text = document.page_count - len(page_texts)
        completeness = "complete" if pages_without_text == 0 else "partial"
        if claim:
            message = "A deadline-like claim was found and its quotation was matched to the extracted PDF text. This verifies text presence, not the claim's correctness or current applicability."
        else:
            message = "The PDF text was extracted, but no supported deadline claim with a recognizable date was identified. This is not proof that the PDF contains no deadline information."
        if pages_without_text:
            message += f" Selectable text was unavailable on {pages_without_text} of {document.page_count} pages; those pages were not analyzed, so this is a partial document review."

        return AuditResponse(
            source_name=filename,
            pages_reviewed=document.page_count,
            pages_with_text=len(page_texts),
            pages_without_text=pages_without_text,
            review_completeness=completeness,
            extraction_status="ready",
            claim=claim,
            message=message,
        )
    finally:
        document.close()

# --- Structured multi-requirement analysis (Phase 2) -------------------------

class MultiRequirementAuditResponse(BaseModel):
    source_name: str
    pages_reviewed: int
    pages_with_text: int
    pages_without_text: int
    review_completeness: str
    analysis_status: str
    model_name: str
    claim_count: int
    rejected_claim_count: int
    claims: list[VerifiedClaim]
    requirements: list[RequirementAssessment]
    rejected_claims: list[RejectedClaim]
    findings: list[IntelligenceFinding] = Field(default_factory=list)
    verification_tasks: list[VerificationTask] = Field(default_factory=list)
    message: str


class SourceReview(BaseModel):
    source_id: str
    source_name: str
    source_type: str
    source_url: str | None
    pages_reviewed: int
    pages_with_text: int
    pages_without_text: int
    review_completeness: str
    processing_status: str
    error_message: str | None = None


class MultiSourceAuditResponse(BaseModel):
    scholarship_name: str
    target_application_cycle: str | None
    applicant_category: str | None
    enabled_requirement_keys: list[str]
    sources: list[SourceReview]
    review_completeness: str
    analysis_status: str
    model_name: str
    claim_count: int
    rejected_claim_count: int
    claims: list[VerifiedClaim]
    requirements: list[RequirementAssessment]
    rejected_claims: list[RejectedClaim]
    findings: list[IntelligenceFinding] = Field(default_factory=list)
    verification_tasks: list[VerificationTask] = Field(default_factory=list)
    message: str


@app.get("/api/config")
def public_config() -> dict[str, Any]:
    """Expose feature availability only; never return secrets or key fragments."""
    key_is_configured = bool(os.getenv("GEMINI_API_KEY", "").strip())
    return {
        "gemini_configured": key_is_configured,
        "model_name": os.getenv("GEMINI_MODEL", "gemini-flash-latest") if key_is_configured else None,
        "requirements": REQUIREMENTS,
    }


@app.post("/api/audit/pdf/analyze", response_model=MultiRequirementAuditResponse)
async def analyze_pdf_all_requirements(file: UploadFile = File(...)) -> MultiRequirementAuditResponse:
    """Extract claims for the six scholarship requirements and validate every quote."""
    if not os.getenv("GEMINI_API_KEY", "").strip():
        raise HTTPException(
            status_code=503,
            detail="AI analysis is not configured. Add GEMINI_API_KEY to the backend environment and restart the API.",
        )

    filename = Path(file.filename or "uploaded.pdf").name
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Upload a PDF file.")

    content = await file.read(MAX_FILE_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="PDF exceeds the 10 MB MVP limit.")
    if not content.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="The file does not have a valid PDF signature.")

    try:
        document = fitz.open(stream=content, filetype="pdf")
    except Exception as exc:
        raise HTTPException(status_code=400, detail="The PDF could not be opened. It may be damaged or encrypted.") from exc

    try:
        if document.needs_pass:
            raise HTTPException(status_code=415, detail="Encrypted PDFs are not supported in this MVP.")
        if document.page_count == 0:
            raise HTTPException(status_code=422, detail="The PDF contains no pages.")
        if document.page_count > MAX_PDF_PAGES:
            raise HTTPException(status_code=413, detail="PDF exceeds the 30-page MVP limit.")

        page_texts: list[tuple[int, str]] = []
        for index, page in enumerate(document):
            try:
                page_text = page.get_text("text") or ""
            except Exception:
                page_text = ""
            if page_text.strip():
                page_texts.append((index + 1, page_text))

        if not page_texts:
            raise HTTPException(
                status_code=422,
                detail="No selectable text was found. Scanned/image-only PDFs are not supported in this MVP.",
            )

        total_chars = sum(len(text) for _, text in page_texts)
        if total_chars > MAX_ANALYSIS_TEXT_CHARS:
            raise HTTPException(
                status_code=413,
                detail=(
                    "The extracted PDF text exceeds the 100,000-character analysis limit. "
                    "The document was not silently truncated; upload a shorter or more focused PDF."
                ),
            )

        total_pages = document.page_count
        pages_without_text = total_pages - len(page_texts)
        completeness = "complete" if pages_without_text == 0 else "partial"
        selected_model = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
    finally:
        document.close()

    try:
        extraction = await run_in_threadpool(extract_claims_with_gemini, page_texts, selected_model)
        report = build_report(extraction, page_texts, filename, completeness)
    except RuntimeError as exc:
        # Configuration/import failures are safe to communicate; provider internals are not exposed.
        detail = str(exc)
        status_code = 503 if "not configured" in detail or "not installed" in detail else 502
        raise HTTPException(status_code=status_code, detail=detail) from exc
    except Exception as exc:
        logger.exception("Gemini scholarship claim extraction failed")
        provider_code = getattr(exc, "code", None)
        provider_message = getattr(exc, "message", None)

        # Keep upstream failures distinguishable. In particular, 400 is not a
        # quota or key problem: it usually means the request/schema is invalid.
        if provider_code == 400:
            raise HTTPException(
                status_code=502,
                detail=(
                    "Gemini rejected the generation request (400 INVALID_ARGUMENT). "
                    "Check the response schema and generation parameters. "
                    f"Provider message: {provider_message or 'No additional details returned.'}"
                ),
            ) from exc
        if provider_code == 401:
            raise HTTPException(
                status_code=502,
                detail="Gemini rejected authentication (401). Check the backend API key and its project access.",
            ) from exc
        if provider_code == 403:
            raise HTTPException(
                status_code=502,
                detail="Gemini denied this request (403). Check API access, project restrictions and model permissions.",
            ) from exc
        if provider_code == 429:
            raise HTTPException(
                status_code=429,
                detail="Gemini rate limit or quota was reached (429). Check quota and retry after the limit resets.",
            ) from exc
        if provider_code in (500, 502, 503, 504):
            raise HTTPException(
                status_code=503,
                detail=f"Gemini is temporarily unavailable ({provider_code}). Retry later.",
            ) from exc

        raise HTTPException(
            status_code=502,
            detail="AI claim extraction failed. Check the model request and backend logs for details.",
        ) from exc

    warnings: list[str] = []
    if pages_without_text:
        warnings.append(
            f"{pages_without_text} page(s) had no selectable text and were not analyzed; the review is partial."
        )
    if report.rejected_claims:
        warnings.append(
            f"{len(report.rejected_claims)} candidate claim(s) were excluded because their evidence could not be validated on the cited page."
        )
    warnings.append(
        "A matched quotation verifies text presence on the cited page; it does not prove the claim is correct, current, or applicable to a particular applicant."
    )

    return MultiRequirementAuditResponse(
        source_name=filename,
        pages_reviewed=total_pages,
        pages_with_text=len(page_texts),
        pages_without_text=pages_without_text,
        review_completeness=completeness,
        analysis_status="completed",
        model_name=selected_model,
        claim_count=len(report.claims),
        rejected_claim_count=len(report.rejected_claims),
        claims=report.claims,
        requirements=report.requirements,
        rejected_claims=report.rejected_claims,
        findings=report.findings,
        verification_tasks=report.verification_tasks,
        message=" ".join(warnings),
    )


# --- Phase 3: multi-source scholarship audit ---------------------------------

MAX_SOURCES_PER_AUDIT = 3
MAX_COMBINED_TEXT_CHARS = 100_000


def _parse_string_list(raw: str, field_name: str) -> list[str]:
    try:
        value = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail=f"{field_name} must be valid JSON.") from exc
    if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
        raise HTTPException(status_code=422, detail=f"{field_name} must be a JSON array of strings.")
    return list(dict.fromkeys(item.strip() for item in value if item.strip()))


def _parse_subfields(raw: str, enabled_keys: list[str]) -> dict[str, list[str]]:
    try:
        payload = json.loads(raw or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=422, detail="selected_subfields_json must be valid JSON.") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="selected_subfields_json must be a JSON object.")
    templates = {item["key"]: set(item.get("subfields", [])) for item in REQUIREMENTS}
    cleaned: dict[str, list[str]] = {}
    for key in enabled_keys:
        if key not in payload:
            # Backward-compatible API callers that omit subfields get the full template.
            cleaned[key] = [item["subfields"] for item in REQUIREMENTS if item["key"] == key][0]
            continue
        values = payload[key]
        if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
            raise HTTPException(status_code=422, detail=f"Subfields for {key} must be an array of strings.")
        unknown = set(values) - templates.get(key, set())
        if unknown:
            raise HTTPException(status_code=422, detail=f"Unsupported subfields for {key}: {', '.join(sorted(unknown))}.")
        cleaned[key] = list(dict.fromkeys(values))
    return cleaned


def _failed_source(source_id: str, source_name: str, source_type: str, source_url: str | None, message: str) -> SourceMaterial:
    return SourceMaterial(
        source_id=source_id,
        source_name=source_name[:180],
        source_type=source_type,
        source_url=source_url,
        pages_reviewed=0,
        pages_with_text=0,
        pages_without_text=0,
        page_texts=[],
        processing_status="failed",
        error_message=message,
    )


@app.post("/api/audit/scholarship/analyze", response_model=MultiSourceAuditResponse)
async def analyze_scholarship_sources(
    scholarship_name: str = Form(...),
    target_application_cycle: str = Form(default=""),
    applicant_category: str = Form(default=""),
    enabled_requirement_keys_json: str = Form(default='["eligibility","application_deadline","required_documents","scholarship_amount","application_process","renewal_conditions"]'),
    selected_subfields_json: str = Form(default="{}"),
    urls_json: str = Form(default="[]"),
    files: list[UploadFile] | None = File(default=None),
) -> MultiSourceAuditResponse:
    """Analyze up to three user-selected PDF or public webpage sources for a scholarship."""
    if not os.getenv("GEMINI_API_KEY", "").strip():
        raise HTTPException(status_code=503, detail="AI analysis is not configured. Add GEMINI_API_KEY to the backend environment and restart the API.")

    scholarship_name = scholarship_name.strip()
    if not scholarship_name or len(scholarship_name) > 200:
        raise HTTPException(status_code=422, detail="Scholarship name is required and must be 200 characters or fewer.")
    target_cycle = target_application_cycle.strip()[:80] or None
    category = applicant_category.strip()[:120] or None

    enabled_keys = _parse_string_list(enabled_requirement_keys_json, "enabled_requirement_keys_json")
    allowed_keys = {item["key"] for item in REQUIREMENTS}
    if not enabled_keys:
        raise HTTPException(status_code=422, detail="Enable at least one checklist requirement.")
    unknown_keys = set(enabled_keys) - allowed_keys
    if unknown_keys:
        raise HTTPException(status_code=422, detail=f"Unsupported requirement keys: {', '.join(sorted(unknown_keys))}.")
    selected_subfields = _parse_subfields(selected_subfields_json, enabled_keys)

    urls = _parse_string_list(urls_json, "urls_json")
    if len(urls) + len(files or []) == 0:
        raise HTTPException(status_code=422, detail="Add at least one PDF file or public webpage URL.")
    if len(urls) + len(files or []) > MAX_SOURCES_PER_AUDIT:
        raise HTTPException(status_code=413, detail=f"The MVP supports at most {MAX_SOURCES_PER_AUDIT} sources per audit.")

    source_materials: list[SourceMaterial] = []
    for index, upload in enumerate(files or [], start=1):
        filename = Path(upload.filename or f"uploaded-{index}.pdf").name
        source_id = f"source-{len(source_materials) + 1}"
        try:
            content = await upload.read(MAX_SOURCE_BYTES + 1)
            source = await run_in_threadpool(extract_pdf_source, content, filename, source_id)
            source_materials.append(source)
        except SourceIngestionError as exc:
            source_materials.append(_failed_source(source_id, filename, "pdf", None, str(exc)))
        except Exception:
            logger.exception("Unexpected PDF source ingestion failure")
            source_materials.append(_failed_source(source_id, filename, "pdf", None, "The PDF could not be processed."))
        finally:
            await upload.close()

    for url in urls:
        source_id = f"source-{len(source_materials) + 1}"
        display_name = url[:180]
        try:
            source = await fetch_url_source(url, source_id)
            source_materials.append(source)
        except SourceIngestionError as exc:
            source_materials.append(_failed_source(source_id, display_name, "url", url[:2048], str(exc)))
        except Exception:
            logger.exception("Unexpected webpage source ingestion failure")
            source_materials.append(_failed_source(source_id, display_name, "url", url[:2048], "The webpage could not be processed."))

    ready_sources = [item for item in source_materials if item.processing_status == "ready" and item.page_texts]
    if not ready_sources:
        reasons = [item.error_message for item in source_materials if item.error_message]
        raise HTTPException(
            status_code=422,
            detail="No selected source could be analyzed. " + " | ".join(reasons[:3]),
        )

    combined_chars = sum(len(text) for source in ready_sources for _, text in source.page_texts)
    if combined_chars > MAX_COMBINED_TEXT_CHARS:
        raise HTTPException(status_code=413, detail="Combined source text exceeds the 100,000-character audit limit. No text was silently truncated.")

    selected_model = os.getenv("GEMINI_MODEL", "gemini-flash-latest")
    gemini_sources = [
        {
            "source_id": source.source_id,
            "source_name": source.source_name,
            "source_url": source.source_url,
            "page_texts": source.page_texts,
        }
        for source in ready_sources
    ]

    try:
        extraction = await run_in_threadpool(
            extract_claims_for_sources_with_gemini,
            gemini_sources,
            selected_model,
            scholarship_name=scholarship_name,
            target_application_cycle=target_cycle,
            applicant_category=category,
            enabled_requirement_keys=enabled_keys,
            selected_subfields=selected_subfields,
        )
        report = build_multi_source_report(
            extraction, ready_sources, enabled_keys, source_materials,
            selected_subfields=selected_subfields,
            target_application_cycle=target_cycle,
            applicant_category=category,
        )
    except RuntimeError as exc:
        detail = str(exc)
        status_code = 503 if "not configured" in detail or "not installed" in detail else 502
        raise HTTPException(status_code=status_code, detail=detail) from exc
    except Exception as exc:
        logger.exception("Gemini multi-source scholarship analysis failed")
        provider_code = getattr(exc, "code", None)
        provider_message = getattr(exc, "message", None)
        if provider_code == 400:
            raise HTTPException(status_code=502, detail=f"Gemini rejected the analysis request (400 INVALID_ARGUMENT): {provider_message or 'Invalid request.'}") from exc
        if provider_code == 401:
            raise HTTPException(status_code=502, detail="Gemini authentication failed (401). Check the backend API key.") from exc
        if provider_code == 403:
            raise HTTPException(status_code=502, detail="Gemini denied the request (403). Check project and model permissions.") from exc
        if provider_code == 429:
            raise HTTPException(status_code=429, detail="Gemini quota or rate limit reached (429). Retry after the limit resets.") from exc
        if provider_code in (500, 502, 503, 504):
            raise HTTPException(status_code=503, detail=f"Gemini is temporarily unavailable ({provider_code}). Retry later.") from exc
        raise HTTPException(status_code=502, detail="AI claim extraction failed. Check the backend logs for details.") from exc

    source_reviews = [
        SourceReview(
            source_id=source.source_id,
            source_name=source.source_name,
            source_type=source.source_type,
            source_url=source.source_url,
            pages_reviewed=source.pages_reviewed,
            pages_with_text=source.pages_with_text,
            pages_without_text=source.pages_without_text,
            review_completeness=source.review_completeness,
            processing_status=source.processing_status,
            error_message=source.error_message,
        )
        for source in source_materials
    ]
    overall_complete = all(item.processing_status == "ready" and item.pages_without_text == 0 for item in source_materials)
    warnings: list[str] = []
    if not overall_complete:
        warnings.append("One or more selected sources could not be fully reviewed. Findings are limited to successfully analyzed material.")
    if report.rejected_claims:
        warnings.append(f"{len(report.rejected_claims)} candidate claim(s) were excluded because their source reference or quotation failed validation.")
    warnings.append("Evidence quotation matching verifies text presence on the cited page; it does not certify the claim's correctness, current applicability, or applicant eligibility.")

    return MultiSourceAuditResponse(
        scholarship_name=scholarship_name,
        target_application_cycle=target_cycle,
        applicant_category=category,
        enabled_requirement_keys=enabled_keys,
        sources=source_reviews,
        review_completeness="complete" if overall_complete else "partial",
        analysis_status="completed",
        model_name=selected_model,
        claim_count=len(report.claims),
        rejected_claim_count=len(report.rejected_claims),
        claims=report.claims,
        requirements=report.requirements,
        rejected_claims=report.rejected_claims,
        findings=report.findings,
        verification_tasks=report.verification_tasks,
        message=" ".join(warnings),
    )


# --- Phase 5: persistence and repeatable project lifecycle --------------------
from app.database import init_db as _init_persistence_db
from app.auth_api import router as _auth_router
from app.grantly_api import profile_router as _profile_router
from app.grantly_api import router as _grantly_router
from app.project_api import recover_interrupted_runs as _recover_interrupted_runs
from app.project_api import router as _project_router
from app.source_registry_api import router as _source_registry_router


@app.on_event("startup")
def _initialize_phase5_persistence() -> None:
    _init_persistence_db()
    _recover_interrupted_runs()


app.include_router(_project_router)
app.include_router(_auth_router)
app.include_router(_grantly_router)
app.include_router(_profile_router)
app.include_router(_source_registry_router)
