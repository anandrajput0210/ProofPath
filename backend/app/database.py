from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    inspect,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker, Session


class Base(DeclarativeBase):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class UserAccount(Base):
    __tablename__ = "user_accounts"
    __table_args__ = (UniqueConstraint("normalized_email", name="uq_user_account_normalized_email"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), nullable=False)
    normalized_email: Mapped[str] = mapped_column(String(320), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class UserSession(Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("ix_user_sessions_user_id", "user_id"),
        Index("ix_user_sessions_expires_at", "expires_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False)
    session_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    csrf_token_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StudentProfileModel(Base):
    __tablename__ = "student_profiles"
    __table_args__ = (UniqueConstraint("user_id", name="uq_student_profiles_user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    date_of_birth: Mapped[str | None] = mapped_column(String(10), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(30), nullable=True)
    district: Mapped[str | None] = mapped_column(String(100), nullable=True)
    study_level: Mapped[str | None] = mapped_column(String(40), nullable=True)
    academic_score: Mapped[float | None] = mapped_column(Numeric(12, 4), nullable=True)
    gpa_scale: Mapped[str | None] = mapped_column(String(40), nullable=True)
    institution_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    university_or_board: Mapped[str | None] = mapped_column(String(200), nullable=True)
    course: Mapped[str | None] = mapped_column(String(200), nullable=True)
    specialization: Mapped[str | None] = mapped_column(String(200), nullable=True)
    current_academic_year: Mapped[str | None] = mapped_column(String(30), nullable=True)
    current_semester_or_year: Mapped[str | None] = mapped_column(String(30), nullable=True)
    admission_year: Mapped[str | None] = mapped_column(String(10), nullable=True)
    previous_examination_results: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    percentage: Mapped[float | None] = mapped_column(Numeric(8, 4), nullable=True)
    cgpa: Mapped[float | None] = mapped_column(Numeric(8, 4), nullable=True)
    grading_scale: Mapped[str | None] = mapped_column(String(40), nullable=True)
    family_income: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    income_period: Mapped[str | None] = mapped_column(String(16), nullable=True)
    income_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    income_source: Mapped[str | None] = mapped_column(String(200), nullable=True)
    income_certificate_details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    domicile: Mapped[str | None] = mapped_column(String(100), nullable=True)
    applicant_category: Mapped[str | None] = mapped_column(String(80), nullable=True)
    disability_status: Mapped[str | None] = mapped_column(String(100), nullable=True)
    state_or_territory: Mapped[str | None] = mapped_column(String(100), nullable=True)
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    age_as_of_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    attributes: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class ResearchProject(Base):
    __tablename__ = "research_projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    access_token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("user_accounts.id", ondelete="SET NULL"), nullable=True, index=True)
    scholarship_name: Mapped[str] = mapped_column(String(200), nullable=False)
    target_application_cycle: Mapped[str | None] = mapped_column(String(80), nullable=True)
    applicant_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    input_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    latest_completed_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class ProjectRequirement(Base):
    __tablename__ = "project_requirements"
    __table_args__ = (UniqueConstraint("project_id", "requirement_key", name="uq_project_requirement_key"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_key: Mapped[str] = mapped_column(String(60), nullable=False)
    requirement_name: Mapped[str] = mapped_column(String(160), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    selected_subfields: Mapped[list] = mapped_column(JSON, nullable=False, default=list)


class ProjectSource(Base):
    __tablename__ = "project_sources"
    __table_args__ = (UniqueConstraint("project_id", "source_hash", name="uq_project_source_hash"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source_type: Mapped[str] = mapped_column(String(12), nullable=False)
    source_name: Mapped[str] = mapped_column(String(180), nullable=False)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    source_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    pages_reviewed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pages_with_text: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pages_without_text: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    review_completeness: Mapped[str] = mapped_column(String(16), nullable=False, default="partial")
    processing_status: Mapped[str] = mapped_column(String(16), nullable=False, default="pending")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Persist extracted text/page references rather than uploaded binary PDFs.
    # This keeps reruns possible without retaining the original file bytes.
    page_texts: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class AnalysisRun(Base):
    __tablename__ = "analysis_runs"
    __table_args__ = (
        Index(
            "uq_active_analysis_run_per_project",
            "project_id",
            unique=True,
            sqlite_where=text("status IN ('queued', 'running')"),
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued", index=True)
    input_version: Mapped[int] = mapped_column(Integer, nullable=False)
    input_snapshot: Mapped[dict] = mapped_column(JSON, nullable=False)
    model_name: Mapped[str] = mapped_column(String(120), nullable=False)
    prompt_version: Mapped[str] = mapped_column(String(80), nullable=False)
    report_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class RunClaim(Base):
    __tablename__ = "run_claims"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("project_sources.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)


class RunFinding(Base):
    __tablename__ = "run_findings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_key: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    finding_type: Mapped[str] = mapped_column(String(60), nullable=False)
    severity: Mapped[str] = mapped_column(String(16), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)


class RunVerificationTask(Base):
    __tablename__ = "run_verification_tasks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    requirement_key: Mapped[str | None] = mapped_column(String(60), nullable=True, index=True)
    priority: Mapped[str] = mapped_column(String(16), nullable=False)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)


class FindingClaim(Base):
    __tablename__ = "finding_claims"
    __table_args__ = (UniqueConstraint("finding_id", "claim_id", name="uq_finding_claim"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    finding_id: Mapped[str] = mapped_column(ForeignKey("run_findings.id", ondelete="CASCADE"), nullable=False, index=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("run_claims.id", ondelete="CASCADE"), nullable=False, index=True)


class ScholarshipRecord(Base):
    __tablename__ = "scholarship_records"
    __table_args__ = (
        Index("ix_scholarship_records_owner_user_id", "owner_user_id"),
        Index("ix_scholarship_records_provenance", "provenance"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    owner_user_id: Mapped[str | None] = mapped_column(ForeignKey("user_accounts.id", ondelete="SET NULL"), nullable=True)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("research_projects.id", ondelete="SET NULL"), nullable=True, unique=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    provider: Mapped[str | None] = mapped_column(String(200), nullable=True)
    amount: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    deadline: Mapped[str | None] = mapped_column(String(10), nullable=True)
    study_level: Mapped[str | None] = mapped_column(String(40), nullable=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="other")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    provenance: Mapped[str] = mapped_column(String(32), nullable=False)
    is_demo: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    application_cycle: Mapped[str | None] = mapped_column(String(80), nullable=True)
    academic_year: Mapped[str | None] = mapped_column(String(20), nullable=True)
    application_start_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    scheme_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unknown")
    eligible_states: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    eligible_courses: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    eligible_institutions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    academic_requirements: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    family_income_limit: Mapped[float | None] = mapped_column(Numeric(16, 2), nullable=True)
    category_conditions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    domicile_conditions: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    required_documents: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    application_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    application_mode: Mapped[str] = mapped_column(String(32), nullable=False, default="unknown")
    source_registry_id: Mapped[str | None] = mapped_column(ForeignKey("scholarship_sources.id", ondelete="SET NULL"), nullable=True, index=True)
    source_verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unverified")
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="draft")
    source_revision_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    supersedes_scholarship_id: Mapped[str | None] = mapped_column(ForeignKey("scholarship_records.id", ondelete="SET NULL"), nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class ScholarshipSource(Base):
    __tablename__ = "scholarship_sources"
    __table_args__ = (
        Index("ix_scholarship_sources_jurisdiction", "jurisdiction"),
        Index("ix_scholarship_sources_verification_status", "verification_status"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    organization: Mapped[str] = mapped_column(String(200), nullable=False)
    official_website: Mapped[str] = mapped_column(String(2048), nullable=False)
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    jurisdiction: Mapped[str] = mapped_column(String(100), nullable=False)
    supported_schemes: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    ingestion_method: Mapped[str] = mapped_column(String(40), nullable=False, default="manual_review_only")
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="unverified")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_successful_ingestion_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reliability_metadata: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    access_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class SourceIngestionRecord(Base):
    __tablename__ = "source_ingestion_records"
    __table_args__ = (
        Index("ix_source_ingestion_records_source_id", "source_id"),
        Index("ix_source_ingestion_records_content_hash", "content_hash"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    source_id: Mapped[str] = mapped_column(ForeignKey("scholarship_sources.id", ondelete="CASCADE"), nullable=False)
    requested_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    extracted_text: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    extracted_title: Mapped[str | None] = mapped_column(String(200), nullable=True)
    publication_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("user_accounts.id", ondelete="SET NULL"), nullable=True)
    review_status: Mapped[str] = mapped_column(String(24), nullable=False, default="needs_review")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class ScholarshipRegistryEvidence(Base):
    __tablename__ = "scholarship_registry_evidence"
    __table_args__ = (
        Index("ix_scholarship_registry_evidence_scholarship_id", "scholarship_id"),
        Index("ix_scholarship_registry_evidence_ingestion_id", "ingestion_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scholarship_id: Mapped[str] = mapped_column(ForeignKey("scholarship_records.id", ondelete="CASCADE"), nullable=False)
    ingestion_id: Mapped[str] = mapped_column(ForeignKey("source_ingestion_records.id", ondelete="CASCADE"), nullable=False)
    field_name: Mapped[str] = mapped_column(String(80), nullable=False)
    original_wording: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_value: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    quotation: Mapped[str] = mapped_column(Text, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="needs_review")
    reviewer_id: Mapped[str | None] = mapped_column(ForeignKey("user_accounts.id", ondelete="SET NULL"), nullable=True)
    reviewer_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class ScholarshipRequirementRecord(Base):
    __tablename__ = "scholarship_requirements"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_scholarship_requirements_fingerprint"),
        Index("ix_scholarship_requirements_scholarship_id", "scholarship_id"),
        Index("ix_scholarship_requirements_project_id", "project_id"),
        Index("ix_scholarship_requirements_source_id", "source_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scholarship_id: Mapped[str] = mapped_column(ForeignKey("scholarship_records.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("project_sources.id", ondelete="CASCADE"), nullable=True)
    claim_id: Mapped[str] = mapped_column(String(80), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    requirement_key: Mapped[str] = mapped_column(String(60), nullable=False)
    label: Mapped[str] = mapped_column(String(500), nullable=False)
    field: Mapped[str | None] = mapped_column(String(80), nullable=True)
    operator: Mapped[str | None] = mapped_column(String(40), nullable=True)
    original_machine_operator: Mapped[str | None] = mapped_column(String(40), nullable=True)
    expected_value: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    original_claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    required_document_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    failure_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    compilation_status: Mapped[str] = mapped_column(String(24), nullable=False, default="compiled")
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    source_name: Mapped[str | None] = mapped_column(String(180), nullable=True)
    quotation: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    application_cycle: Mapped[str | None] = mapped_column(String(80), nullable=True)
    applicant_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    normalized_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    normalization_details: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    expected_value_scale: Mapped[str | None] = mapped_column(String(40), nullable=True)
    expected_period: Mapped[str | None] = mapped_column(String(16), nullable=True)
    expected_currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    expected_as_of_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    original_machine_value: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    reviewer_override: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(ForeignKey("user_accounts.id", ondelete="SET NULL"), nullable=True)
    registry_evidence_id: Mapped[str | None] = mapped_column(ForeignKey("scholarship_registry_evidence.id", ondelete="SET NULL"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    compiler_version: Mapped[str] = mapped_column(String(24), nullable=False)
    parse_method: Mapped[str] = mapped_column(String(24), nullable=False, default="deterministic")
    is_disabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_user_overridden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class RequirementOverrideAudit(Base):
    __tablename__ = "requirement_override_audits"
    __table_args__ = (
        Index("ix_requirement_override_audits_requirement_id", "requirement_id"),
        Index("ix_requirement_override_audits_actor_user_id", "actor_user_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    requirement_id: Mapped[str] = mapped_column(ForeignKey("scholarship_requirements.id", ondelete="CASCADE"), nullable=False)
    actor_user_id: Mapped[str | None] = mapped_column(ForeignKey("user_accounts.id", ondelete="SET NULL"), nullable=True)
    actor_type: Mapped[str] = mapped_column(String(24), nullable=False)
    actor_token_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    old_value: Mapped[dict] = mapped_column(JSON, nullable=False)
    new_value: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class CompiledScholarshipFact(Base):
    __tablename__ = "compiled_scholarship_facts"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_compiled_scholarship_facts_fingerprint"),
        Index("ix_compiled_scholarship_facts_scholarship_id", "scholarship_id"),
        Index("ix_compiled_scholarship_facts_source_id", "source_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scholarship_id: Mapped[str] = mapped_column(ForeignKey("scholarship_records.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str | None] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=True)
    source_id: Mapped[str | None] = mapped_column(ForeignKey("project_sources.id", ondelete="CASCADE"), nullable=True)
    claim_id: Mapped[str] = mapped_column(String(80), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    fact_type: Mapped[str] = mapped_column(String(32), nullable=False)
    value: Mapped[str] = mapped_column(String(120), nullable=False)
    currency: Mapped[str | None] = mapped_column(String(8), nullable=True)
    payment_period: Mapped[str | None] = mapped_column(String(40), nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    source_name: Mapped[str] = mapped_column(String(180), nullable=False)
    quotation: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    validation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    original_claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    application_cycle: Mapped[str | None] = mapped_column(String(80), nullable=True)
    applicant_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    compiler_version: Mapped[str] = mapped_column(String(24), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class UnresolvedScholarshipClaim(Base):
    __tablename__ = "unresolved_scholarship_claims"
    __table_args__ = (
        Index("ix_unresolved_scholarship_claims_project_id", "project_id"),
        Index("ix_unresolved_scholarship_claims_run_id", "run_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    scholarship_id: Mapped[str] = mapped_column(ForeignKey("scholarship_records.id", ondelete="CASCADE"), nullable=False)
    project_id: Mapped[str] = mapped_column(ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False)
    run_id: Mapped[str] = mapped_column(ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False)
    claim_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    source_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    claim_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    quotation: Mapped[str | None] = mapped_column(Text, nullable=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class SavedScholarship(Base):
    __tablename__ = "saved_scholarships"
    __table_args__ = (UniqueConstraint("user_id", "scholarship_id", name="uq_saved_scholarship_user_record"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False, index=True)
    scholarship_id: Mapped[str] = mapped_column(ForeignKey("scholarship_records.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


class ApplicationRecord(Base):
    __tablename__ = "student_applications"
    __table_args__ = (
        UniqueConstraint("user_id", "scholarship_id", name="uq_student_application_user_scholarship"),
        Index("ix_student_applications_user_id", "user_id"),
        Index("ix_student_applications_stage", "stage"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False)
    scholarship_id: Mapped[str] = mapped_column(ForeignKey("scholarship_records.id", ondelete="CASCADE"), nullable=False)
    stage: Mapped[str] = mapped_column(String(24), nullable=False, default="saved")
    deadline_snapshot: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class ApplicationChecklistRecord(Base):
    __tablename__ = "application_checklist_items"
    __table_args__ = (UniqueConstraint("application_id", "item_id", name="uq_application_checklist_item"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    application_id: Mapped[str] = mapped_column(ForeignKey("student_applications.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id: Mapped[str] = mapped_column(String(120), nullable=False)
    task: Mapped[str] = mapped_column(String(500), nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class StudentDocument(Base):
    __tablename__ = "student_documents"
    __table_args__ = (Index("ix_student_documents_user_id", "user_id"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("user_accounts.id", ondelete="CASCADE"), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="missing")
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    stored_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detected_mime: Mapped[str | None] = mapped_column(String(100), nullable=True)
    file_size: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sha256_checksum: Mapped[str | None] = mapped_column(String(64), nullable=True)
    issuing_authority: Mapped[str | None] = mapped_column(String(200), nullable=True)
    issue_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    expiry_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    academic_year: Mapped[str | None] = mapped_column(String(30), nullable=True)
    verification_method: Mapped[str | None] = mapped_column(String(100), nullable=True)
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False, default="uploaded")
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)


class ProfileFactHistory(Base):
    __tablename__ = "profile_fact_history"
    __table_args__ = (
        Index("ix_profile_fact_history_profile_id", "profile_id"),
        Index("ix_profile_fact_history_fact_type", "fact_type"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    profile_id: Mapped[str] = mapped_column(ForeignKey("student_profiles.id", ondelete="CASCADE"), nullable=False)
    fact_type: Mapped[str] = mapped_column(String(80), nullable=False)
    value_json: Mapped[dict] = mapped_column(JSON, nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False)
    supporting_document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    valid_from: Mapped[str | None] = mapped_column(String(10), nullable=True)
    valid_until: Mapped[str | None] = mapped_column(String(10), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)


_engine = None
_SessionLocal = None


def _database_url() -> str:
    configured = os.getenv("DATABASE_URL", "").strip()
    if not configured:
        db_path = Path(__file__).resolve().parents[1] / "proofpath.db"
        return f"sqlite:///{db_path.as_posix()}"
    if configured.startswith("postgres://"):
        configured = "postgresql+psycopg://" + configured[len("postgres://"):]
    elif configured.startswith("postgresql://"):
        configured = "postgresql+psycopg://" + configured[len("postgresql://"):]
    return configured


def get_engine():
    global _engine, _SessionLocal
    if _engine is None:
        url = _database_url()
        kwargs = {"pool_pre_ping": True}
        if url.startswith("sqlite:"):
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        _engine = create_engine(url, **kwargs)
        if url.startswith("sqlite:"):
            @event.listens_for(_engine, "connect")
            def _enable_sqlite_foreign_keys(dbapi_connection, _connection_record):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.close()
        _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    return _engine


def get_session_factory():
    get_engine()
    return _SessionLocal


def init_db() -> None:
    apply_pending_migrations()


def apply_pending_migrations(engine=None) -> None:
    target = engine or get_engine()
    dialect = target.dialect.name
    if dialect not in {"sqlite", "postgresql"}:
        raise RuntimeError(f"Database migrations do not support the {dialect} dialect.")

    tables = set(inspect(target).get_table_names())
    with target.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, name VARCHAR(120) NOT NULL, "
            "applied_at TIMESTAMP WITH TIME ZONE NOT NULL)"
        )

    if "research_projects" not in tables:
        Base.metadata.create_all(bind=target)
        with target.begin() as connection:
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (1, 'initial_schema', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (2, 'grantly_integration', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (3, 'profile_document_vault', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (4, 'scholarship_source_registry', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (5, 'gemini_requirement_fallback', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (6, 'compiled_requirement_overrides', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (7, 'session_idle_expiry', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )
        return

    with target.connect() as connection:
        applied = connection.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = 2")
        ).first()
        baseline = connection.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = 1")
        ).first()
    if not baseline:
        with target.begin() as connection:
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (1, 'legacy_baseline', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )

    if not applied:
        migration_path = Path(__file__).resolve().parents[1] / "migrations" / dialect / "002_grantly_integration.sql"
        if not migration_path.is_file():
            raise RuntimeError(f"Required database migration is missing: {migration_path}")
        statements = [statement.strip() for statement in migration_path.read_text(encoding="utf-8").split(";") if statement.strip()]
        with target.begin() as connection:
            existing_columns = {column["name"] for column in inspect(connection).get_columns("research_projects")}
            for statement in statements:
                if statement.lower().startswith("alter table research_projects add column owner_user_id") and "owner_user_id" in existing_columns:
                    continue
                connection.exec_driver_sql(statement)
            connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (2, 'grantly_integration', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )

    with target.connect() as connection:
        applied_profile_vault = connection.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = 3")
        ).first()
    if not applied_profile_vault:
        migration_path = Path(__file__).resolve().parents[1] / "migrations" / dialect / "003_profile_document_vault.sql"
        if not migration_path.is_file():
            raise RuntimeError(f"Required database migration is missing: {migration_path}")
        statements = [statement.strip() for statement in migration_path.read_text(encoding="utf-8").split(";") if statement.strip()]
        with target.begin() as migration_connection:
            for statement in statements:
                migration_connection.exec_driver_sql(statement)
            migration_connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (3, 'profile_document_vault', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )

    with target.connect() as connection:
        applied_source_registry = connection.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = 4")
        ).first()
    if not applied_source_registry:
        migration_path = Path(__file__).resolve().parents[1] / "migrations" / dialect / "004_source_registry.sql"
        if not migration_path.is_file():
            raise RuntimeError(f"Required database migration is missing: {migration_path}")
        statements = [statement.strip() for statement in migration_path.read_text(encoding="utf-8").split(";") if statement.strip()]
        with target.begin() as migration_connection:
            for statement in statements:
                migration_connection.exec_driver_sql(statement)
            migration_connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (4, 'scholarship_source_registry', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )

    with target.connect() as connection:
        applied_gemini_fallback = connection.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = 5")
        ).first()
    if not applied_gemini_fallback:
        migration_path = Path(__file__).resolve().parents[1] / "migrations" / dialect / "005_gemini_requirement_fallback.sql"
        if not migration_path.is_file():
            raise RuntimeError(f"Required database migration is missing: {migration_path}")
        statements = [statement.strip() for statement in migration_path.read_text(encoding="utf-8").split(";") if statement.strip()]
        with target.begin() as migration_connection:
            existing_columns = {
                column["name"] for column in inspect(migration_connection).get_columns("scholarship_requirements")
            }
            for statement in statements:
                if statement.lower().startswith("alter table scholarship_requirements add column parse_method") and "parse_method" in existing_columns:
                    continue
                migration_connection.exec_driver_sql(statement)
            migration_connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (5, 'gemini_requirement_fallback', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )

    with target.connect() as connection:
        applied_requirement_overrides = connection.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = 6")
        ).first()
    if not applied_requirement_overrides:
        migration_path = Path(__file__).resolve().parents[1] / "migrations" / dialect / "006_compiled_requirement_overrides.sql"
        if not migration_path.is_file():
            raise RuntimeError(f"Required database migration is missing: {migration_path}")
        statements = [statement.strip() for statement in migration_path.read_text(encoding="utf-8").split(";") if statement.strip()]
        with target.begin() as migration_connection:
            existing_columns = {
                column["name"] for column in inspect(migration_connection).get_columns("scholarship_requirements")
            }
            for statement in statements:
                lower_statement = statement.lower()
                if lower_statement.startswith("alter table scholarship_requirements add column"):
                    column_name = lower_statement.split("add column", 1)[1].strip().split()[0]
                    if column_name in existing_columns:
                        continue
                migration_connection.exec_driver_sql(statement)
            migration_connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (6, 'compiled_requirement_overrides', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )

    with target.connect() as connection:
        applied_session_idle_expiry = connection.execute(
            text("SELECT 1 FROM schema_migrations WHERE version = 7")
        ).first()
    if not applied_session_idle_expiry:
        migration_path = Path(__file__).resolve().parents[1] / "migrations" / dialect / "007_session_idle_expiry.sql"
        if not migration_path.is_file():
            raise RuntimeError(f"Required database migration is missing: {migration_path}")
        statements = [statement.strip() for statement in migration_path.read_text(encoding="utf-8").split(";") if statement.strip()]
        with target.begin() as migration_connection:
            existing_columns = {
                column["name"] for column in inspect(migration_connection).get_columns("user_sessions")
            }
            for statement in statements:
                if statement.lower().startswith("alter table user_sessions add column last_seen_at") and "last_seen_at" in existing_columns:
                    continue
                migration_connection.exec_driver_sql(statement)
            migration_connection.exec_driver_sql(
                "INSERT INTO schema_migrations (version, name, applied_at) "
                "VALUES (7, 'session_idle_expiry', CURRENT_TIMESTAMP) "
                "ON CONFLICT (version) DO NOTHING"
            )

    Base.metadata.create_all(bind=target)


def get_db() -> Generator[Session, None, None]:
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


def reset_database_for_tests(url: str) -> None:
    """Replace the lazy engine in isolated unit tests only."""
    global _engine, _SessionLocal
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _SessionLocal = None
    os.environ["DATABASE_URL"] = url
    get_engine()
    Base.metadata.create_all(bind=_engine)
