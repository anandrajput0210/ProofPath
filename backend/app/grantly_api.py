from __future__ import annotations

import re
import uuid
import hashlib
import mimetypes
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile, File, Response
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth_api import get_current_user, get_optional_current_user
from app.database import (
    ApplicationChecklistRecord,
    ApplicationRecord,
    CompiledScholarshipFact,
    SavedScholarship,
    ScholarshipRecord,
    ScholarshipRequirementRecord,
    ScholarshipRegistryEvidence,
    ScholarshipSource,
    SourceIngestionRecord,
    StudentDocument,
    StudentProfileModel,
    ProfileFactHistory,
    RequirementOverrideAudit,
    ResearchProject,
    UserAccount,
    get_db,
    utc_now,
)
from app.grantly_seed import ensure_demo_catalogue
from app.requirement_compiler import _CATEGORIES, _LEVELS, _STATES, fact_supersession_statuses
from app.document_storage import ALLOWED_DOCUMENT_TYPES, LocalDocumentStorage, MAX_DOCUMENT_BYTES

router = APIRouter(prefix="/api/grantly", tags=["Grantly"])
profile_router = APIRouter(prefix="/api/profile", tags=["profile"])
_APPLICATION_STAGES = {"saved", "preparing", "ready", "applied", "under_review", "completed"}
_OPERATORS = {
    "equals", "not_equals", "greater_than", "less_than", "greater_than_or_equal",
    "less_than_or_equal", "one_of", "exists",
}


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    level: str | None = Field(default=None, max_length=40)
    gpa: float | None = Field(default=None, ge=0, le=100)
    gpaScale: str | None = Field(default=None, max_length=40)
    familyIncome: float | None = Field(default=None, ge=0, le=1_000_000_000_000)
    incomePeriod: Literal["annual", "monthly"] | None = None
    incomeCurrency: str | None = Field(default=None, min_length=3, max_length=8)
    category: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=100)
    age: int | None = Field(default=None, ge=0, le=120)
    ageAsOfDate: str | None = Field(default=None, max_length=10)
    attributes: dict[str, str | int | float | bool | None] | None = None
    dateOfBirth: str | None = Field(default=None, max_length=10)
    phone: str | None = Field(default=None, max_length=30)
    district: str | None = Field(default=None, max_length=100)
    institutionName: str | None = Field(default=None, max_length=200)
    universityOrBoard: str | None = Field(default=None, max_length=200)
    course: str | None = Field(default=None, max_length=200)
    specialization: str | None = Field(default=None, max_length=200)
    currentAcademicYear: str | None = Field(default=None, max_length=30)
    currentSemesterOrYear: str | None = Field(default=None, max_length=30)
    admissionYear: str | None = Field(default=None, max_length=10)
    previousExaminationResults: dict[str, str | int | float | bool | None] | None = None
    percentage: float | None = Field(default=None, ge=0, le=100)
    cgpa: float | None = Field(default=None, ge=0, le=100)
    gradingScale: str | None = Field(default=None, max_length=40)
    incomeSource: str | None = Field(default=None, max_length=200)
    incomeCertificateDetails: dict[str, str | int | float | bool | None] | None = None
    domicile: str | None = Field(default=None, max_length=100)
    disabilityStatus: str | None = Field(default=None, max_length=100)

    @field_validator("dateOfBirth", "ageAsOfDate")
    @classmethod
    def validate_profile_dates(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if len(value) != 10:
            raise ValueError("Use a valid ISO date (YYYY-MM-DD).")
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValueError("Use a valid ISO date (YYYY-MM-DD).") from exc
        return value


class ProfileMeUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=200)
    level: Literal["undergraduate", "postgraduate", "doctoral"] | None = None
    gpa: float | None = Field(default=None, ge=0, le=10)
    familyIncome: float | None = Field(default=None, ge=0)
    category: str | None = Field(default=None, max_length=80)
    state: str | None = Field(default=None, max_length=100)

    @field_validator("category")
    @classmethod
    def canonicalize_category(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = " ".join(value.casefold().split())
        canonical = _CATEGORIES.get(normalized)
        if canonical is None and normalized == "other":
            canonical = "other"
        if canonical is None:
            raise ValueError("Choose a supported canonical applicant category.")
        return canonical

    @field_validator("state")
    @classmethod
    def canonicalize_state(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        normalized = " ".join(value.casefold().split())
        canonical = _STATES.get(normalized)
        if canonical is None:
            raise ValueError("Choose a supported state or union territory.")
        return canonical


class DocumentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str | None = Field(default=None, min_length=1, max_length=120)
    category: str = Field(min_length=1, max_length=80)
    label: str = Field(min_length=1, max_length=200)
    status: Literal["missing", "uploaded", "needs_review", "user_confirmed"] = "missing"


class DocumentStatusPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["missing", "uploaded", "needs_review", "user_confirmed", "expired", "rejected"]


class SaveScholarshipRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scholarship_id: str = Field(min_length=1, max_length=36)


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scholarship_id: str = Field(min_length=1, max_length=36)


class ChecklistUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_id: str = Field(min_length=1, max_length=120)
    completed: bool


class ApplicationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: Literal["saved", "preparing", "ready", "applied", "under_review", "completed"] | None = None
    checklist: list[ChecklistUpdate] | None = Field(default=None, max_length=100)


class RequirementReviewPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_value: Any = Field(default=None, validation_alias=AliasChoices("expected_value", "value"))
    operator: Literal[
        "equals", "not_equals", "greater_than", "less_than",
        "greater_than_or_equal", "less_than_or_equal", "one_of", "exists",
    ] | None = None
    is_disabled: bool | None = None
    reset_to_source_value: bool = False
    reason: str = Field(min_length=8, max_length=1000)


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _profile_payload(profile: StudentProfileModel, user: UserAccount) -> dict[str, Any]:
    return {
        "name": profile.name or "",
        "email": profile.email or user.email,
        "dateOfBirth": profile.date_of_birth,
        "phone": profile.phone,
        "district": profile.district,
        "institutionName": profile.institution_name,
        "universityOrBoard": profile.university_or_board,
        "course": profile.course,
        "specialization": profile.specialization,
        "currentAcademicYear": profile.current_academic_year,
        "academicYear": profile.current_academic_year,
        "currentSemesterOrYear": profile.current_semester_or_year,
        "admissionYear": profile.admission_year,
        "previousExaminationResults": profile.previous_examination_results or {},
        "percentage": float(profile.percentage) if profile.percentage is not None else None,
        "cgpa": float(profile.cgpa) if profile.cgpa is not None else None,
        "gradingScale": profile.grading_scale,
        "level": profile.study_level,
        "gpa": float(profile.academic_score) if profile.academic_score is not None else None,
        "gpaScale": profile.gpa_scale,
        "familyIncome": float(profile.family_income) if profile.family_income is not None else None,
        "incomePeriod": profile.income_period,
        "incomeCurrency": profile.income_currency,
        "incomeSource": profile.income_source,
        "incomeCertificateDetails": profile.income_certificate_details or {},
        "category": profile.applicant_category,
        "domicile": profile.domicile,
        "disabilityStatus": profile.disability_status,
        "state": profile.state_or_territory,
        "age": profile.age,
        "ageAsOfDate": profile.age_as_of_date,
        "attributes": profile.attributes or {},
        "updatedAt": _iso(profile.updated_at),
    }


def _get_or_create_profile(db: Session, user: UserAccount) -> StudentProfileModel:
    profile = db.scalar(select(StudentProfileModel).where(StudentProfileModel.user_id == user.id))
    if profile is None:
        profile = StudentProfileModel(id=str(uuid.uuid4()), user_id=user.id, attributes={})
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def _profile_values(profile: StudentProfileModel) -> dict[str, Any]:
    return {
        "level": profile.study_level,
        "course": profile.course,
        "institutionName": profile.institution_name,
        "academicYear": profile.current_academic_year,
        "gpa": float(profile.academic_score) if profile.academic_score is not None else None,
        "gpaScale": profile.gpa_scale,
        "familyIncome": float(profile.family_income) if profile.family_income is not None else None,
        "incomePeriod": profile.income_period,
        "incomeCurrency": profile.income_currency,
        "category": profile.applicant_category,
        "state": profile.state_or_territory,
        "domicile": profile.domicile,
        "age": profile.age,
        "ageAsOfDate": profile.age_as_of_date,
    }


def _document_payload(document: StudentDocument) -> dict[str, Any]:
    today = date.today().isoformat()
    effective_status = document.status
    if document.expiry_date and document.expiry_date < today and document.status not in {"rejected"}:
        effective_status = "expired"
    return {
        "id": document.id,
        "category": document.category,
        "label": document.label,
        "status": effective_status,
        "verificationStatus": document.verification_status,
        "verificationMethod": document.verification_method,
        "verifiedAt": _iso(document.verified_at),
        "originalFilename": document.original_filename,
        "detectedMime": document.detected_mime,
        "fileSize": document.file_size,
        "sha256": document.sha256_checksum,
        "issuingAuthority": document.issuing_authority,
        "issueDate": document.issue_date,
        "expiryDate": document.expiry_date,
        "academicYear": document.academic_year,
        "updatedAt": _iso(document.updated_at),
        "metadata": document.metadata_json or {},
    }


def _requirement_payload(db: Session, requirement: ScholarshipRequirementRecord) -> dict[str, Any]:
    evidence = None
    if requirement.project_id and requirement.source_id:
        evidence = {
            "projectId": requirement.project_id,
            "sourceId": requirement.source_id,
            "claimId": requirement.claim_id,
            "sourceUrl": requirement.source_url,
            "quotation": requirement.quotation,
            "pageNumber": requirement.page_number,
            "validationStatus": requirement.validation_status,
            "claimText": requirement.original_claim_text,
            "applicationCycle": requirement.application_cycle,
            "applicantCategory": requirement.applicant_category,
        }
    elif requirement.registry_evidence_id:
        registry_evidence = db.get(ScholarshipRegistryEvidence, requirement.registry_evidence_id)
        if registry_evidence is not None:
            ingestion = db.get(SourceIngestionRecord, registry_evidence.ingestion_id)
            source = db.get(ScholarshipSource, ingestion.source_id) if ingestion else None
            evidence = {
                "sourceId": source.id if source else None,
                "sourceUrl": ingestion.requested_url if ingestion else None,
                "claimId": registry_evidence.id,
                "quotation": registry_evidence.quotation,
                "pageNumber": 1,
                "validationStatus": "normalized_match" if registry_evidence.verification_status == "verified" else registry_evidence.verification_status,
                "claimText": registry_evidence.original_wording,
                "applicationCycle": requirement.application_cycle,
                "applicantCategory": requirement.applicant_category,
            }
    effective_expected_value = requirement.expected_value
    effective_operator = requirement.operator
    if isinstance(requirement.reviewer_override, dict) and "expected_value" in requirement.reviewer_override:
        effective_expected_value = requirement.reviewer_override["expected_value"]
    if isinstance(requirement.reviewer_override, dict) and "operator" in requirement.reviewer_override:
        effective_operator = requirement.reviewer_override["operator"]
    payload = {
        "id": requirement.id,
        "label": requirement.label,
        "field": requirement.field,
        "operator": effective_operator,
        "originalMachineOperator": requirement.original_machine_operator or requirement.operator,
        "expectedValue": effective_expected_value,
        "expectedValueScale": requirement.expected_value_scale,
        "expectedPeriod": requirement.expected_period,
        "expectedCurrency": requirement.expected_currency,
        "expectedAsOfDate": requirement.expected_as_of_date,
        "requiredDocumentId": requirement.required_document_id,
        "failureAction": requirement.failure_action,
        "enabled": not requirement.is_disabled and requirement.compilation_status not in {"disabled", "superseded"},
        "isDisabled": requirement.is_disabled,
        "isUserOverridden": requirement.is_user_overridden,
        "compilationStatus": requirement.compilation_status,
        "originalMachineValue": requirement.original_machine_value,
        "parseMethod": requirement.parse_method,
        "normalizedValue": requirement.normalized_value,
        "normalizationDetails": requirement.normalization_details,
        "extractedUnit": (
            requirement.normalization_details.get("extracted_unit")
            if isinstance(requirement.normalization_details, dict)
            else None
        ),
        "verificationNote": (
            requirement.normalization_details.get("verification_note")
            if isinstance(requirement.normalization_details, dict)
            else None
        ),
        "reviewedAt": _iso(requirement.reviewed_at),
        "reviewReason": requirement.review_reason,
    }
    if evidence is not None:
        payload["sourceEvidence"] = evidence
    return payload


def _scholarship_payload(db: Session, scholarship: ScholarshipRecord) -> dict[str, Any]:
    requirements = db.scalars(
        select(ScholarshipRequirementRecord)
        .where(
            ScholarshipRequirementRecord.scholarship_id == scholarship.id,
            ScholarshipRequirementRecord.compilation_status.in_({"compiled", "needs_review"}),
        )
        .order_by(ScholarshipRequirementRecord.created_at, ScholarshipRequirementRecord.id)
    ).all()
    requirement_history = db.scalars(
        select(ScholarshipRequirementRecord)
        .where(
            ScholarshipRequirementRecord.scholarship_id == scholarship.id,
            ScholarshipRequirementRecord.compilation_status.in_({"disabled", "superseded"}),
        )
        .order_by(ScholarshipRequirementRecord.created_at, ScholarshipRequirementRecord.id)
    ).all()
    facts = db.scalars(
        select(CompiledScholarshipFact)
        .where(CompiledScholarshipFact.scholarship_id == scholarship.id)
        .order_by(CompiledScholarshipFact.created_at, CompiledScholarshipFact.id)
    ).all()
    fact_statuses = fact_supersession_statuses(facts)
    registry_source = db.get(ScholarshipSource, scholarship.source_registry_id) if scholarship.source_registry_id else None
    registry_evidence = db.scalars(
        select(ScholarshipRegistryEvidence)
        .where(
            ScholarshipRegistryEvidence.scholarship_id == scholarship.id,
            ScholarshipRegistryEvidence.verification_status == "verified",
        )
        .order_by(ScholarshipRegistryEvidence.created_at, ScholarshipRegistryEvidence.id)
    ).all()
    previous_revision = db.get(ScholarshipRecord, scholarship.supersedes_scholarship_id) if scholarship.supersedes_scholarship_id else None
    fact_history = []
    for fact in facts:
        is_disabled, needs_verification, verification_note = fact_statuses.get(
            fact.fingerprint,
            (False, False, None),
        )
        if not is_disabled and not needs_verification:
            continue
        fact_history.append({
            "id": fact.id,
            "factType": fact.fact_type,
            "value": fact.value,
            "currency": fact.currency,
            "paymentPeriod": fact.payment_period,
            "applicationCycle": fact.application_cycle,
            "status": "superseded" if is_disabled else "needs_review",
            "verificationNote": verification_note,
            "sourceEvidence": {
                "sourceId": fact.source_id,
                "claimId": fact.claim_id,
                "sourceName": fact.source_name,
                "sourceUrl": fact.source_url,
                "quotation": fact.quotation,
                "pageNumber": fact.page_number,
                "validationStatus": fact.validation_status,
            },
        })
    return {
        "id": scholarship.id,
        "title": scholarship.title,
        "provider": scholarship.provider or "",
        "amount": float(scholarship.amount) if scholarship.amount is not None else None,
        "currency": scholarship.currency,
        "deadline": scholarship.deadline,
        "studyLevel": scholarship.study_level or "all",
        "category": scholarship.category,
        "description": scholarship.description,
        "requirements": [_requirement_payload(db, item) for item in requirements],
        "requirementHistory": [_requirement_payload(db, item) for item in requirement_history],
        "factHistory": fact_history,
        "sourceUrl": scholarship.source_url,
        "provenance": "fictional_demo" if scholarship.is_demo else scholarship.provenance,
        "ownerUserId": scholarship.owner_user_id,
        "isDemo": scholarship.is_demo,
        "applicationCycle": scholarship.application_cycle,
        "academicYear": scholarship.academic_year or scholarship.application_cycle,
        "applicationStartDate": scholarship.application_start_date,
        "schemeStatus": scholarship.scheme_status,
        "eligibleStates": scholarship.eligible_states or [],
        "eligibleCourses": scholarship.eligible_courses or [],
        "eligibleInstitutions": scholarship.eligible_institutions or [],
        "academicRequirements": scholarship.academic_requirements or {},
        "familyIncomeLimit": float(scholarship.family_income_limit) if scholarship.family_income_limit is not None else None,
        "categoryConditions": scholarship.category_conditions or [],
        "domicileConditions": scholarship.domicile_conditions or [],
        "requiredDocuments": scholarship.required_documents or [],
        "applicationUrl": scholarship.application_url,
        "applicationMode": scholarship.application_mode,
        "sourceVerificationStatus": scholarship.source_verification_status,
        "reviewStatus": scholarship.review_status,
        "sourceRevisionDate": scholarship.source_revision_date,
        "lastVerifiedAt": _iso(scholarship.last_verified_at),
        "revisionHistory": ([{
            "id": previous_revision.id,
            "title": previous_revision.title,
            "academicYear": previous_revision.academic_year,
            "deadline": previous_revision.deadline,
            "schemeStatus": "superseded",
            "sourceRevisionDate": previous_revision.source_revision_date,
            "lastVerifiedAt": _iso(previous_revision.last_verified_at),
        }] if previous_revision else []),
        "sourceQuality": registry_source.reliability_metadata if registry_source else None,
        "sourceEvidence": [{
            "id": item.id,
            "field": item.field_name,
            "originalWording": item.original_wording,
            "normalizedValue": item.normalized_value,
            "quotation": item.quotation,
            "verificationStatus": item.verification_status,
            "reviewReason": item.reviewer_reason,
            "reviewedAt": _iso(item.reviewed_at),
        } for item in registry_evidence],
    }


def _accessible_scholarship(db: Session, user: UserAccount, scholarship_id: str) -> ScholarshipRecord:
    ensure_demo_catalogue(db)
    scholarship = db.get(ScholarshipRecord, scholarship_id)
    if scholarship is None or (
        not scholarship.is_demo
        and scholarship.owner_user_id != user.id
        and scholarship.review_status != "published"
        and scholarship.review_status != "superseded"
    ):
        raise HTTPException(status_code=404, detail="Scholarship not found.")
    return scholarship


def _requirement_review_actor(
    db: Session,
    scholarship: ScholarshipRecord,
    requirement: ScholarshipRequirementRecord,
    user: UserAccount | None,
    project_token: str | None,
    expected_project_id: str | None = None,
) -> tuple[str, str | None] | None:
    if scholarship.is_demo or scholarship.provenance != "proofpath_compiled":
        return None
    project = db.get(ResearchProject, requirement.project_id) if requirement.project_id else None
    if expected_project_id and (
        requirement.project_id != expected_project_id or project is None or project.id != expected_project_id
    ):
        return None
    token_hash = hashlib.sha256(project_token.encode("utf-8")).hexdigest() if project_token else None
    token_valid = bool(
        project is not None
        and token_hash
        and secrets.compare_digest(token_hash, project.access_token_hash)
    )
    if token_valid:
        return "project_token", token_hash
    user_owns_scholarship = bool(
        user
        and scholarship.owner_user_id == user.id
        and (project is None or project.owner_user_id == user.id)
    )
    if user_owns_scholarship:
        return "user", None
    return None


def _validated_review_value(
    requirement: ScholarshipRequirementRecord,
    value: Any,
    operator: str,
) -> Any:
    if requirement.field == "__document__":
        if operator != "exists" or value is not None:
            raise HTTPException(status_code=422, detail="A document requirement only supports exists without an editable value.")
        return None
    if requirement.field in {"gpa", "familyIncome", "age"}:
        if operator == "exists":
            if value is not None:
                raise HTTPException(status_code=422, detail="An exists operator cannot include a numeric value.")
            return None
        if operator not in {"greater_than", "less_than", "greater_than_or_equal", "less_than_or_equal"}:
            raise HTTPException(status_code=422, detail="This numeric requirement does not support the selected operator.")
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise HTTPException(status_code=422, detail="The reviewed value must be a non-negative number.")
        try:
            numeric_value = Decimal(str(value).strip())
        except (InvalidOperation, ValueError):
            raise HTTPException(status_code=422, detail="The reviewed value must be a non-negative number.")
        if not numeric_value.is_finite() or numeric_value < 0:
            raise HTTPException(status_code=422, detail="The reviewed value must be a non-negative number.")
        if requirement.field == "age" and numeric_value > 120:
            raise HTTPException(status_code=422, detail="The reviewed age threshold must not exceed 120.")
        if requirement.field == "gpa":
            scale = requirement.expected_value_scale
            maximum = {"percentage": Decimal(100), "10": Decimal(10), "4": Decimal(4)}.get(scale or "")
            if maximum is None or numeric_value > maximum:
                raise HTTPException(status_code=422, detail="The reviewed GPA value must fit its explicitly stated scale.")
        return value

    choices: dict[str, str]
    if requirement.field == "state":
        choices = {value.casefold(): value for value in set(_STATES.values())}
    elif requirement.field == "category":
        choices = {value.casefold(): value for value in set(_CATEGORIES.values())}
    elif requirement.field == "level":
        choices = {value.casefold(): value for value in set(_LEVELS.values())}
    else:
        raise HTTPException(status_code=422, detail="This requirement field cannot be user-overridden.")
    if operator == "one_of":
        if requirement.field != "state" or not isinstance(value, list) or not value:
            raise HTTPException(status_code=422, detail="one_of requires a non-empty list of canonical states.")
        normalized = []
        for item in value:
            if not isinstance(item, str) or item.strip().casefold() not in choices:
                raise HTTPException(status_code=422, detail="The reviewed value is not canonical for this field.")
            normalized.append(choices[item.strip().casefold()])
        return list(dict.fromkeys(normalized))
    if operator not in {"equals", "not_equals"} or not isinstance(value, str):
        raise HTTPException(status_code=422, detail="This categorical requirement needs a canonical scalar value.")
    canonical = choices.get(value.strip().casefold())
    if canonical is None:
        raise HTTPException(status_code=422, detail="The reviewed value is not canonical for this field.")
    return canonical


def _effective_review_state(requirement: ScholarshipRequirementRecord) -> dict[str, Any]:
    overrides = requirement.reviewer_override if isinstance(requirement.reviewer_override, dict) else {}
    return {
        "value": overrides.get("expected_value", requirement.expected_value),
        "operator": overrides.get("operator", requirement.operator),
        "is_disabled": requirement.is_disabled,
        "is_user_overridden": requirement.is_user_overridden,
        "review_note": requirement.review_reason,
    }


def _apply_requirement_review(
    db: Session,
    scholarship: ScholarshipRecord,
    requirement: ScholarshipRequirementRecord,
    payload: RequirementReviewPatch,
    user: UserAccount | None,
    actor_type: str,
    actor_token_hash: str | None,
) -> dict[str, Any]:
    reason = payload.reason.strip()
    if len(reason) < 8:
        raise HTTPException(status_code=422, detail="The review reason must contain at least eight non-space characters.")
    fields_set = payload.model_fields_set
    if "is_disabled" in fields_set and payload.is_disabled is None:
        raise HTTPException(status_code=422, detail="is_disabled must be a boolean when supplied.")
    if payload.reset_to_source_value and fields_set.intersection({"expected_value", "operator", "is_disabled"}):
        raise HTTPException(status_code=422, detail="Reset to source value cannot be combined with edited fields.")
    if not payload.reset_to_source_value and not fields_set.intersection({"expected_value", "operator", "is_disabled"}):
        raise HTTPException(status_code=422, detail="Provide an override, disable action, or reset to source value.")

    old_state = _effective_review_state(requirement)
    overrides = dict(requirement.reviewer_override) if isinstance(requirement.reviewer_override, dict) else {}
    if payload.reset_to_source_value:
        requirement.reviewer_override = None
        requirement.is_disabled = False
        requirement.is_user_overridden = False
        has_source_verification_note = bool(
            isinstance(requirement.normalization_details, dict)
            and requirement.normalization_details.get("verification_note")
        )
        requirement.compilation_status = (
            "needs_review"
            if requirement.parse_method == "gemini" or has_source_verification_note
            else "compiled"
        )
    else:
        effective_operator = payload.operator if "operator" in fields_set else old_state["operator"]
        effective_value = payload.expected_value if "expected_value" in fields_set else old_state["value"]
        validated_value = _validated_review_value(requirement, effective_value, effective_operator)
        if "expected_value" in fields_set:
            overrides["expected_value"] = validated_value
        if "operator" in fields_set:
            overrides["operator"] = effective_operator
        if payload.is_disabled is not None:
            requirement.is_disabled = payload.is_disabled
            overrides["is_disabled"] = payload.is_disabled
        if fields_set.intersection({"expected_value", "operator", "is_disabled"}):
            requirement.is_user_overridden = True
        requirement.reviewer_override = overrides or None
        if (
            fields_set.intersection({"expected_value", "operator"})
            and requirement.compilation_status == "needs_review"
            and not requirement.is_disabled
        ):
            requirement.compilation_status = "compiled"

    requirement.reviewed_by_user_id = user.id if user else None
    requirement.reviewed_at = utc_now()
    requirement.review_reason = reason
    new_state = _effective_review_state(requirement)
    db.add(RequirementOverrideAudit(
        id=str(uuid.uuid4()),
        requirement_id=requirement.id,
        actor_user_id=user.id if user else None,
        actor_type=actor_type,
        actor_token_hash=actor_token_hash,
        old_value=old_state,
        new_value=new_state,
        created_at=utc_now(),
    ))
    db.commit()
    db.refresh(requirement)
    return {
        "requirement": _requirement_payload(db, requirement),
        "original_machine_value": requirement.original_machine_value,
        "original_machine_operator": requirement.original_machine_operator,
        "reviewed_by_user_id": requirement.reviewed_by_user_id,
        "reviewed_at": _iso(requirement.reviewed_at),
        "review_reason": requirement.review_reason,
        "is_user_overridden": requirement.is_user_overridden,
    }


def _profile_value(profile: StudentProfileModel, field: str) -> Any:
    known = _profile_values(profile)
    if field in known:
        return known[field]
    return (profile.attributes or {}).get(field)


def _unresolved(requirement: dict[str, Any], explanation: str) -> dict[str, Any]:
    return {
        "requirementId": requirement["id"],
        "label": requirement["label"],
        "status": "unresolved",
        "explanation": explanation,
        "nextAction": "Review the source-backed requirement before relying on this result.",
        "evidence": requirement.get("sourceEvidence"),
    }


def _needs_review(requirement: dict[str, Any], explanation: str) -> dict[str, Any]:
    return {
        "requirementId": requirement["id"],
        "label": requirement["label"],
        "status": "needs_review",
        "explanation": explanation,
        "nextAction": "Review the quoted source and extracted value before using this condition.",
        "evidence": requirement.get("sourceEvidence"),
    }


def _document_requirement_state(document: StudentDocument | None) -> tuple[str, str]:
    if document is None:
        return "document_missing", "The required supporting document is not available in the profile."
    today = date.today().isoformat()
    if document.status in {"missing", "rejected", "expired"} or document.verification_status == "rejected":
        return "document_missing", f"{document.label} is missing, rejected, or expired."
    if document.expiry_date and document.expiry_date < today:
        return "document_missing", f"{document.label} has expired."
    if document.status == "verified" or document.verification_status == "issuer_verified":
        return "matched", f"{document.label} is verified by an authorized issuer or review."
    return "needs_verification", f"{document.label} is present or user-confirmed but is not issuer-verified."


def _evaluate_requirement(
    requirement: dict[str, Any],
    profile: StudentProfileModel,
    documents: dict[str, StudentDocument],
) -> dict[str, Any]:
    operator = requirement["operator"]
    field = requirement["field"]
    expected = requirement["expectedValue"]
    if not requirement["id"] or not requirement["label"] or not field or operator not in _OPERATORS:
        return _unresolved(requirement, "This requirement is incomplete or uses an unsupported operator.")
    if not requirement["enabled"] or requirement["compilationStatus"] == "disabled":
        return _unresolved(requirement, "This requirement is disabled and is not included in the eligibility decision.")
    if requirement["compilationStatus"] == "needs_review":
        return _needs_review(
            requirement,
            requirement.get("verificationNote")
            or "This source-derived requirement needs human review before it can affect eligibility.",
        )
    if requirement["compilationStatus"] != "compiled":
        return _unresolved(requirement, "This source-derived requirement is not active.")
    evidence = requirement.get("sourceEvidence")
    if evidence and evidence["validationStatus"] not in {"exact_match", "normalized_match"}:
        return _unresolved(requirement, "The attached source evidence is not verified.")

    if field == "__document__":
        document_id = requirement.get("requiredDocumentId")
        if not document_id:
            return _unresolved(requirement, "The document requirement has no structured document identifier.")
        document = documents.get(document_id)
        status, explanation = _document_requirement_state(document)
        return {
            "requirementId": requirement["id"],
            "label": requirement["label"],
            "status": status,
            "explanation": explanation,
            "nextAction": f"Prepare or verify {document.label.lower()}." if status != "matched" and document else None,
            "evidence": evidence,
        }

    actual = _profile_value(profile, field)
    if actual is None or actual == "":
        return {
            "requirementId": requirement["id"],
            "label": requirement["label"],
            "status": "needs_verification",
            "explanation": f"Your {field} is not in your profile, so this condition cannot be assessed yet.",
            "nextAction": requirement.get("failureAction") or f"Add {field} to your student profile.",
            "evidence": evidence,
        }
    if operator != "exists" and expected is None:
        return _unresolved(requirement, "The requirement has no expected value and cannot be evaluated safely.")
    if field == "gpa" and operator != "exists":
        scale = profile.gpa_scale
        expected_scale = requirement["expectedValueScale"]
        if not scale or not expected_scale or scale.strip().casefold() != expected_scale.strip().casefold():
            return _unresolved(requirement, "The academic score scales are missing or differ; no conversion is assumed.")
    if field == "familyIncome" and operator != "exists":
        if profile.income_period != requirement["expectedPeriod"] or not profile.income_period:
            return _unresolved(requirement, "The income period is missing or differs from the stated requirement.")
        if (
            not profile.income_currency
            or not requirement["expectedCurrency"]
            or profile.income_currency.upper() != requirement["expectedCurrency"].upper()
        ):
            return _unresolved(requirement, "The income currency is missing or differs from the stated requirement.")
    if field == "age" and operator != "exists":
        if not profile.age_as_of_date or profile.age_as_of_date != requirement["expectedAsOfDate"]:
            return _unresolved(requirement, "The applicant age and source requirement do not share an explicit as-of date.")

    if operator == "exists":
        matches = True
    elif operator in {"equals", "not_equals", "one_of"}:
        def normalize(value: Any) -> str:
            return re.sub(r"\s+", " ", str(value)).strip().casefold()
        if operator == "one_of":
            if not isinstance(expected, list) or not expected:
                return _unresolved(requirement, "The expected alternatives are invalid.")
            matches = normalize(actual) in {normalize(item) for item in expected}
        else:
            if isinstance(actual, (dict, list)) or isinstance(expected, (dict, list)):
                return _unresolved(requirement, "The requirement values are not valid comparable values.")
            equal = normalize(actual) == normalize(expected)
            matches = equal if operator == "equals" else not equal
    else:
        try:
            actual_number = Decimal(str(actual))
            expected_number = Decimal(str(expected))
        except (InvalidOperation, ValueError, TypeError):
            return _unresolved(requirement, "The requirement values are not valid comparable numbers.")
        if not actual_number.is_finite() or not expected_number.is_finite():
            return _unresolved(requirement, "The requirement values are not valid comparable numbers.")
        if operator == "greater_than":
            matches = actual_number > expected_number
        elif operator == "less_than":
            matches = actual_number < expected_number
        elif operator == "greater_than_or_equal":
            matches = actual_number >= expected_number
        else:
            matches = actual_number <= expected_number

    if not matches:
        return {
            "requirementId": requirement["id"],
            "label": requirement["label"],
            "status": "not_matched",
            "explanation": f"Your recorded {field} value does not meet the stated condition ({expected}).",
            "nextAction": requirement.get("failureAction") or "Review this condition against the official scholarship rules.",
            "evidence": evidence,
        }
    document_id = requirement.get("requiredDocumentId")
    if document_id:
        document = documents.get(document_id)
        status, explanation = _document_requirement_state(document)
        return {
            "requirementId": requirement["id"],
            "label": requirement["label"],
            "status": status,
            "explanation": explanation,
            "nextAction": f"Prepare or verify {document.label.lower()}." if status != "matched" and document else None,
            "evidence": evidence,
        }
    return {
        "requirementId": requirement["id"],
        "label": requirement["label"],
        "status": "matched",
        "explanation": "Your recorded information satisfies this condition.",
        "evidence": evidence,
    }


def _assessment(db: Session, user: UserAccount, scholarship: ScholarshipRecord, profile: StudentProfileModel) -> dict[str, Any]:
    requirements = [
        _requirement_payload(db, item)
        for item in db.scalars(
            select(ScholarshipRequirementRecord).where(
                ScholarshipRequirementRecord.scholarship_id == scholarship.id,
                ScholarshipRequirementRecord.compilation_status.in_({"compiled", "needs_review"}),
            )
        ).all()
    ]
    documents = {
        item.id: item
        for item in db.scalars(select(StudentDocument).where(StudentDocument.user_id == user.id)).all()
    }
    results = [
        _evaluate_requirement(item, profile, documents)
        for item in requirements
        if item["enabled"]
    ]
    blockers = [item for item in results if item["status"] != "matched"]
    scored_results = [item for item in results if item["status"] != "needs_review"]
    matched = sum(item["status"] == "matched" for item in scored_results)
    decision = (
        "insufficient_information" if not results
        else "not_eligible" if any(item["status"] == "not_matched" for item in results)
        else "insufficient_information" if blockers
        else "eligible"
    )
    return {
        "scholarshipId": scholarship.id,
        "results": results,
        "blockers": blockers,
        "canApply": decision == "eligible",
        "readinessScore": round(matched / len(scored_results) * 100) if scored_results else None,
        "decisionStatus": decision,
    }


def _application_payload(db: Session, application: ApplicationRecord) -> dict[str, Any]:
    items = db.scalars(
        select(ApplicationChecklistRecord)
        .where(ApplicationChecklistRecord.application_id == application.id)
        .order_by(ApplicationChecklistRecord.sort_order, ApplicationChecklistRecord.id)
    ).all()
    return {
        "id": application.id,
        "scholarshipId": application.scholarship_id,
        "stage": application.stage,
        "deadline": application.deadline_snapshot,
        "createdAt": _iso(application.created_at),
        "updatedAt": _iso(application.updated_at),
        "checklist": [
            {"id": item.item_id, "task": item.task, "completed": item.completed}
            for item in items
        ],
    }


def _deadline_is_open(deadline: str | None) -> bool:
    if not deadline:
        return False
    try:
        parsed = date.fromisoformat(deadline)
    except ValueError:
        return False
    return parsed.isoformat() == deadline and parsed >= date.today()


def _validate_stage_change(
    current: ApplicationRecord,
    next_stage: str,
    assessment: dict[str, Any],
    checklist: list[ApplicationChecklistRecord],
) -> None:
    if next_stage == current.stage:
        return
    submitted = {"applied", "under_review", "completed"}
    if current.stage in submitted and next_stage in submitted:
        return
    if current.stage in submitted:
        raise HTTPException(status_code=409, detail="A submitted application cannot be reopened for preparation.")
    if next_stage == "under_review" and current.stage != "applied":
        raise HTTPException(status_code=409, detail="Mark the application as applied before moving it into review.")
    if next_stage == "completed":
        raise HTTPException(status_code=409, detail="Only a submitted application can be marked completed.")
    if next_stage in {"ready", "applied"}:
        if not _deadline_is_open(current.deadline_snapshot):
            raise HTTPException(status_code=409, detail="The deadline has passed or is unavailable.")
        if not assessment["canApply"] or assessment["decisionStatus"] != "eligible":
            raise HTTPException(status_code=409, detail="Resolve all eligibility and verification blockers first.")
        if not checklist or not all(item.completed for item in checklist):
            raise HTTPException(status_code=409, detail="Complete every preparation checklist item first.")


def _recommendation_deadline(deadline: str | None) -> dict[str, Any]:
    if not deadline:
        return {"daysUntilDeadline": None, "label": "Date unavailable", "urgency": "none"}
    try:
        parsed = date.fromisoformat(deadline)
    except ValueError:
        return {"daysUntilDeadline": None, "label": "Date unavailable", "urgency": "none"}
    if parsed.isoformat() != deadline:
        return {"daysUntilDeadline": None, "label": "Date unavailable", "urgency": "none"}
    days = (parsed - date.today()).days
    if days < 0:
        return {
            "daysUntilDeadline": days,
            "label": f"Closed {abs(days)} day{'s' if abs(days) != 1 else ''} ago",
            "urgency": "closed",
        }
    if days == 0:
        return {"daysUntilDeadline": 0, "label": "Due today", "urgency": "high"}
    return {
        "daysUntilDeadline": days,
        "label": f"{days} day{'s' if days != 1 else ''} left",
        "urgency": "high" if days <= 3 else "medium" if days <= 14 else "low",
    }


@router.get("/profile")
def get_profile(
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _profile_payload(_get_or_create_profile(db, user), user)


@router.patch("/profile")
def update_profile(
    payload: ProfilePatch,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _update_profile_fields(db, user, payload.model_dump(exclude_unset=True))


@profile_router.get("/me")
def get_my_profile(
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _profile_payload(_get_or_create_profile(db, user), user)


@profile_router.put("/me")
def update_my_profile(
    payload: ProfileMeUpdate,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _update_profile_fields(db, user, payload.model_dump(exclude_unset=True))


def _update_profile_fields(
    db: Session,
    user: UserAccount,
    updates: dict[str, Any],
) -> dict[str, Any]:
    profile = _get_or_create_profile(db, user)
    columns = {
        "name": "name",
        "dateOfBirth": "date_of_birth",
        "phone": "phone",
        "district": "district",
        "institutionName": "institution_name",
        "universityOrBoard": "university_or_board",
        "course": "course",
        "specialization": "specialization",
        "currentAcademicYear": "current_academic_year",
        "currentSemesterOrYear": "current_semester_or_year",
        "admissionYear": "admission_year",
        "previousExaminationResults": "previous_examination_results",
        "percentage": "percentage",
        "cgpa": "cgpa",
        "gradingScale": "grading_scale",
        "level": "study_level",
        "gpa": "academic_score",
        "gpaScale": "gpa_scale",
        "familyIncome": "family_income",
        "incomePeriod": "income_period",
        "incomeCurrency": "income_currency",
        "incomeSource": "income_source",
        "incomeCertificateDetails": "income_certificate_details",
        "category": "applicant_category",
        "domicile": "domicile",
        "disabilityStatus": "disability_status",
        "state": "state_or_territory",
        "age": "age",
        "ageAsOfDate": "age_as_of_date",
        "attributes": "attributes",
    }
    for key, value in updates.items():
        if key == "email":
            continue
        if key == "name" and isinstance(value, str):
            value = value.strip() or None
        if key == "gpaScale" and isinstance(value, str):
            value = value.strip() or None
        if key == "incomeCurrency" and isinstance(value, str):
            value = value.strip().upper() or None
        old_value = getattr(profile, columns[key])
        if old_value != value:
            db.add(ProfileFactHistory(
                id=str(uuid.uuid4()),
                profile_id=profile.id,
                fact_type=key,
                value_json={"value": value},
                source_type="student_entered",
                verification_status="not_verified",
            ))
        setattr(profile, columns[key], value)
    profile.updated_at = utc_now()
    db.commit()
    db.refresh(profile)
    return _profile_payload(profile, user)


@router.get("/documents")
def list_documents(
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.scalars(
        select(StudentDocument).where(StudentDocument.user_id == user.id).order_by(StudentDocument.created_at)
    ).all()
    return {"documents": [_document_payload(row) for row in rows]}


@router.post("/documents", status_code=201)
def create_document(
    payload: DocumentCreate,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    document_id = payload.id.strip() if payload.id else str(uuid.uuid4())
    if not document_id:
        raise HTTPException(status_code=422, detail="Document ID cannot be empty.")
    existing = db.get(StudentDocument, document_id)
    if existing is not None:
        if existing.user_id != user.id:
            raise HTTPException(status_code=409, detail="A document with this ID already exists.")
        raise HTTPException(status_code=409, detail="This document already exists.")
    document = StudentDocument(
        id=document_id,
        user_id=user.id,
        category=payload.category.strip(),
        label=payload.label.strip(),
        status=payload.status,
        metadata_json={},
    )
    if not document.category or not document.label:
        raise HTTPException(status_code=422, detail="Document category and label are required.")
    db.add(document)
    db.commit()
    db.refresh(document)
    return _document_payload(document)


@router.patch("/documents/{document_id}")
def update_document_status(
    document_id: str,
    payload: DocumentStatusPatch,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    document = db.get(StudentDocument, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    document.status = payload.status
    document.updated_at = utc_now()
    db.commit()
    db.refresh(document)
    return _document_payload(document)


@router.post("/documents/{document_id}/upload", status_code=201)
async def upload_document(
    document_id: str,
    file: UploadFile = File(...),
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    document = db.get(StudentDocument, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    content = await file.read(MAX_DOCUMENT_BYTES + 1)
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if len(content) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="Document exceeds the 10 MB limit.")
    detected_mime = (file.content_type or mimetypes.guess_type(file.filename or "")[0] or "").lower()
    allowed = ALLOWED_DOCUMENT_TYPES.get(detected_mime)
    if allowed is None:
        raise HTTPException(status_code=415, detail="Allowed file types are PDF, JPEG and PNG.")
    extension, signature = allowed
    if not content.startswith(signature):
        raise HTTPException(status_code=415, detail="The file signature does not match the declared MIME type.")
    checksum = hashlib.sha256(content).hexdigest()
    duplicate = db.scalar(
        select(StudentDocument).where(
            StudentDocument.user_id == user.id,
            StudentDocument.sha256_checksum == checksum,
            StudentDocument.id != document_id,
        )
    )
    if duplicate is not None:
        raise HTTPException(status_code=409, detail="This file was already uploaded to the document vault.")

    storage = LocalDocumentStorage()
    original_name = storage.safe_original_filename(file.filename or "document")
    stored_key = storage.create_key(user.id, document_id, extension)
    try:
        storage.save(stored_key, content)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=500, detail="The document could not be stored safely.") from exc
    document.original_filename = original_name
    document.stored_filename = stored_key
    document.detected_mime = detected_mime
    document.file_size = len(content)
    document.sha256_checksum = checksum
    document.status = "needs_review"
    document.verification_status = "needs_review"
    document.verification_method = None
    document.verified_at = None
    document.updated_at = utc_now()
    db.commit()
    db.refresh(document)
    return _document_payload(document)


@router.get("/documents/{document_id}/download")
def download_document(
    document_id: str,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    document = db.get(StudentDocument, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    if not document.stored_filename:
        raise HTTPException(status_code=404, detail="No file has been uploaded for this document.")
    try:
        content = LocalDocumentStorage().read(document.stored_filename)
    except (OSError, ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail="The stored document is unavailable.") from exc
    headers = {"Content-Disposition": f"inline; filename=\"{LocalDocumentStorage.safe_original_filename(document.original_filename or 'document')}\""}
    return Response(content=content, media_type=document.detected_mime or "application/octet-stream", headers=headers)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(
    document_id: str,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    document = db.get(StudentDocument, document_id)
    if document is None or document.user_id != user.id:
        raise HTTPException(status_code=404, detail="Document not found.")
    if document.stored_filename:
        try:
            LocalDocumentStorage().delete(document.stored_filename)
        except (OSError, ValueError) as exc:
            raise HTTPException(status_code=500, detail="The stored document could not be removed.") from exc
    db.delete(document)
    db.commit()
    return Response(status_code=204)


@router.get("/scholarships")
def list_scholarships(
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ensure_demo_catalogue(db)
    rows = db.scalars(
        select(ScholarshipRecord)
        .where(
            (ScholarshipRecord.is_demo.is_(True))
            | (ScholarshipRecord.owner_user_id == user.id)
            | (ScholarshipRecord.review_status == "published")
        )
        .order_by(ScholarshipRecord.deadline, ScholarshipRecord.title)
    ).all()
    return {"scholarships": [_scholarship_payload(db, row) for row in rows]}


@router.get("/scholarships/{scholarship_id}")
def get_scholarship(
    scholarship_id: str,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return _scholarship_payload(db, _accessible_scholarship(db, user, scholarship_id))


@router.patch("/scholarships/{scholarship_id}/requirements/{requirement_id}/review")
def review_compiled_requirement(
    scholarship_id: str,
    requirement_id: str,
    payload: RequirementReviewPatch,
    x_project_token: str | None = Header(default=None),
    user: UserAccount | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    scholarship = db.get(ScholarshipRecord, scholarship_id)
    if scholarship is None:
        raise HTTPException(status_code=404, detail="Source-compiled requirement not found.")
    requirement = db.scalar(
        select(ScholarshipRequirementRecord).where(
            ScholarshipRequirementRecord.id == requirement_id,
            ScholarshipRequirementRecord.scholarship_id == scholarship.id,
        )
    )
    if requirement is None:
        raise HTTPException(status_code=404, detail="Source-compiled requirement not found.")
    actor = _requirement_review_actor(db, scholarship, requirement, user, x_project_token)
    if actor is None:
        raise HTTPException(status_code=404, detail="Source-compiled requirement not found.")
    return _apply_requirement_review(db, scholarship, requirement, payload, user if actor[0] == "user" else None, actor[0], actor[1])


@router.get("/scholarships/{scholarship_id}/eligibility")
def scholarship_eligibility(
    scholarship_id: str,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    scholarship = _accessible_scholarship(db, user, scholarship_id)
    profile = _get_or_create_profile(db, user)
    return _assessment(db, user, scholarship, profile)


@router.get("/recommendations")
def recommendations(
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ensure_demo_catalogue(db)
    profile = _get_or_create_profile(db, user)
    scholarships = db.scalars(
        select(ScholarshipRecord)
        .where(
            (ScholarshipRecord.is_demo.is_(True))
            | (ScholarshipRecord.owner_user_id == user.id)
            | (ScholarshipRecord.review_status == "published")
        )
    ).all()
    ranked = []
    for scholarship in scholarships:
        assessment = _assessment(db, user, scholarship, profile)
        deadline = _recommendation_deadline(scholarship.deadline)
        if scholarship.scheme_status in {"closed", "paused", "superseded"}:
            deadline = {
                **deadline,
                "label": {
                    "closed": "Scheme closed",
                    "paused": "Scheme paused",
                    "superseded": "Superseded by a newer revision",
                }[scholarship.scheme_status],
                "urgency": "closed",
            }
            assessment["canApply"] = False
        elif deadline["urgency"] == "closed":
                assessment["canApply"] = False
        review_results = [item for item in assessment["results"] if item["status"] == "needs_review"]
        review_warnings = [item["explanation"] for item in review_results]
        scored_results = [item for item in assessment["results"] if item["status"] != "needs_review"]
        matched = sum(item["status"] == "matched" for item in scored_results)
        unresolved = sum(item["status"] in {"needs_verification", "document_missing", "unresolved"} for item in scored_results)
        mismatched = sum(item["status"] == "not_matched" for item in scored_results)
        has_assessment = bool(scored_results)
        review_only_blocker = (
            bool(review_results)
            and has_assessment
            and all(item["status"] == "matched" for item in scored_results)
        )
        has_sufficient_information = assessment["decisionStatus"] != "insufficient_information" or review_only_blocker
        fit_score = (
            round(((matched + unresolved * 0.5) / len(scored_results)) * 100)
            if has_assessment and has_sufficient_information
            else None
        )
        if deadline["urgency"] == "closed":
            fit_label = "Deadline passed"
            fit_order = 4
        elif not has_assessment:
            fit_label = "Insufficient information"
            fit_order = 3
        elif mismatched:
            fit_label = "Review fit"
            fit_order = 2
        elif unresolved:
            fit_label = "Potential fit"
            fit_order = 1
        else:
            fit_label = "Strong fit"
            fit_order = 0
        reasons = []
        if not has_assessment:
            reasons.append("Eligibility has not been evaluated against any valid requirements.")
        elif mismatched:
            reasons.append(f"{mismatched} requirement{'s' if mismatched != 1 else ''} do not currently match.")
        elif unresolved:
            reasons.append(f"{unresolved} item{'s' if unresolved != 1 else ''} need verification, review, or a document.")
        else:
            reasons.append("All listed requirements currently match.")
        if has_assessment:
            reasons.append(f"{matched} of {len(scored_results)} active compiled requirements currently matched.")
        if deadline["daysUntilDeadline"] is not None and deadline["daysUntilDeadline"] >= 0:
            reasons.append(f"Application {deadline['label'].lower()}.")
        ranked.append({
            "scholarship": _scholarship_payload(db, scholarship),
            "assessment": assessment,
            "fitScore": fit_score,
            "fitLabel": fit_label,
            "reasons": reasons,
            "reviewCount": len(review_results),
            "reviewWarnings": review_warnings,
            "deadline": deadline,
            "_sort": (
                fit_order,
                -(fit_score if fit_score is not None else -1),
                deadline["daysUntilDeadline"] if deadline["daysUntilDeadline"] is not None else 2**31 - 1,
                -(float(scholarship.amount) if scholarship.amount is not None else -1),
            ),
        })
    ranked.sort(key=lambda item: item["_sort"])
    for item in ranked:
        item.pop("_sort")
    return {
        "recommendations": ranked,
        "note": "Ordering reflects requirement fit, deadline, and known award amount only; it is not an award probability.",
    }


@router.get("/saved-scholarships")
def list_saved_scholarships(
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    saved = db.scalars(
        select(SavedScholarship).where(SavedScholarship.user_id == user.id).order_by(SavedScholarship.created_at.desc())
    ).all()
    scholarships = []
    for item in saved:
        scholarship = db.get(ScholarshipRecord, item.scholarship_id)
        if scholarship is not None and (scholarship.is_demo or scholarship.owner_user_id == user.id):
            scholarships.append(_scholarship_payload(db, scholarship))
    return {"scholarships": scholarships}


@router.post("/saved-scholarships", status_code=201)
def save_scholarship(
    payload: SaveScholarshipRequest,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    scholarship = _accessible_scholarship(db, user, payload.scholarship_id)
    existing = db.scalar(
        select(SavedScholarship).where(
            SavedScholarship.user_id == user.id,
            SavedScholarship.scholarship_id == scholarship.id,
        )
    )
    if existing is None:
        existing = SavedScholarship(id=str(uuid.uuid4()), user_id=user.id, scholarship_id=scholarship.id)
        db.add(existing)
        db.commit()
    return {"scholarshipId": scholarship.id, "saved": True}


@router.delete("/saved-scholarships/{scholarship_id}")
def unsave_scholarship(
    scholarship_id: str,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    saved = db.scalar(
        select(SavedScholarship).where(
            SavedScholarship.user_id == user.id,
            SavedScholarship.scholarship_id == scholarship_id,
        )
    )
    if saved is not None:
        db.delete(saved)
        db.commit()
    return {"scholarshipId": scholarship_id, "saved": False}


@router.get("/applications")
def list_applications(
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = db.scalars(
        select(ApplicationRecord).where(ApplicationRecord.user_id == user.id).order_by(ApplicationRecord.updated_at.desc())
    ).all()
    return {"applications": [_application_payload(db, item) for item in rows]}


@router.post("/applications", status_code=201)
def create_application(
    payload: ApplicationCreate,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    scholarship = _accessible_scholarship(db, user, payload.scholarship_id)
    application = db.scalar(
        select(ApplicationRecord).where(
            ApplicationRecord.user_id == user.id,
            ApplicationRecord.scholarship_id == scholarship.id,
        )
    )
    if application is None:
        application = ApplicationRecord(
            id=str(uuid.uuid4()),
            user_id=user.id,
            scholarship_id=scholarship.id,
            stage="saved",
            deadline_snapshot=scholarship.deadline,
        )
        db.add(application)
        db.flush()
        checklist = [
            ("review-requirements", "Review source-backed scholarship requirements"),
            ("prepare-materials", "Prepare the required application materials"),
            ("check-deadline", "Check the official deadline and submission instructions"),
        ]
        for order, (item_id, task) in enumerate(checklist):
            db.add(ApplicationChecklistRecord(
                id=str(uuid.uuid4()),
                application_id=application.id,
                item_id=item_id,
                task=task,
                completed=False,
                sort_order=order,
            ))
        db.commit()
        db.refresh(application)
    return _application_payload(db, application)


@router.patch("/applications/{application_id}")
def update_application(
    application_id: str,
    payload: ApplicationPatch,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    application = db.get(ApplicationRecord, application_id)
    if application is None or application.user_id != user.id:
        raise HTTPException(status_code=404, detail="Application not found.")
    checklist = db.scalars(
        select(ApplicationChecklistRecord).where(ApplicationChecklistRecord.application_id == application.id)
    ).all()
    if payload.checklist is not None:
        updates = {item.item_id: item for item in payload.checklist}
        if len(updates) != len(payload.checklist):
            raise HTTPException(status_code=422, detail="Checklist updates must not contain duplicate item IDs.")
        known_ids = {item.item_id for item in checklist}
        if not set(updates).issubset(known_ids):
            raise HTTPException(status_code=422, detail="A checklist item does not belong to this application.")
        for item in checklist:
            if item.item_id in updates:
                item.completed = updates[item.item_id].completed

    if payload.stage is not None:
        scholarship = _accessible_scholarship(db, user, application.scholarship_id)
        profile = _get_or_create_profile(db, user)
        assessment = _assessment(db, user, scholarship, profile)
        _validate_stage_change(application, payload.stage, assessment, checklist)
        application.stage = payload.stage

    application.updated_at = utc_now()
    db.commit()
    db.refresh(application)
    return _application_payload(db, application)


@router.delete("/applications/{application_id}")
def delete_application(
    application_id: str,
    user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    application = db.get(ApplicationRecord, application_id)
    if application is None or application.user_id != user.id:
        raise HTTPException(status_code=404, detail="Application not found.")
    db.delete(application)
    db.commit()
    return {"deleted": True, "applicationId": application_id}
