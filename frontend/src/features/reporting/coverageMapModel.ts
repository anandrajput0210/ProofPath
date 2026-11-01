import type { AuditResult, VerifiedClaim } from '../../App';

export type SourceCoverageState = 'evidence' | 'no-evidence' | 'unable' | 'incomplete';
export type SourceCoverageSignal =
  | 'Partial coverage'
  | 'Review incomplete'
  | 'Review status unavailable'
  | 'Earlier-cycle evidence'
  | 'Different cycle'
  | 'Cycle unclear'
  | 'Potential conflict';

export interface CoverageSource {
  sourceId: string;
  title: string;
  sourceType: string;
  sourceUrl: string | null;
  processingStatus: string | null;
  reviewCompleteness: string | null;
  pagesWithoutText: number | null;
  metadataAvailable: boolean;
}

export interface CoverageCell {
  sourceId: string;
  requirementKey: string;
  state: SourceCoverageState;
  stateLabel: string;
  claims: VerifiedClaim[];
  signals: SourceCoverageSignal[];
  explanation: string;
  canInspect: boolean;
}

export interface CoverageRow {
  requirementKey: string;
  requirementName: string;
  cells: CoverageCell[];
}

export type SourceCoverageMapModel =
  | { status: 'ready'; sources: CoverageSource[]; rows: CoverageRow[]; metadataNotice: string | null }
  | { status: 'unavailable'; reason: string };

const VALIDATED_STATUSES = new Set(['exact_match', 'normalized_match']);

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function isValidatedClaim(claim: VerifiedClaim): boolean {
  return Boolean(
    claim &&
    typeof claim.claim_id === 'string' &&
    claim.claim_id.length > 0 &&
    typeof claim.source_id === 'string' &&
    claim.source_id.length > 0 &&
    typeof claim.requirement_key === 'string' &&
    VALIDATED_STATUSES.has(claim.validation_status),
  );
}

function sourceTypeLabel(value: unknown): string {
  if (value === 'pdf') return 'PDF';
  if (value === 'url') return 'Webpage';
  return 'Source type unavailable';
}

function normalizeSource(source: unknown): CoverageSource | null {
  if (!isRecord(source) || typeof source.source_id !== 'string' || !source.source_id.trim()) return null;
  const processingStatus = typeof source.processing_status === 'string' ? source.processing_status : null;
  const reviewCompleteness = typeof source.review_completeness === 'string' ? source.review_completeness : null;
  const pagesWithoutText = Number.isInteger(source.pages_without_text) ? Number(source.pages_without_text) : null;
  const sourceName = typeof source.source_name === 'string' && source.source_name.trim()
    ? source.source_name.trim()
    : 'Source details unavailable';
  return {
    sourceId: source.source_id,
    title: sourceName,
    sourceType: sourceTypeLabel(source.source_type),
    sourceUrl: typeof source.source_url === 'string' ? source.source_url : null,
    processingStatus,
    reviewCompleteness,
    pagesWithoutText,
    metadataAvailable: processingStatus !== null && reviewCompleteness !== null,
  };
}

function fallbackSourceFromClaim(claim: VerifiedClaim): CoverageSource {
  return {
    sourceId: claim.source_id,
    title: typeof claim.source_name === 'string' && claim.source_name.trim() ? claim.source_name : 'Source details unavailable',
    sourceType: 'Source details unavailable',
    sourceUrl: claim.source_url || null,
    processingStatus: null,
    reviewCompleteness: null,
    pagesWithoutText: null,
    metadataAvailable: false,
  };
}

function linkedClaimIds(report: AuditResult, findingTypes: string[]): Set<string> {
  const ids = new Set<string>();
  const claimsById = new Map<string, VerifiedClaim>(
    (Array.isArray(report.claims) ? report.claims : []).map((claim) => [claim.claim_id, claim] as const),
  );
  for (const finding of Array.isArray(report.findings) ? report.findings : []) {
    if (!findingTypes.includes(finding.finding_type)) continue;
    for (const id of Array.isArray(finding.claim_ids) ? finding.claim_ids : []) {
      const claim = claimsById.get(id);
      if (claim && claim.requirement_key === finding.requirement_key) ids.add(id);
    }
  }
  return ids;
}

function reviewState(source: CoverageSource): 'complete' | 'partial' | 'failed' | 'unknown' {
  if (source.processingStatus === 'failed') return 'failed';
  if (source.processingStatus !== 'ready') return 'unknown';
  if (source.reviewCompleteness === 'partial' || (source.pagesWithoutText !== null && source.pagesWithoutText > 0)) return 'partial';
  if (source.reviewCompleteness === 'complete') return 'complete';
  return 'unknown';
}

