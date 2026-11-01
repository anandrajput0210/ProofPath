from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.ai_extraction import ExtractedClaim, GeminiExtraction

REQUIREMENTS: list[dict[str, Any]] = [
    {
        "key": "eligibility", "name": "Eligibility criteria",
        "description": "Applicant qualifications and restrictions.",
        "subfields": ["Academic qualifications", "Age limits", "Income limits", "Residency or applicant category"],
    },
    {
        "key": "application_deadline", "name": "Application deadline and cycle",
        "description": "Opening/closing dates and the application period.",
        "subfields": ["Opening date", "Closing date", "Application cycle"],
    },
    {
        "key": "required_documents", "name": "Required documents",
        "description": "Certificates, proofs, forms and attachments.",
        "subfields": ["Identity proof", "Income certificate", "Academic documents", "Other required attachments"],
    },
    {
        "key": "scholarship_amount", "name": "Scholarship amount",
        "description": "Award amount, currency and payment frequency.",
        "subfields": ["Award amount", "Currency", "Payment frequency"],
    },
    {
        "key": "application_process", "name": "Official application process",
        "description": "Where and how to submit an application.",
        "subfields": ["Official application portal", "Submission method", "Application steps"],
    },
    {
        "key": "renewal_conditions", "name": "Renewal conditions",
        "description": "Renewal availability and continuation requirements.",
        "subfields": ["Renewal availability", "Academic performance threshold", "Continuation conditions"],
    },
]


def _collapse_whitespace(value: str) -> str:
    return re.sub(r"\s+", " ", value, flags=re.UNICODE).strip()


def _norm(value: str | None) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (value or "").casefold()).strip()


def validate_quote_on_page(quote: str, page_text: str) -> str | None:
    """Return exact_match/normalized_match, or None when the quote is not on this page."""
    if not quote or not quote.strip():
        return None
    if quote in page_text:
        return "exact_match"
    if _collapse_whitespace(quote) in _collapse_whitespace(page_text):
        return "normalized_match"
    return None


class VerifiedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str
    requirement_key: str
    requirement_name: str
    source_name: str
    subfield: str | None
    claim_text: str
    page_number: int
    quotation: str
    validation_status: str
    value_type: str
    value: str | None
    currency: str | None
    unit_or_period: str | None
    application_cycle: str | None
    applicant_category: str | None
    date_role: str | None
    source_id: str = "source-1"
    source_url: str | None = None


class RejectedClaim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_key: str
    page_number: int
    reason: str
    subfield: str | None = None
    source_id: str | None = None


class SubfieldAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    subfield: str
    coverage: str
    claim_ids: list[str] = Field(default_factory=list)
    explanation: str


class RequirementAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requirement_key: str
    requirement_name: str
    # evidence_found means every selected subfield has accepted evidence, or the
    # user selected no subfields and category-level evidence was found.
    # partially_answered means some, but not all, selected subfields have evidence.
    coverage: str
    explanation: str
    claims: list[VerifiedClaim]
    subfield_assessments: list[SubfieldAssessment] = Field(default_factory=list)
    conflict_status: str = "none_detected"
    freshness_status: str = "cycle_unknown"
    signals: list[str] = Field(default_factory=list)


class IntelligenceFinding(BaseModel):
    model_config = ConfigDict(extra="forbid")

    finding_id: str
    requirement_key: str
    finding_type: str
    severity: str
    title: str
    explanation: str
    claim_ids: list[str] = Field(default_factory=list)
    recommended_action: str


