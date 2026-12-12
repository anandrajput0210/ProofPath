from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from datetime import date
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import NAMESPACE_URL, uuid5

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth_api import get_current_user
from app.database import (
    ScholarshipRecord,
    ScholarshipRegistryEvidence,
    ScholarshipRequirementRecord,
    ScholarshipSource,
    SourceIngestionRecord,
    UserAccount,
    get_db,
    utc_now,
)
from app.source_ingestion import SourceIngestionError, fetch_url_source

router = APIRouter(prefix="/api/grantly/sources", tags=["Scholarship source registry"])
_INGESTION_METHODS = {"manual_review_only", "public_html", "public_pdf"}
_REQUIREMENT_FIELDS = {
    "gpa", "familyIncome", "state", "category", "age", "level",
    "dateOfBirth", "domicile", "disabilityStatus", "course", "institutionName",
    "academicYear", "__document__",
}
_REQUIREMENT_OPERATORS = {
    "equals", "not_equals", "greater_than", "less_than",
    "greater_than_or_equal", "less_than_or_equal", "one_of", "exists",
}
_EVIDENCE_FIELDS = {
    "title", "provider", "sourceUrl", "academicYear", "applicationStartDate",
    "deadline", "schemeStatus", "eligibleStates", "eligibleCourses",
    "eligibleInstitutions", "academicRequirements", "familyIncomeLimit",
    "categoryConditions", "domicileConditions", "requiredDocuments",
    "amount", "currency", "applicationUrl", "applicationMode", "sourceRevisionDate",
}


class SourceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organization: str = Field(min_length=2, max_length=200)
    official_website: str = Field(min_length=8, max_length=2048)
    source_type: Literal["government_portal", "university", "foundation", "organization", "other"]
    jurisdiction: str = Field(min_length=2, max_length=100)
    supported_schemes: list[str] = Field(default_factory=list, max_length=100)
    access_notes: str = Field(default="", max_length=2000)

    @field_validator("official_website")
    @classmethod
    def validate_website(cls, value: str) -> str:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("An HTTPS official website without embedded credentials is required.")
        return value.rstrip("/")


class SourceReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_status: Literal["verified", "rejected"]
    ingestion_method: Literal["manual_review_only", "public_html", "public_pdf"]
    reliability_metadata: dict[str, str | int | float | bool | None] = Field(default_factory=dict)
    access_notes: str = Field(min_length=8, max_length=2000)


class IngestionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=8, max_length=2048)
    publication_date: str | None = Field(default=None, max_length=10)

    @field_validator("publication_date")
    @classmethod
    def validate_publication_date(cls, value: str | None) -> str | None:
        if value is not None:
            _validate_date(value)
        return value


class RequirementDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=3, max_length=500)
    field: str
    operator: str
    expected_value: str | int | float | bool | list[str | int | float | bool] | None
    expected_value_scale: str | None = Field(default=None, max_length=40)
    expected_period: Literal["annual", "monthly"] | None = None
    expected_currency: str | None = Field(default=None, max_length=8)
    expected_as_of_date: str | None = Field(default=None, max_length=10)
    required_document_id: str | None = Field(default=None, max_length=120)
    original_wording: str = Field(min_length=3, max_length=2000)
    quotation: str = Field(min_length=3, max_length=2000)

    @model_validator(mode="after")
    def validate_requirement_mapping(self):
        if self.field not in _REQUIREMENT_FIELDS:
            raise ValueError("Requirement field is not supported by the deterministic eligibility engine.")
        if self.operator not in _REQUIREMENT_OPERATORS:
            raise ValueError("Requirement operator is not supported.")
        if self.field == "__document__" and (self.operator != "exists" or not self.required_document_id):
            raise ValueError("Document requirements must use the exists operator and a document identifier.")
        if self.expected_as_of_date is not None:
            _validate_date(self.expected_as_of_date)
        return self


class RegistryEvidenceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field_name: str = Field(min_length=1, max_length=80)
    original_wording: str = Field(min_length=3, max_length=2000)
    quotation: str = Field(min_length=3, max_length=4000)
    normalized_value: Any = None

    @field_validator("field_name")
    @classmethod
    def validate_evidence_field(cls, value: str) -> str:
        if value not in _EVIDENCE_FIELDS and not re.fullmatch(r"requirement:\d{1,3}", value):
            raise ValueError("Unsupported evidence field.")
        return value


class ScholarshipDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ingestion_id: str = Field(min_length=1, max_length=36)
    revises_scholarship_id: str | None = Field(default=None, max_length=36)
    title: str = Field(min_length=3, max_length=200)
    provider: str = Field(min_length=2, max_length=200)
    academic_year: str | None = Field(default=None, max_length=20)
    application_start_date: str | None = Field(default=None, max_length=10)
    deadline: str | None = Field(default=None, max_length=10)
    scheme_status: Literal["unknown", "open", "closed", "paused"] = "unknown"
    eligible_states: list[str] = Field(default_factory=list, max_length=100)
    eligible_courses: list[str] = Field(default_factory=list, max_length=500)
    eligible_institutions: list[str] = Field(default_factory=list, max_length=500)
    academic_requirements: dict[str, Any] = Field(default_factory=dict)
    family_income_limit: float | None = Field(default=None, ge=0, le=1_000_000_000_000)
    category_conditions: list[str] = Field(default_factory=list, max_length=100)
    domicile_conditions: list[str] = Field(default_factory=list, max_length=100)
    required_documents: list[str] = Field(default_factory=list, max_length=200)
    amount: float | None = Field(default=None, ge=0, le=1_000_000_000_000)
    currency: str | None = Field(default=None, min_length=3, max_length=8)
    application_url: str | None = Field(default=None, max_length=2048)
    application_mode: Literal["online", "offline", "both", "unknown"] = "unknown"
    source_revision_date: str | None = Field(default=None, max_length=10)
    description: str = Field(default="", max_length=5000)
    requirements: list[RequirementDraft] = Field(default_factory=list, max_length=100)
    evidence: list[RegistryEvidenceInput] = Field(min_length=2, max_length=200)

    @field_validator("academic_year")
    @classmethod
    def validate_academic_year(cls, value: str | None) -> str | None:
        if value is not None and not re.fullmatch(r"20\d{2}(?:-(?:20)?\d{2})?", value):
            raise ValueError("Use an academic year such as 2026-27 or 2026.")
        return value

    @field_validator("application_start_date", "deadline", "source_revision_date")
    @classmethod
    def validate_dates(cls, value: str | None) -> str | None:
        if value is not None:
            _validate_date(value)
        return value

    @field_validator("application_url")
    @classmethod
    def validate_application_url(cls, value: str | None) -> str | None:
        if value is not None and urlsplit(value).scheme not in {"https", "http"}:
            raise ValueError("Application URL must use HTTP or HTTPS.")
        return value

    @field_validator("currency")
    @classmethod
    def normalize_currency(cls, value: str | None) -> str | None:
        return value.upper() if value is not None else None

    @field_validator("title", "provider")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        normalized = value.strip()
        if not normalized:
            raise ValueError("This value cannot be empty.")
        return normalized

    @model_validator(mode="after")
    def validate_evidence_coverage(self):
        names = [item.field_name for item in self.evidence]
        if len(names) != len(set(names)):
            raise ValueError("Provide one normalized assertion per field; conflicting claims must be reviewed separately.")
        evidence_fields = {item.field_name for item in self.evidence}
        required_fields = {"title", "provider"}
        for field in (
            "academic_year", "application_start_date", "deadline", "scheme_status",
            "eligible_states", "eligible_courses", "eligible_institutions",
            "academic_requirements", "family_income_limit", "category_conditions",
            "domicile_conditions", "required_documents", "amount", "currency",
            "application_url", "application_mode", "source_revision_date",
        ):
            value = getattr(self, field)
            if value is not None and value not in ([], {}) and value != "unknown":
                required_fields.add(_camel(field))
        missing = required_fields - evidence_fields
        missing_requirements = {
            f"requirement:{index}" for index in range(len(self.requirements))
        } - evidence_fields
        if missing or missing_requirements:
            raise ValueError(f"Every provided value and requirement needs evidence: {sorted(missing | missing_requirements)}")
        return self


class EvidenceReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verification_status: Literal["verified", "rejected"]
    reason: str = Field(min_length=8, max_length=1000)


def _validate_date(value: str) -> None:
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("Use a valid ISO date (YYYY-MM-DD).") from exc
    if parsed.isoformat() != value:
        raise ValueError("Use a valid ISO date (YYYY-MM-DD).")


