from __future__ import annotations

import hashlib
import json

from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.database import ScholarshipRecord, ScholarshipRequirementRecord

_DEMO_SCHOLARSHIPS = [
    {
        "id": "future-engineers",
        "title": "Future Engineers Merit Grant",
        "provider": "Northstar Learning Trust",
        "amount": 75000,
        "currency": "INR",
        "deadline": "2026-11-24",
        "study_level": "undergraduate",
        "category": "merit",
        "description": "Fictional demonstration award for undergraduate engineering and technology learners.",
        "source_url": "https://example.org/grants/future-engineers",
        "requirements": [
            ("fe-level", "Currently enrolled in an undergraduate programme", "level", "equals", "undergraduate", None, None, None),
            ("fe-gpa", "Minimum academic score of 7.5 / 10", "gpa", "greater_than_or_equal", 7.5, None, "10", None),
            ("fe-income", "Annual family income at or below INR 800,000", "familyIncome", "less_than_or_equal", 800000, None, None, ("annual", "INR")),
            ("fe-transcript", "Academic transcript", "level", "exists", None, "academic-transcript", None, None),
        ],
    },
    {
        "id": "progress-support",
        "title": "Student Progress Support Fund",
        "provider": "BrightPath Education Collective",
        "amount": 50000,
        "currency": "INR",
        "deadline": "2026-12-02",
        "study_level": "undergraduate",
        "category": "need_based",
        "description": "Fictional demonstration need-based grant for essential education costs.",
        "source_url": "https://example.org/grants/progress-support",
        "requirements": [
            ("ps-level", "Currently enrolled in an undergraduate programme", "level", "equals", "undergraduate", None, None, None),
            ("ps-income", "Annual family income below INR 500,000", "familyIncome", "less_than", 500000, None, None, ("annual", "INR")),
            ("ps-certificate", "Income certificate", "familyIncome", "exists", None, "income-certificate", None, None),
        ],
    },
    {
        "id": "digital-futures",
        "title": "Digital Futures STEM Award",
        "provider": "Open Horizons Initiative",
        "amount": 100000,
        "currency": "INR",
        "deadline": "2026-12-15",
        "study_level": "undergraduate",
        "category": "stem",
        "description": "Fictional demonstration award for students pursuing science, technology, engineering, or mathematics.",
        "source_url": "https://example.org/grants/digital-futures",
        "requirements": [
            ("df-level", "Undergraduate or postgraduate study", "level", "one_of", ["undergraduate", "postgraduate"], None, None, None),
            ("df-gpa", "Minimum academic score of 8.0 / 10", "gpa", "greater_than_or_equal", 8, None, "10", None),
            ("df-portfolio", "Project portfolio", "gpa", "exists", None, "project-portfolio", None, None),
        ],
    },
    {
        "id": "regional-access",
        "title": "Regional Learning Access Grant",
        "provider": "Common Ground Foundation",
        "amount": 35000,
        "currency": "INR",
        "deadline": "2026-11-18",
        "study_level": "all",
        "category": "need_based",
        "description": "Fictional demonstration regional education grant for learners in selected southern states.",
        "source_url": "https://example.org/grants/regional-access",
        "requirements": [
            ("ra-state", "Residence in Karnataka, Kerala, or Tamil Nadu", "state", "one_of", ["Karnataka", "Kerala", "Tamil Nadu"], None, None, None),
            ("ra-income", "Annual family income at or below INR 600,000", "familyIncome", "less_than_or_equal", 600000, None, None, ("annual", "INR")),
            ("ra-bank", "Bank account proof", "state", "exists", None, "bank-proof", None, None),
        ],
    },
    {
        "id": "research-next",
        "title": "Next Chapter Research Fellowship",
        "provider": "Meridian Research Network",
        "amount": 120000,
        "currency": "INR",
        "deadline": "2027-01-12",
        "study_level": "postgraduate",
        "category": "merit",
        "description": "Fictional demonstration postgraduate fellowship for early-stage research projects.",
        "source_url": "https://example.org/grants/next-chapter",
        "requirements": [
            ("nc-level", "Currently enrolled in a postgraduate programme", "level", "equals", "postgraduate", None, None, None),
            ("nc-gpa", "Minimum academic score of 8.0 / 10", "gpa", "greater_than_or_equal", 8, None, "10", None),
        ],
    },
    {
        "id": "community-leaders",
        "title": "Community Leaders Education Award",
        "provider": "Civic Futures Fund",
        "amount": 40000,
        "currency": "INR",
        "deadline": "2026-12-21",
        "study_level": "all",
        "category": "diversity",
        "description": "Fictional demonstration award recognizing student community learning contributions.",
        "source_url": "https://example.org/grants/community-leaders",
        "requirements": [
            ("cl-level", "Enrolled in a recognised degree programme", "level", "exists", None, None, None, None),
            ("cl-income", "Annual family income below INR 1,000,000", "familyIncome", "less_than", 1000000, None, None, ("annual", "INR")),
            ("cl-reference", "Academic reference", "level", "exists", None, "academic-reference", None, None),
        ],
    },
]


def ensure_demo_catalogue(db: Session) -> None:
    try:
        for data in _DEMO_SCHOLARSHIPS:
            if db.get(ScholarshipRecord, data["id"]) is not None:
                continue
            scholarship = ScholarshipRecord(
                id=data["id"],
                title=data["title"],
                provider=data["provider"],
                amount=data["amount"],
                currency=data["currency"],
                deadline=data["deadline"],
                study_level=data["study_level"],
                category=data["category"],
                description=data["description"],
                source_url=data["source_url"],
                provenance="fictional_demo",
                is_demo=True,
            )
            db.add(scholarship)
            db.flush()
            for requirement in data["requirements"]:
                req_id, label, field, operator, expected, document_id, scale, income = requirement
                fingerprint = hashlib.sha256(
                    json.dumps([data["id"], req_id], separators=(",", ":")).encode("utf-8")
                ).hexdigest()
                db.add(ScholarshipRequirementRecord(
                    id=req_id,
                    scholarship_id=scholarship.id,
                    claim_id=req_id,
                    fingerprint=fingerprint,
                    requirement_key="demo",
                    label=label,
                    field=field,
                    operator=operator,
                    expected_value=expected,
                    original_claim_text="Fictional demonstration condition; not an official scholarship rule.",
                    required_document_id=document_id,
                    failure_action="This fictional example is for demonstration only.",
                    validation_status="demo_seed",
                    compilation_status="compiled",
                    source_name="Fictional Grantly demonstration seed",
                    quotation="Demo-only condition; no official source evidence is represented.",
                    page_number=1,
                    normalization_details={},
                    expected_value_scale=scale,
                    expected_period=income[0] if income else None,
                    expected_currency=income[1] if income else None,
                    original_machine_value=expected,
                    compiler_version="demo",
                ))
        db.commit()
    except IntegrityError:
        db.rollback()
        missing = [item["id"] for item in _DEMO_SCHOLARSHIPS if db.get(ScholarshipRecord, item["id"]) is None]
        if missing:
            raise