class VerificationTask(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_id: str
    requirement_key: str | None = None
    priority: str
    title: str
    reason: str
    action: str
    related_finding_ids: list[str] = Field(default_factory=list)


class BuiltReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claims: list[VerifiedClaim]
    requirements: list[RequirementAssessment]
    rejected_claims: list[RejectedClaim]
    findings: list[IntelligenceFinding] = Field(default_factory=list)
    verification_tasks: list[VerificationTask] = Field(default_factory=list)


def build_report(
    extraction: GeminiExtraction,
    page_texts: list[tuple[int, str]],
    source_name: str,
    review_completeness: str,
) -> BuiltReport:
    """Phase 2 single-PDF report builder retained for backward-compatible endpoint."""
    page_map = {page_number: text for page_number, text in page_texts}
    requirement_names = {item["key"]: item["name"] for item in REQUIREMENTS}
    verified: list[VerifiedClaim] = []
    rejected: list[RejectedClaim] = []
    seen_evidence: set[tuple[str, int, str]] = set()
    for index, candidate in enumerate(extraction.claims[:40], start=1):
        page_text = page_map.get(candidate.page_number)
        if page_text is None:
            rejected.append(RejectedClaim(requirement_key=candidate.requirement_key, page_number=candidate.page_number, reason="The cited page was not successfully extracted from this PDF."))
            continue
        validation = validate_quote_on_page(candidate.evidence_quote, page_text)
        if validation is None:
            rejected.append(RejectedClaim(requirement_key=candidate.requirement_key, page_number=candidate.page_number, reason="The supporting quotation could not be found on the cited page."))
            continue
        evidence_key = (candidate.requirement_key, candidate.page_number, _collapse_whitespace(candidate.evidence_quote))
        if evidence_key in seen_evidence:
            continue
        seen_evidence.add(evidence_key)
        if not candidate.claim_text.strip():
            rejected.append(RejectedClaim(requirement_key=candidate.requirement_key, page_number=candidate.page_number, reason="The extracted claim text was empty.", subfield=_resolve_candidate_subfield(candidate), source_id=candidate.source_id))
            continue
        verified.append(VerifiedClaim(
            claim_id=f"claim-{index}", requirement_key=candidate.requirement_key,
            requirement_name=requirement_names[candidate.requirement_key], source_name=source_name,
            subfield=candidate.subfield, claim_text=candidate.claim_text, page_number=candidate.page_number,
            quotation=candidate.evidence_quote, validation_status=validation, value_type=candidate.value_type,
            value=candidate.value, currency=candidate.currency, unit_or_period=candidate.unit_or_period,
            application_cycle=candidate.application_cycle, applicant_category=candidate.applicant_category,
            date_role=candidate.date_role,
        ))

    assessments: list[RequirementAssessment] = []
    for requirement in REQUIREMENTS:
        matching = [claim for claim in verified if claim.requirement_key == requirement["key"]]
        if matching:
            coverage, explanation = "evidence_found", f"{len(matching)} claim(s) were extracted and their quotations matched the cited PDF page(s)."
        elif any(item.requirement_key == requirement["key"] for item in rejected) or review_completeness == "partial":
            coverage, explanation = "unable_to_assess", "The review did not establish whether this requirement is addressed."
        else:
            coverage, explanation = "not_identified_in_reviewed_material", "No supporting claim was identified in the successfully analyzed PDF text. This is a potential information gap, not proof that the requirement does not exist."
        assessments.append(RequirementAssessment(requirement_key=requirement["key"], requirement_name=requirement["name"], coverage=coverage, explanation=explanation, claims=matching))
    return BuiltReport(claims=verified, requirements=assessments, rejected_claims=rejected)


def _parse_cycle(value: str | None) -> tuple[int, int] | None:
    if not value:
        return None
    text = value.strip().replace("–", "-").replace("—", "-").replace("/", "-")
    match = re.search(r"(20\d{2})\s*-\s*(\d{2}|20\d{2})", text)
    if match:
        start = int(match.group(1))
        suffix = match.group(2)
        end = int(suffix) if len(suffix) == 4 else (start // 100) * 100 + int(suffix)
        if end < start:
            end += 100
        return start, end
    single = re.search(r"\b(20\d{2})\b", text)
    if single:
        year = int(single.group(1))
        return year, year
    return None


def _cycle_relation(claim_cycle: str | None, target_cycle: str | None, requirement_key: str | None = None) -> str:
    claim = _parse_cycle(claim_cycle)
    target = _parse_cycle(target_cycle)
    if claim is None or target is None:
        return "cycle_unknown"
    if claim == target:
        return "target_cycle"
    # Renewal conditions commonly describe continuation in the academic cycle
    # immediately after the target application cycle. Do not mislabel that as
    # stale or mismatched information.
    if requirement_key == "renewal_conditions" and claim[0] == target[1]:
        return "following_renewal_cycle"
    if claim[0] < target[0]:
        return "earlier_cycle"
    return "cycle_mismatch"


def _normalize_date_role(value: str | None) -> str | None:
    text = _norm(value)
    if not text:
        return None
    if "renew" in text:
        return "renewal"
    if any(token in text.split() for token in ("opening", "open", "start", "starting")):
        return "opening"
    if any(token in text.split() for token in ("closing", "close", "deadline", "due", "last")):
        return "closing"
    return text


def _resolve_candidate_subfield(candidate: ExtractedClaim) -> str | None:
    if candidate.subfield and candidate.subfield.strip():
        return candidate.subfield.strip()
    if candidate.requirement_key == "application_deadline":
        role = _normalize_date_role(candidate.date_role)
        if role == "opening":
            return "Opening date"
        if role == "closing":
            return "Closing date"
    return None


def _parse_iso_date(value: str | None):
    if not value:
        return None
    from datetime import date
    try:
        return date.fromisoformat(value.strip())
    except (TypeError, ValueError):
        return None


def _parse_decimal(value: str | None) -> Decimal | None:
    if not value:
        return None
    cleaned = value.replace(",", "").strip()
    match = re.search(r"-?\d+(?:\.\d+)?", cleaned)
    if not match:
        return None
    try:
        return Decimal(match.group(0))
    except InvalidOperation:
        return None


def _currency_code(value: str | None) -> str | None:
    if not value:
        return None
    normalized = value.strip().upper()
    aliases = {"₹": "INR", "RS": "INR", "RS.": "INR", "RUPEE": "INR", "RUPEES": "INR", "$": "USD", "US$": "USD", "£": "GBP", "€": "EUR"}
    return aliases.get(normalized, normalized if re.fullmatch(r"[A-Z]{3}", normalized) else None)


def _comparison_context(a: VerifiedClaim, b: VerifiedClaim, target_category: str | None) -> str:
    """Return aligned, unclear, or mismatch for cycle/category comparability."""
    cycle_a, cycle_b = _parse_cycle(a.application_cycle), _parse_cycle(b.application_cycle)
    if cycle_a is None or cycle_b is None:
        return "unclear"
    if cycle_a != cycle_b:
        return "mismatch"

    category_a, category_b = _norm(a.applicant_category), _norm(b.applicant_category)
    target_category_norm = _norm(target_category)
    if category_a and category_b:
        if category_a != category_b:
            return "mismatch"
        if target_category_norm and category_a != target_category_norm:
            return "mismatch"
        return "aligned"
    if target_category:
        return "unclear"
    # If neither source scopes its statement to a category and the user did not
    # specify one, comparisons remain at the same broad scholarship scope.
    return "aligned" if not category_a and not category_b else "unclear"


def _make_finding(
    requirement_key: str,
    finding_type: str,
    severity: str,
    title: str,
    explanation: str,
    claims: list[VerifiedClaim],
    action: str,
) -> IntelligenceFinding:
    ids = sorted({claim.claim_id for claim in claims})
    stable = "-".join(ids) or finding_type
    return IntelligenceFinding(
        finding_id=f"{finding_type}-{requirement_key}-{stable}",
        requirement_key=requirement_key,
        finding_type=finding_type,
        severity=severity,
        title=title,
        explanation=explanation,
        claim_ids=ids,
        recommended_action=action,
    )


def _detect_value_comparisons(
    claims: list[VerifiedClaim],
    target_cycle: str | None,
    target_category: str | None,
) -> list[IntelligenceFinding]:
    findings: list[IntelligenceFinding] = []
    pairs_seen: set[tuple[str, str, str]] = set()

    for index, left in enumerate(claims):
        for right in claims[index + 1:]:
            if left.requirement_key != right.requirement_key or left.source_id == right.source_id:
                continue
            key = left.requirement_key
            comparable = False
            left_value = right_value = None
            mismatch_title = ""
            mismatch_reason = ""
            context_unclear = False

            if key == "application_deadline" and left.value_type == right.value_type == "date":
                date_left, date_right = _parse_iso_date(left.value), _parse_iso_date(right.value)
                role_left, role_right = _normalize_date_role(left.date_role), _normalize_date_role(right.date_role)
                if date_left is None or date_right is None or date_left == date_right:
                    continue
                # Opening and closing dates are different facts, not a contradiction.
                if role_left and role_right and role_left != role_right:
                    continue
                if role_left is None or role_right is None:
                    context_unclear = True
                context = _comparison_context(left, right, target_category)
                if context == "mismatch":
                    mismatch_title = "Deadline claims refer to different cycles or applicant categories"
                    mismatch_reason = "The sources describe different dates, but their explicit application-cycle or applicant-category contexts differ. They are not treated as a contradiction."
                elif context == "unclear":
                    context_unclear = True
                else:
                    comparable = not context_unclear
                left_value, right_value = date_left.isoformat(), date_right.isoformat()

            elif key == "scholarship_amount" and left.value_type == right.value_type == "money":
                # Monetary values are compared only for the same declared subfield.
                if not left.subfield or not right.subfield or _norm(left.subfield) != _norm(right.subfield):
                    continue
                amount_left, amount_right = _parse_decimal(left.value), _parse_decimal(right.value)
                if amount_left is None or amount_right is None:
                    continue
                currency_left, currency_right = _currency_code(left.currency), _currency_code(right.currency)
                period_left, period_right = _norm(left.unit_or_period), _norm(right.unit_or_period)
                if amount_left == amount_right and currency_left == currency_right and period_left == period_right:
                    continue
                if amount_left == amount_right and (not currency_left or not currency_right or not period_left or not period_right):
                    continue
                if currency_left is None or currency_right is None or not period_left or not period_right:
                    context_unclear = True
                elif currency_left != currency_right:
                    mismatch_title = "Award amounts use different currencies"
                    mismatch_reason = "The numeric values differ and the sources use different currencies. They cannot be compared as a direct contradiction without conversion and scope review."
                elif period_left != period_right:
                    mismatch_title = "Award amounts use different payment periods"
                    mismatch_reason = "The sources state amounts over different payment periods. They are not treated as a direct contradiction until the periods are normalized and confirmed."
                context = _comparison_context(left, right, target_category)
                if context == "mismatch":
                    mismatch_title = mismatch_title or "Award claims refer to different cycles or applicant categories"
                    mismatch_reason = mismatch_reason or "The sources describe different amounts, but their explicit cycle or applicant-category contexts differ. They are not treated as a contradiction."
                elif context == "unclear":
                    context_unclear = True
                else:
                    comparable = not context_unclear and currency_left == currency_right
                left_value, right_value = str(amount_left), str(amount_right)

            else:
                continue

            pair_ids = tuple(sorted((left.claim_id, right.claim_id)))
            if mismatch_title:
                finding_type = "comparison_context_mismatch"
                dedupe = (key, finding_type, "|".join(pair_ids))
                if dedupe not in pairs_seen:
                    pairs_seen.add(dedupe)
                    findings.append(_make_finding(
                        key, finding_type, "medium", mismatch_title,
                        mismatch_reason, [left, right],
                        "Confirm whether both passages apply to the same scholarship cycle, applicant category, currency and payment period before comparing them.",
                    ))
            elif comparable:
                finding_type = "potential_conflict"
                dedupe = (key, finding_type, "|".join(pair_ids))
                if dedupe not in pairs_seen:
                    pairs_seen.add(dedupe)
                    label = "Deadline" if key == "application_deadline" else "Award amount"
                    findings.append(_make_finding(
                        key, finding_type, "high", f"Potential {label.lower()} conflict",
                        f"Two sources provide different comparable {label.lower()} values ({left_value} and {right_value}) for the same declared cycle and applicant scope. Verify against the latest official scholarship notice.",
                        [left, right],
                        "Open both source passages and confirm the value in the latest official scholarship notification or provider portal.",
                    ))
            elif context_unclear:
                finding_type = "comparison_context_unclear"
                dedupe = (key, finding_type, "|".join(pair_ids))
                if dedupe not in pairs_seen:
                    pairs_seen.add(dedupe)
                    label = "deadline" if key == "application_deadline" else "award amount"
                    findings.append(_make_finding(
                        key, finding_type, "medium", f"Different {label} values; comparison context unclear",
                        f"The sources provide different {label} values, but the cycle, applicant category, date role, currency or payment period is not sufficiently established to call this a contradiction.",
                        [left, right],
                        "Check the application-cycle, applicant-category and value context in both original sources before treating the values as conflicting.",
                    ))

    return findings


def _build_cycle_findings(
    claims: list[VerifiedClaim], target_cycle: str | None
) -> tuple[list[IntelligenceFinding], dict[str, str]]:
    findings: list[IntelligenceFinding] = []
    per_requirement: dict[str, list[str]] = {}
    for claim in claims:
        if not target_cycle:
            per_requirement.setdefault(claim.requirement_key, []).append("cycle_unknown")
            continue
        relation = _cycle_relation(claim.application_cycle, target_cycle, claim.requirement_key)
        per_requirement.setdefault(claim.requirement_key, []).append(relation)
        if relation in {"earlier_cycle", "cycle_mismatch"}:
            cycle_text = claim.application_cycle or "unknown"
            ftype = "earlier_cycle" if relation == "earlier_cycle" else "cycle_mismatch"
            title = "Earlier-cycle information detected" if relation == "earlier_cycle" else "Information references a different application cycle"
            explanation = (
                f"This source claim explicitly refers to cycle {cycle_text}, while the audit targets {target_cycle}. "
                "The claim may not apply to the target cycle."
            )
            findings.append(_make_finding(
                claim.requirement_key, ftype, "high" if relation == "earlier_cycle" else "medium",
                title, explanation, [claim],
                f"Locate the official notice for {target_cycle} and confirm whether this requirement changed.",
            ))

    status_by_requirement: dict[str, str] = {}
    for key, relations in per_requirement.items():
        if "earlier_cycle" in relations:
            status = "earlier_cycle"
        elif "cycle_mismatch" in relations:
            status = "cycle_mismatch"
        elif relations and all(item == "target_cycle" for item in relations):
            status = "target_cycle"
        elif relations and all(item in {"target_cycle", "following_renewal_cycle"} for item in relations) and "following_renewal_cycle" in relations:
            status = "following_renewal_cycle"
        else:
            status = "cycle_unknown"
        status_by_requirement[key] = status
    return findings, status_by_requirement


def _build_subfield_assessments(
    requirement_key: str,
    matching: list[VerifiedClaim],
    selected_subfields: list[str],
    source_incomplete: bool,
    rejected_for_requirement: list[RejectedClaim],
) -> list[SubfieldAssessment]:
    output: list[SubfieldAssessment] = []
    for subfield in selected_subfields:
        field_claims = [claim for claim in matching if _norm(claim.subfield) == _norm(subfield)]
        if field_claims:
            coverage = "evidence_found"
            explanation = f"{len(field_claims)} accepted quotation(s) were mapped to this selected subfield. Evidence presence does not establish completeness."
        elif any(_norm(item.subfield) == _norm(subfield) for item in rejected_for_requirement if item.subfield):
            coverage = "unable_to_assess"
            explanation = "A candidate claim mapped to this subfield, but its source/page/quotation failed evidence validation. It was not counted as support."
        else:
            coverage = "not_identified_in_reviewed_material"
            explanation = "No accepted claim was mapped to this selected subfield in the successfully analyzed material."
            if source_incomplete:
                explanation += " One or more other selected sources or pages were not fully reviewed, so this potential gap is limited to the successfully analyzed material."
        output.append(SubfieldAssessment(subfield=subfield, coverage=coverage, claim_ids=[claim.claim_id for claim in field_claims], explanation=explanation))
    return output


def _build_verification_tasks(
    assessments: list[RequirementAssessment],
    sources: list[Any],
    findings: list[IntelligenceFinding],
    target_application_cycle: str | None,
) -> list[VerificationTask]:
    tasks: list[VerificationTask] = []
    for source in sources:
        if source.processing_status != "ready":
            tasks.append(VerificationTask(
                task_id=f"source-failed-{source.source_id}", priority="high", title=f"Resolve source review failure: {source.source_name}",
                reason=source.error_message or "This source could not be analyzed.",
                action="Check the URL or upload a readable, accessible copy, then rerun the audit.",
            ))
        elif source.pages_without_text > 0:
            tasks.append(VerificationTask(
                task_id=f"source-partial-{source.source_id}", priority="high", title=f"Review unreadable pages: {source.source_name}",
                reason=f"{source.pages_without_text} of {source.pages_reviewed} page(s) did not yield selectable text.",
                action="Provide a complete text-based source before relying on absence findings.",
            ))

    for assessment in assessments:
        key = assessment.requirement_key
        missing_subfields = [item for item in assessment.subfield_assessments if item.coverage != "evidence_found"]
        if assessment.coverage == "unable_to_assess":
            tasks.append(VerificationTask(
                task_id=f"assess-{key}", requirement_key=key, priority="high",
                title=f"Complete review of {assessment.requirement_name.lower()}", reason=assessment.explanation,
                action="Resolve unreadable sources or excluded evidence, then rerun the audit.",
            ))
        elif assessment.coverage == "not_identified_in_reviewed_material":
            priority = "high" if key in {"application_deadline", "required_documents", "eligibility"} else "medium"
            tasks.append(VerificationTask(
                task_id=f"gap-{key}", requirement_key=key, priority=priority,
                title=f"Verify {assessment.requirement_name.lower()}", reason=assessment.explanation,
                action=f"Find the current official scholarship notice or provider guidance that addresses {assessment.requirement_name.lower()}.",
            ))
        elif assessment.coverage == "partially_answered":
            missing_names = [item.subfield for item in missing_subfields if item.coverage == "not_identified_in_reviewed_material"]
            rejected_names = [item.subfield for item in missing_subfields if item.coverage == "unable_to_assess"]
            reason_parts = []
            if missing_names:
                reason_parts.append(f"No evidence was identified for: {', '.join(missing_names)}.")
            if rejected_names:
                reason_parts.append(f"Candidate evidence failed validation for: {', '.join(rejected_names)}.")
            tasks.append(VerificationTask(
                task_id=f"partial-{key}", requirement_key=key, priority="medium",
                title=f"Complete {assessment.requirement_name.lower()} coverage",
                reason=(" ".join(reason_parts) if reason_parts else assessment.explanation),
                action="Check the missing subfields in the official scholarship notification or provider guidance.",
            ))

        if target_application_cycle and assessment.freshness_status == "cycle_unknown" and assessment.claims:
            tasks.append(VerificationTask(
                task_id=f"cycle-unknown-{key}", requirement_key=key, priority="medium",
                title=f"Confirm cycle applicability for {assessment.requirement_name.lower()}",
                reason="The source claims do not establish an application cycle for this requirement.",
                action="Verify the information against the official notice for the target application cycle.",
            ))

    for finding in findings:
        priority = "high" if finding.severity == "high" else "medium"
        tasks.append(VerificationTask(
            task_id=f"verify-{finding.finding_id}", requirement_key=finding.requirement_key,
            priority=priority, title=finding.title, reason=finding.explanation,
            action=finding.recommended_action, related_finding_ids=[finding.finding_id],
        ))

    # Deterministic deduplication keeps retries/overlapping signals from flooding the report.
    unique: dict[str, VerificationTask] = {}
    for task in tasks:
        unique.setdefault(task.task_id, task)
    priority_rank = {"high": 0, "medium": 1, "low": 2}
    return sorted(unique.values(), key=lambda item: (priority_rank.get(item.priority, 9), item.title.casefold()))


def build_multi_source_report(
    extraction: GeminiExtraction,
    sources: list[Any],
    enabled_requirement_keys: list[str],
    source_review_models: list[Any],
    selected_subfields: dict[str, list[str]] | None = None,
    target_application_cycle: str | None = None,
    applicant_category: str | None = None,
) -> BuiltReport:
    """Validate evidence, assess selected subfields, compare compatible values and create actions."""
    source_map = {source.source_id: source for source in sources}
    enabled = set(enabled_requirement_keys)
    requirement_map = {item["key"]: item for item in REQUIREMENTS}
    verified: list[VerifiedClaim] = []
    rejected: list[RejectedClaim] = []
    seen: set[tuple[str, str, int, str]] = set()

    for index, candidate in enumerate(extraction.claims[:40], start=1):
        if candidate.requirement_key not in enabled:
            rejected.append(RejectedClaim(requirement_key=candidate.requirement_key, page_number=candidate.page_number, reason="The claim belongs to a requirement that the user excluded from this audit.", subfield=_resolve_candidate_subfield(candidate), source_id=candidate.source_id))
            continue
        source = source_map.get(candidate.source_id)
        if source is None:
            rejected.append(RejectedClaim(requirement_key=candidate.requirement_key, page_number=candidate.page_number, reason="The model referenced a source ID that was not part of this audit.", subfield=_resolve_candidate_subfield(candidate), source_id=candidate.source_id))
            continue
        page_map = {page_number: text for page_number, text in source.page_texts}
        page_text = page_map.get(candidate.page_number)
        if page_text is None:
            rejected.append(RejectedClaim(requirement_key=candidate.requirement_key, page_number=candidate.page_number, reason="The cited page was not successfully extracted from the referenced source.", subfield=_resolve_candidate_subfield(candidate), source_id=candidate.source_id))
            continue
        validation = validate_quote_on_page(candidate.evidence_quote, page_text)
        if validation is None:
            rejected.append(RejectedClaim(requirement_key=candidate.requirement_key, page_number=candidate.page_number, reason="The supporting quotation could not be found on the cited page of the referenced source.", subfield=_resolve_candidate_subfield(candidate), source_id=candidate.source_id))
            continue
        if not candidate.claim_text.strip():
            rejected.append(RejectedClaim(requirement_key=candidate.requirement_key, page_number=candidate.page_number, reason="The extracted claim text was empty.", subfield=_resolve_candidate_subfield(candidate), source_id=candidate.source_id))
            continue
        dedupe_key = (candidate.requirement_key, candidate.source_id, candidate.page_number, _collapse_whitespace(candidate.evidence_quote))
        if dedupe_key in seen:
            continue
        seen.add(dedupe_key)
        resolved_subfield = _resolve_candidate_subfield(candidate)
        verified.append(VerifiedClaim(
            claim_id=f"claim-{index}", requirement_key=candidate.requirement_key,
            requirement_name=requirement_map[candidate.requirement_key]["name"], source_name=source.source_name,
            subfield=resolved_subfield, claim_text=candidate.claim_text, page_number=candidate.page_number,
            quotation=candidate.evidence_quote, validation_status=validation, value_type=candidate.value_type,
            value=candidate.value, currency=candidate.currency, unit_or_period=candidate.unit_or_period,
            application_cycle=candidate.application_cycle, applicant_category=candidate.applicant_category,
            date_role=candidate.date_role, source_id=source.source_id, source_url=source.source_url,
        ))

    source_incomplete = any(item.processing_status != "ready" or item.pages_without_text > 0 for item in source_review_models)
    selected_subfields = selected_subfields or {}
    assessments: list[RequirementAssessment] = []
    for requirement in REQUIREMENTS:
        key = requirement["key"]
        if key not in enabled:
            continue
        matching = [claim for claim in verified if claim.requirement_key == key]
        rejected_for_key = [item for item in rejected if item.requirement_key == key]
        configured_subfields = selected_subfields.get(key, [])
        subfield_assessments = _build_subfield_assessments(key, matching, configured_subfields, source_incomplete, rejected_for_key)
        found_subfields = sum(item.coverage == "evidence_found" for item in subfield_assessments)

        if configured_subfields and found_subfields == len(configured_subfields) and configured_subfields:
            coverage = "evidence_found"
            explanation = f"Accepted evidence was mapped to all {len(configured_subfields)} selected subfield(s). This does not certify that the source or requirement is complete."
        elif configured_subfields and found_subfields > 0:
            coverage = "partially_answered"
            explanation = f"Evidence was mapped to {found_subfields} of {len(configured_subfields)} selected subfield(s). Uncovered subfields remain unresolved."
        elif matching:
            coverage = "partially_answered" if configured_subfields else "evidence_found"
            explanation = "Evidence was found for this requirement, but it could not be mapped to the selected subfields. Review the claim classifications before treating subfield coverage as complete." if configured_subfields else f"{len(matching)} supporting claim(s) were validated. Subfield-level completeness was not selected for this requirement."
        elif rejected_for_key:
            coverage = "unable_to_assess"
            explanation = "Candidate evidence for this requirement failed validation. No supporting claim was counted as evidence."
        else:
            coverage = "not_identified_in_reviewed_material"
            explanation = "No supporting claim was identified in the successfully extracted and analyzed selected sources. This is a potential information gap, not proof that the requirement does not exist."
            if source_incomplete:
                explanation += " This finding is limited to the successfully analyzed material because one or more selected sources or pages were not fully reviewed."

        signals: list[str] = []
        if coverage == "partially_answered":
            signals.append("Partial coverage")
        elif coverage == "not_identified_in_reviewed_material":
            signals.append("Potential gap")
        elif coverage == "unable_to_assess":
            signals.append("Unable to assess")
        assessments.append(RequirementAssessment(
            requirement_key=key, requirement_name=requirement["name"], coverage=coverage,
            explanation=explanation, claims=matching, subfield_assessments=subfield_assessments,
            signals=signals,
        ))

    findings = _detect_value_comparisons(verified, target_application_cycle, applicant_category)
    cycle_findings, freshness_by_requirement = _build_cycle_findings(verified, target_application_cycle)
    findings.extend(cycle_findings)

    findings_by_requirement: dict[str, list[IntelligenceFinding]] = {}
    for finding in findings:
        findings_by_requirement.setdefault(finding.requirement_key, []).append(finding)

    for assessment in assessments:
        relevant = findings_by_requirement.get(assessment.requirement_key, [])
        types = {finding.finding_type for finding in relevant}
        if "potential_conflict" in types:
            assessment.conflict_status = "potential_conflict"
            assessment.signals.append("Potential conflict")
        elif "comparison_context_unclear" in types:
            assessment.conflict_status = "context_unclear"
            assessment.signals.append("Comparison context unclear")
        elif "comparison_context_mismatch" in types:
            assessment.conflict_status = "context_mismatch"
            assessment.signals.append("Different context; not directly comparable")
        assessment.freshness_status = freshness_by_requirement.get(assessment.requirement_key, "cycle_unknown")
        if assessment.freshness_status == "earlier_cycle":
            assessment.signals.append("Earlier-cycle information")
        elif assessment.freshness_status == "cycle_mismatch":
            assessment.signals.append("Different application cycle")
        elif assessment.freshness_status == "following_renewal_cycle":
            assessment.signals.append("Subsequent renewal cycle")
        elif target_application_cycle and assessment.claims and assessment.freshness_status == "cycle_unknown":
            assessment.signals.append("Cycle not established")
        if not assessment.subfield_assessments and selected_subfields.get(assessment.requirement_key) == []:
            assessment.signals.append("Subfield completeness not assessed")
        assessment.signals = list(dict.fromkeys(assessment.signals))

    verification_tasks = _build_verification_tasks(
        assessments, source_review_models, findings, target_application_cycle
    )
    return BuiltReport(
        claims=verified, requirements=assessments, rejected_claims=rejected,
        findings=findings, verification_tasks=verification_tasks,
    )