def _camel(value: str) -> str:
    first, *rest = value.split("_")
    return first + "".join(part.title() for part in rest)


def _reviewer(user: UserAccount) -> None:
    allowed = {
        email.strip().casefold()
        for email in os.getenv("SOURCE_REGISTRY_REVIEWER_EMAILS", "").split(",")
        if email.strip()
    }
    if not allowed or user.normalized_email.casefold() not in allowed:
        raise HTTPException(status_code=403, detail="Source registry reviewer access is required.")


def _source_payload(source: ScholarshipSource) -> dict[str, Any]:
    return {
        "id": source.id,
        "organization": source.organization,
        "officialWebsite": source.official_website,
        "sourceType": source.source_type,
        "jurisdiction": source.jurisdiction,
        "supportedSchemes": source.supported_schemes,
        "ingestionMethod": source.ingestion_method,
        "verificationStatus": source.verification_status,
        "lastCheckedAt": source.last_checked_at.isoformat() if source.last_checked_at else None,
        "lastSuccessfulIngestionAt": source.last_successful_ingestion_at.isoformat() if source.last_successful_ingestion_at else None,
        "reliability": source.reliability_metadata,
        "accessNotes": source.access_notes,
    }


def _same_domain(source_url: str, requested_url: str) -> bool:
    source = urlsplit(source_url)
    requested = urlsplit(requested_url)
    return (
        requested.scheme == "https"
        and requested.hostname is not None
        and source.hostname is not None
        and requested.hostname.casefold() == source.hostname.casefold()
        and requested.username is None
        and requested.password is None
    )


def _requirement_fingerprint(scholarship_id: str, requirement: RequirementDraft) -> str:
    payload = f"{scholarship_id}|{json.dumps(requirement.model_dump(), sort_keys=True, default=str)}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _ensure_initial_sources(db: Session) -> list[ScholarshipSource]:
    candidates = [
        {
            "organization": "National Scholarship Portal",
            "official_website": "https://scholarships.gov.in",
            "source_type": "government_portal",
            "jurisdiction": "India",
            "access_notes": "Portal landing page confirmed. Official-source verification and permitted automated ingestion methods are not yet reviewed; manual_review_only.",
        },
        {
            "organization": "Karnataka State Scholarship Portal",
            "official_website": "https://ssp.karnataka.gov.in",
            "source_type": "government_portal",
            "jurisdiction": "Karnataka",
            "access_notes": "SSP portal destination confirmed. Official-source verification and permitted automated ingestion methods are not yet reviewed; manual_review_only.",
        },
    ]
    for candidate in candidates:
        exists = db.scalar(
            select(ScholarshipSource.id).where(
                ScholarshipSource.official_website == candidate["official_website"]
            )
        )
        if exists:
            continue
        db.add(ScholarshipSource(
            id=str(uuid5(NAMESPACE_URL, candidate["official_website"])),
            **candidate,
            supported_schemes=[],
            ingestion_method="manual_review_only",
            verification_status="unverified",
            reliability_metadata={"status": "unassessed"},
        ))
    db.commit()
    return db.scalars(select(ScholarshipSource)).all()