function cellSignals(
  source: CoverageSource,
  requirementClaims: VerifiedClaim[],
  requirementAssessment: AuditResult['requirements'][number],
  claimFindingSets: { conflict: Set<string>; earlierCycle: Set<string>; differentCycle: Set<string> },
  review: 'complete' | 'partial' | 'failed' | 'unknown',
  runAnalysisCompleted: boolean,
): SourceCoverageSignal[] {
  const signals: SourceCoverageSignal[] = [];
  const selectedSubfields = Array.isArray(requirementAssessment.subfield_assessments)
    ? requirementAssessment.subfield_assessments.map((item) => item.subfield).filter((item): item is string => typeof item === 'string' && item.length > 0)
    : [];
  const claimSubfields = requirementClaims.map((claim) => claim.subfield?.trim() || null);
  const allClaimsMappedToSubfields = claimSubfields.length > 0 && claimSubfields.every((subfield) => Boolean(subfield && selectedSubfields.includes(subfield)));
  const representedSubfields = new Set(claimSubfields.filter((subfield): subfield is string => Boolean(subfield)));

  // Partial coverage is shown only when this source's own accepted claims map to a strict subset
  // of the selected subfields, and this source was completely processed.
  if (
    review === 'complete' &&
    requirementClaims.length > 0 &&
    selectedSubfields.length > 1 &&
    allClaimsMappedToSubfields &&
    representedSubfields.size > 0 &&
    representedSubfields.size < new Set(selectedSubfields).size
  ) {
    signals.push('Partial coverage');
  }
  if (review === 'partial' || review === 'failed') signals.push('Review incomplete');
  else if (review === 'unknown' || !source.metadataAvailable || !runAnalysisCompleted) signals.push('Review status unavailable');

  if (requirementClaims.some((claim) => claimFindingSets.earlierCycle.has(claim.claim_id))) {
    signals.push('Earlier-cycle evidence');
  }
  if (requirementClaims.some((claim) => claimFindingSets.differentCycle.has(claim.claim_id))) {
    signals.push('Different cycle');
  }
  if (requirementClaims.some((claim) => claimFindingSets.conflict.has(claim.claim_id))) {
    signals.push('Potential conflict');
  }
  if (requirementClaims.some((claim) => !claim.application_cycle || !String(claim.application_cycle).trim())) {
    signals.push('Cycle unclear');
  }
  return [...new Set(signals)];
}

function buildCell(
  source: CoverageSource,
  requirement: AuditResult['requirements'][number],
  acceptedClaims: VerifiedClaim[],
  claimFindingSets: { conflict: Set<string>; earlierCycle: Set<string>; differentCycle: Set<string> },
  runAnalysisCompleted: boolean,
): CoverageCell {
  const claims = acceptedClaims.filter(
    (claim) => claim.source_id === source.sourceId && claim.requirement_key === requirement.requirement_key,
  );
  const review = reviewState(source);
  const signals = cellSignals(source, claims, requirement, claimFindingSets, review, runAnalysisCompleted);

  if (claims.length > 0) {
    const incompleteReason = review === 'partial' || review === 'failed'
      ? 'Validated evidence is available, but this source was not fully processed. Findings are limited to the material that was successfully analyzed.'
      : review === 'unknown'
        ? 'Validated evidence is available, but this historical report does not contain enough source-processing metadata to establish whether the source was fully reviewed.'
        : '';
    return {
      sourceId: source.sourceId,
      requirementKey: requirement.requirement_key,
      state: 'evidence',
      stateLabel: 'Evidence identified',
      claims,
      signals,
      explanation: incompleteReason || 'One or more accepted claims for this requirement have quotations matched to this source.',
      canInspect: true,
    };
  }

  if (review === 'complete' && runAnalysisCompleted) {
    return {
      sourceId: source.sourceId,
      requirementKey: requirement.requirement_key,
      state: 'no-evidence',
      stateLabel: 'No validated evidence identified',
      claims: [],
      signals,
      explanation: 'No accepted, quotation-validated claim for this requirement was identified in this successfully analyzed source. This is not proof that the information does not exist.',
      canInspect: false,
    };
  }

  if (review === 'partial') {
    return {
      sourceId: source.sourceId,
      requirementKey: requirement.requirement_key,
      state: 'incomplete',
      stateLabel: 'Review incomplete',
      claims: [],
      signals,
      explanation: 'Only part of this source was successfully processed. No conclusion can be drawn about material that was not reviewed.',
      canInspect: false,
    };
  }

  return {
    sourceId: source.sourceId,
    requirementKey: requirement.requirement_key,
    state: 'unable',
    stateLabel: 'Unable to assess',
    claims: [],
    signals,
    explanation: review === 'failed'
      ? 'This source could not be analyzed in the selected run. No conclusion can be drawn from this source.'
      : !runAnalysisCompleted
        ? 'This report does not establish that the relevant analysis completed successfully for this source. No absence-of-evidence conclusion is made.'
        : 'This historical report does not establish that this source was successfully analyzed. No absence-of-evidence conclusion is made.',
    canInspect: false,
  };
}