@router.get("/coverage")
def source_coverage(user: UserAccount = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = _ensure_initial_sources(db)
    groups = [
        ("National Scholarship Portal", lambda source: source.organization == "National Scholarship Portal"),
        ("Karnataka government scholarship sources", lambda source: source.jurisdiction == "Karnataka" and source.source_type == "government_portal"),
        ("Official university scholarship pages", lambda source: source.source_type == "university"),
        ("Verified private foundations and organizations", lambda source: source.source_type in {"foundation", "organization"}),
    ]
    return {
        "coverage": [
            {
                "category": label,
                "registeredSources": sum(matches(source) for source in rows),
                "status": "registered" if any(matches(source) for source in rows) else "not_registered",
            }
            for label, matches in groups
        ],
        "sources": [_source_payload(row) for row in rows],
        "note": "Unregistered coverage categories are not represented by invented source records. Access methods must be verified before ingestion is enabled.",
    }


@router.get("/reviewer/status")
def reviewer_status(user: UserAccount = Depends(get_current_user)):
    allowed = {
        email.strip().casefold()
        for email in os.getenv("SOURCE_REGISTRY_REVIEWER_EMAILS", "").split(",")
        if email.strip()
    }
    return {"canReviewSources": bool(allowed and user.normalized_email.casefold() in allowed)}


@router.get("/review-queue")
def source_review_queue(
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _reviewer(user)
    drafts = db.scalars(
        select(ScholarshipRecord)
        .where(
            ScholarshipRecord.source_registry_id.is_not(None),
            ScholarshipRecord.review_status == "draft",
        )
        .order_by(ScholarshipRecord.created_at)
    ).all()
    queue = []
    for scholarship in drafts:
        evidence_rows = db.scalars(
            select(ScholarshipRegistryEvidence)
            .where(ScholarshipRegistryEvidence.scholarship_id == scholarship.id)
            .order_by(ScholarshipRegistryEvidence.created_at)
        ).all()
        requirements = db.scalars(
            select(ScholarshipRequirementRecord)
            .where(ScholarshipRequirementRecord.scholarship_id == scholarship.id)
            .order_by(ScholarshipRequirementRecord.created_at)
        ).all()
        queue.append({
            "id": scholarship.id,
            "title": scholarship.title,
            "provider": scholarship.provider,
            "academicYear": scholarship.academic_year,
            "deadline": scholarship.deadline,
            "schemeStatus": scholarship.scheme_status,
            "sourceUrl": scholarship.source_url,
            "sourceRevisionDate": scholarship.source_revision_date,
            "evidence": [{
                "id": row.id,
                "field": row.field_name,
                "originalWording": row.original_wording,
                "normalizedValue": row.normalized_value,
                "quotation": row.quotation,
                "verificationStatus": row.verification_status,
                "reviewerReason": row.reviewer_reason,
            } for row in evidence_rows],
            "requirements": [{
                "id": row.id,
                "label": row.label,
                "field": row.field,
                "operator": row.operator,
                "expectedValue": row.expected_value,
                "evidenceId": row.registry_evidence_id,
                "compilationStatus": row.compilation_status,
            } for row in requirements],
        })
    return {"scholarships": queue}


@router.post("", status_code=201)
def register_source(
    payload: SourceCreate,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _reviewer(user)
    if db.scalar(select(ScholarshipSource.id).where(ScholarshipSource.official_website == payload.official_website)):
        raise HTTPException(status_code=409, detail="This official website is already registered.")
    source = ScholarshipSource(
        id=str(uuid.uuid4()),
        **payload.model_dump(),
        ingestion_method="manual_review_only",
        verification_status="unverified",
        reliability_metadata={"status": "unassessed"},
    )
    db.add(source)
    db.commit()
    db.refresh(source)
    return _source_payload(source)


@router.get("")
def list_sources(
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = _ensure_initial_sources(db)
    return {"sources": [_source_payload(row) for row in rows]}


@router.patch("/{source_id}/review")
def review_source(
    source_id: str,
    payload: SourceReview,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _reviewer(user)
    source = db.get(ScholarshipSource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found.")
    source.verification_status = payload.verification_status
    source.ingestion_method = payload.ingestion_method
    source.reliability_metadata = payload.reliability_metadata
    source.access_notes = payload.access_notes.strip()
    source.updated_at = utc_now()
    db.commit()
    db.refresh(source)
    return _source_payload(source)


@router.post("/{source_id}/ingestions", status_code=201)
async def ingest_source(
    source_id: str,
    payload: IngestionRequest,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _reviewer(user)
    source = db.get(ScholarshipSource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found.")
    if source.verification_status != "verified" or source.ingestion_method == "manual_review_only":
        raise HTTPException(status_code=409, detail="The source and its permitted public ingestion method must be reviewed first.")
    if not _same_domain(source.official_website, payload.url):
        raise HTTPException(status_code=422, detail="Ingestion URL must be HTTPS on the exact registered official host.")

    now = utc_now()
    source.last_checked_at = now
    attempt = SourceIngestionRecord(
        id=str(uuid.uuid4()),
        source_id=source.id,
        requested_url=payload.url,
        status="running",
        extracted_text=[],
        publication_date=payload.publication_date,
        review_status="needs_review",
        created_at=now,
    )
    db.add(attempt)
    db.commit()
    try:
        material = await fetch_url_source(payload.url, attempt.id)
    except SourceIngestionError as exc:
        attempt.status = "failed"
        attempt.error_message = str(exc)
        db.commit()
        raise HTTPException(
            status_code=502,
            detail={
                "message": attempt.error_message,
                "ingestionId": attempt.id,
                "retryable": True,
            },
        ) from exc
    expected_type = "pdf" if source.ingestion_method == "public_pdf" else "url"
    if material.source_type != expected_type:
        attempt.status = "failed"
        attempt.error_message = f"The retrieved source type does not match the reviewed {source.ingestion_method} method."
        db.commit()
        raise HTTPException(
            status_code=415,
            detail={"message": attempt.error_message, "ingestionId": attempt.id, "retryable": False},
        )

    text_content = [{"page": page, "text": text} for page, text in material.page_texts]
    normalized_hash = hashlib.sha256(
        "\n".join(f"{page}:{text}" for page, text in material.page_texts).encode("utf-8")
    ).hexdigest()
    duplicate = db.scalar(
        select(SourceIngestionRecord).where(
            SourceIngestionRecord.source_id == source.id,
            SourceIngestionRecord.content_hash == normalized_hash,
            SourceIngestionRecord.id != attempt.id,
            SourceIngestionRecord.status == "succeeded",
        )
    )
    attempt.status = "duplicate" if duplicate else "succeeded"
    attempt.content_hash = normalized_hash
    attempt.extracted_title = material.source_name[:200]
    attempt.extracted_text = text_content if not duplicate else []
    source.last_successful_ingestion_at = now
    db.commit()
    return {
        "id": attempt.id,
        "status": attempt.status,
        "contentHash": normalized_hash,
        "title": attempt.extracted_title,
        "publicationDate": attempt.publication_date,
        "reviewStatus": attempt.review_status,
        "duplicateOf": duplicate.id if duplicate else None,
    }


@router.get("/{source_id}/ingestions")
def list_ingestions(
    source_id: str,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    source = db.get(ScholarshipSource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found.")
    _reviewer(user)
    rows = db.scalars(
        select(SourceIngestionRecord)
        .where(SourceIngestionRecord.source_id == source_id)
        .order_by(SourceIngestionRecord.created_at.desc())
    ).all()
    return {"ingestions": [{
        "id": row.id,
        "url": row.requested_url,
        "status": row.status,
        "reviewStatus": row.review_status,
        "title": row.extracted_title,
        "contentHash": row.content_hash,
        "text": row.extracted_text,
        "error": row.error_message,
        "createdAt": row.created_at.isoformat(),
        "publicationDate": row.publication_date,
    } for row in rows]}


@router.post("/{source_id}/scholarships", status_code=201)
def create_scholarship_draft(
    source_id: str,
    payload: ScholarshipDraft,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _reviewer(user)
    source = db.get(ScholarshipSource, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found.")
    ingestion = db.get(SourceIngestionRecord, payload.ingestion_id)
    if ingestion is None or ingestion.source_id != source.id or ingestion.status != "succeeded":
        raise HTTPException(status_code=409, detail="A successful, non-duplicate source ingestion is required.")
    if payload.revises_scholarship_id:
        previous = db.get(ScholarshipRecord, payload.revises_scholarship_id)
        if previous is None or previous.source_registry_id != source.id or previous.title.casefold() != payload.title.casefold():
            raise HTTPException(status_code=422, detail="The selected historical revision must match this source and scholarship title.")
        if previous.review_status != "published":
            raise HTTPException(status_code=409, detail="Only a published scholarship can be revised.")
    else:
        duplicate = db.scalar(
            select(ScholarshipRecord).where(
                func.lower(ScholarshipRecord.title) == payload.title.casefold(),
                ScholarshipRecord.academic_year == payload.academic_year,
                ScholarshipRecord.review_status.in_({"draft", "published"}),
            )
        )
        if duplicate:
            message = (
                "A scholarship with this title and academic year already exists; use the revision flow."
                if duplicate.source_registry_id == source.id
                else "A possible duplicate or conflicting source record exists; review it before adding another opportunity."
            )
            raise HTTPException(
                status_code=409,
                detail={"message": message, "existingScholarshipId": duplicate.id},
            )

    text_pages = [str(item.get("text", "")) for item in ingestion.extracted_text if isinstance(item, dict)]
    quote_text = "\n".join(text_pages)
    supplied = payload.model_dump()
    evidence_by_field: dict[str, ScholarshipRegistryEvidence] = {}
    for evidence in payload.evidence:
        if _normalize_quote(evidence.quotation) not in _normalize_quote(quote_text):
            raise HTTPException(status_code=422, detail=f"Evidence quotation for {evidence.field_name} is not present in the ingested source.")
        if evidence.field_name.startswith("requirement:"):
            index = int(evidence.field_name.split(":", 1)[1])
            if index >= len(payload.requirements):
                raise HTTPException(status_code=422, detail="Evidence references a requirement that does not exist.")
            requirement = payload.requirements[index]
            if evidence.normalized_value != requirement.expected_value:
                raise HTTPException(status_code=422, detail=f"Evidence normalized value for {evidence.field_name} must match its requirement.")
            if evidence.quotation != requirement.quotation or evidence.original_wording != requirement.original_wording:
                raise HTTPException(status_code=422, detail=f"Requirement wording and quotation must match evidence {evidence.field_name}.")
        else:
            normalized_key = next(
                (key for key in supplied if _camel(key) == evidence.field_name),
                None,
            )
            if normalized_key is None or evidence.normalized_value != supplied[normalized_key]:
                raise HTTPException(status_code=422, detail=f"Evidence normalized value for {evidence.field_name} must match the submitted field.")

    scholarship_id = str(uuid.uuid4())
    source_url = ingestion.requested_url
    scholarship = ScholarshipRecord(
        id=scholarship_id,
        owner_user_id=None,
        project_id=None,
        title=payload.title.strip(),
        provider=payload.provider.strip(),
        amount=payload.amount,
        currency=payload.currency.upper() if payload.currency else None,
        deadline=payload.deadline,
        study_level=None,
        category="other",
        description=payload.description.strip(),
        source_url=source_url,
        provenance="verified_import",
        is_demo=False,
        application_cycle=payload.academic_year,
        academic_year=payload.academic_year,
        application_start_date=payload.application_start_date,
        scheme_status=payload.scheme_status,
        eligible_states=payload.eligible_states,
        eligible_courses=payload.eligible_courses,
        eligible_institutions=payload.eligible_institutions,
        academic_requirements=payload.academic_requirements,
        family_income_limit=payload.family_income_limit,
        category_conditions=payload.category_conditions,
        domicile_conditions=payload.domicile_conditions,
        required_documents=payload.required_documents,
        application_url=payload.application_url,
        application_mode=payload.application_mode,
        source_registry_id=source.id,
        source_verification_status="unverified",
        review_status="draft",
        source_revision_date=payload.source_revision_date,
        supersedes_scholarship_id=payload.revises_scholarship_id,
    )
    db.add(scholarship)
    db.flush()
    for evidence in payload.evidence:
        row = ScholarshipRegistryEvidence(
            id=str(uuid.uuid4()),
            scholarship_id=scholarship.id,
            ingestion_id=ingestion.id,
            field_name=evidence.field_name,
            original_wording=evidence.original_wording,
            normalized_value=evidence.normalized_value,
            quotation=evidence.quotation,
            verification_status="needs_review",
        )
        db.add(row)
        evidence_by_field[evidence.field_name] = row
    db.flush()
    for index, requirement in enumerate(payload.requirements):
        evidence_row = evidence_by_field[f"requirement:{index}"]
        db.add(ScholarshipRequirementRecord(
            id=str(uuid.uuid4()),
            scholarship_id=scholarship.id,
            project_id=None,
            source_id=None,
            claim_id=f"registry-{evidence_row.id}",
            fingerprint=_requirement_fingerprint(scholarship.id, requirement),
            requirement_key="eligibility",
            label=requirement.label,
            field=requirement.field,
            operator=requirement.operator,
            original_machine_operator=requirement.operator,
            expected_value=requirement.expected_value,
            original_claim_text=requirement.original_wording,
            required_document_id=requirement.required_document_id,
            failure_action="Review the cited official source and its applicable academic year.",
            validation_status="normalized_match",
            compilation_status="needs_review",
            source_url=source_url,
            source_name=ingestion.extracted_title,
            quotation=requirement.quotation,
            page_number=1,
            application_cycle=payload.academic_year,
            applicant_category=None,
            expected_value_scale=requirement.expected_value_scale,
            expected_period=requirement.expected_period,
            expected_currency=requirement.expected_currency,
            expected_as_of_date=requirement.expected_as_of_date,
            original_machine_value=requirement.expected_value,
            reviewer_override=None,
            reviewed_by_user_id=None,
            registry_evidence_id=evidence_row.id,
            compiler_version="registry-v1",
        ))
    db.commit()
    return {"id": scholarship.id, "reviewStatus": scholarship.review_status, "evidenceCount": len(payload.evidence)}


def _normalize_quote(value: str) -> str:
    return " ".join(value.split()).casefold()


@router.patch("/evidence/{evidence_id}/review")
def review_scholarship_evidence(
    evidence_id: str,
    payload: EvidenceReview,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _reviewer(user)
    evidence = db.get(ScholarshipRegistryEvidence, evidence_id)
    if evidence is None:
        raise HTTPException(status_code=404, detail="Scholarship evidence not found.")
    evidence.verification_status = payload.verification_status
    evidence.reviewer_id = user.id
    evidence.reviewer_reason = payload.reason.strip()
    evidence.reviewed_at = utc_now()
    db.commit()
    return {
        "id": evidence.id,
        "verificationStatus": evidence.verification_status,
        "reviewerReason": evidence.reviewer_reason,
        "reviewedAt": evidence.reviewed_at.isoformat(),
    }


@router.post("/scholarships/{scholarship_id}/publish")
def publish_scholarship(
    scholarship_id: str,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    _reviewer(user)
    scholarship = db.get(ScholarshipRecord, scholarship_id)
    if scholarship is None or not scholarship.source_registry_id:
        raise HTTPException(status_code=404, detail="Registry scholarship not found.")
    source = db.get(ScholarshipSource, scholarship.source_registry_id)
    if source is None or source.verification_status != "verified":
        raise HTTPException(status_code=409, detail="The official source must be verified before publishing.")
    evidence_rows = db.scalars(
        select(ScholarshipRegistryEvidence).where(ScholarshipRegistryEvidence.scholarship_id == scholarship.id)
    ).all()
    if not evidence_rows or any(row.verification_status not in {"verified", "rejected"} or row.reviewed_at is None for row in evidence_rows):
        raise HTTPException(status_code=409, detail="Every source assertion must be explicitly verified or rejected.")
    evidence_groups: dict[str, list[ScholarshipRegistryEvidence]] = {}
    for row in evidence_rows:
        evidence_groups.setdefault(row.field_name, []).append(row)
    if any(
        len({json.dumps(row.normalized_value, sort_keys=True, default=str) for row in group if row.verification_status == "verified"}) > 1
        for group in evidence_groups.values()
    ):
        raise HTTPException(status_code=409, detail="Conflicting verified source assertions remain unresolved; reject the incorrect assertion before publishing.")
    if any(not any(row.verification_status == "verified" for row in group) for group in evidence_groups.values()):
        raise HTTPException(status_code=409, detail="Every published field and requirement needs at least one verified source assertion.")
    if scholarship.supersedes_scholarship_id:
        previous = db.get(ScholarshipRecord, scholarship.supersedes_scholarship_id)
        if previous is None or previous.review_status != "published":
            raise HTTPException(status_code=409, detail="The historical scholarship revision is no longer publishable.")
        previous.review_status = "superseded"
        previous.scheme_status = "closed"
        previous.updated_at = utc_now()
    requirements = db.scalars(
        select(ScholarshipRequirementRecord).where(ScholarshipRequirementRecord.scholarship_id == scholarship.id)
    ).all()
    for requirement in requirements:
        evidence = db.get(ScholarshipRegistryEvidence, requirement.registry_evidence_id)
        if evidence is None or evidence.verification_status != "verified":
            raise HTTPException(status_code=409, detail="A requirement is missing verified source evidence.")
        requirement.compilation_status = "compiled"
        requirement.reviewed_by_user_id = user.id
        requirement.reviewed_at = utc_now()
        requirement.review_reason = evidence.reviewer_reason
    scholarship.review_status = "published"
    scholarship.source_verification_status = "verified"
    scholarship.last_verified_at = utc_now()
    scholarship.updated_at = utc_now()
    db.commit()
    return {
        "id": scholarship.id,
        "reviewStatus": scholarship.review_status,
        "sourceVerificationStatus": scholarship.source_verification_status,
        "lastVerifiedAt": scholarship.last_verified_at.isoformat(),
    }