/**
 * Derive a source-by-requirement map exclusively from a single run's report snapshot.
 * It never reads the project's current checklist or live source list.
 */
export function buildSourceCoverageMap(report: AuditResult): SourceCoverageMapModel {
  const runAnalysisCompleted = report?.analysis_status === 'completed';
  const allRequirements = Array.isArray(report?.requirements) ? report.requirements : [];
  const enabledKeys = Array.isArray(report?.enabled_requirement_keys)
    ? new Set(report.enabled_requirement_keys)
    : null;
  const requirements = allRequirements.filter((item) => item && typeof item.requirement_key === 'string' && (!enabledKeys || enabledKeys.has(item.requirement_key)));
  if (requirements.length === 0) {
    return { status: 'unavailable', reason: 'This report does not contain any enabled requirement assessments to map.' };
  }

  const validClaims = (Array.isArray(report.claims) ? report.claims : []).filter(isValidatedClaim);
  const sourcesById = new Map<string, CoverageSource>();
  let missingSourceIds = 0;
  for (const rawSource of Array.isArray(report.sources) ? report.sources : []) {
    const normalized = normalizeSource(rawSource);
    if (!normalized) {
      missingSourceIds += 1;
      continue;
    }
    if (!sourcesById.has(normalized.sourceId)) sourcesById.set(normalized.sourceId, normalized);
  }

  // Legacy or partially deleted source metadata can be reconstructed only from stable IDs
  // already present on this run's accepted/rejected claim references—not from source titles.
  const referencedIds = new Set<string>();
  for (const claim of validClaims) referencedIds.add(claim.source_id);
  for (const rejected of Array.isArray(report.rejected_claims) ? report.rejected_claims : []) {
    if (typeof rejected.source_id === 'string' && rejected.source_id) referencedIds.add(rejected.source_id);
  }
  for (const claim of validClaims) {
    if (!sourcesById.has(claim.source_id)) sourcesById.set(claim.source_id, fallbackSourceFromClaim(claim));
  }
  for (const sourceId of referencedIds) {
    if (!sourcesById.has(sourceId)) {
      sourcesById.set(sourceId, {
        sourceId,
        title: 'Source details unavailable',
        sourceType: 'Source details unavailable',
        sourceUrl: null,
        processingStatus: null,
        reviewCompleteness: null,
        pagesWithoutText: null,
        metadataAvailable: false,
      });
    }
  }

  const sources = [...sourcesById.values()];
  if (sources.length === 0) {
    return {
      status: 'unavailable',
      reason: missingSourceIds > 0
        ? 'This historical report does not contain stable source IDs. The report remains available, but source-to-requirement relationships cannot be safely reconstructed.'
        : 'This report does not contain source references needed to build the coverage map.',
    };
  }

  const claimFindingSets = {
    conflict: linkedClaimIds(report, ['potential_conflict']),
    earlierCycle: linkedClaimIds(report, ['earlier_cycle']),
    differentCycle: linkedClaimIds(report, ['cycle_mismatch']),
  };
  const rows: CoverageRow[] = requirements.map((requirement) => ({
    requirementKey: requirement.requirement_key,
    requirementName: requirement.requirement_name || requirement.requirement_key,
    cells: sources.map((source) => buildCell(source, requirement, validClaims, claimFindingSets, runAnalysisCompleted)),
  }));

  return {
    status: 'ready',
    sources,
    rows,
    metadataNotice: missingSourceIds > 0
      ? 'One or more source records lacked stable IDs. Claim-referenced source IDs may appear with limited metadata; unidentified source records cannot be mapped safely.'
      : null,
  };
}
