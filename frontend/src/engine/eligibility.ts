import type {
  ActionItem,
  Application,
  ApplicationStage,
  DocumentRecord,
  EligibilityAssessment,
  RequirementResult,
  Scholarship,
  ScholarshipRequirement,
  RequirementScalar,
  StudentProfile,
} from '../types/grantly';
import { normalizeRequirementValue } from './normalization.js';

const validOperators = new Set([
  'equals',
  'not_equals',
  'greater_than',
  'less_than',
  'greater_than_or_equal',
  'less_than_or_equal',
  'one_of',
  'exists',
]);

function profileValue(profile: StudentProfile, field: string): unknown {
  if (Object.prototype.hasOwnProperty.call(profile, field)) {
    return profile[field as keyof StudentProfile];
  }
  return profile.attributes[field];
}

function isMissing(value: unknown): boolean {
  return value === undefined || value === null || value === '';
}

function expectedValueIsMissing(value: ScholarshipRequirement['expectedValue']): boolean {
  return value === undefined || value === null || value === '';
}

function isRequirementScalar(value: unknown): value is RequirementScalar {
  return typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean';
}

function comparableNumber(value: unknown): number | undefined {
  if (typeof value === 'number' && Number.isFinite(value)) return value;
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value);
    if (Number.isFinite(parsed)) return parsed;
  }
  return undefined;
}

function formatExpected(requirement: ScholarshipRequirement): string {
  const value = requirement.expectedValue;
  if (Array.isArray(value)) return value.map(String).join(', ');
  if (typeof value === 'number' && requirement.expectedCurrency === 'INR') {
    return `₹${value.toLocaleString('en-IN')}`;
  }
  return value === undefined ? 'a value' : String(value);
}

function unresolved(requirement: ScholarshipRequirement, explanation: string): RequirementResult {
  return {
    requirementId: requirement.id || 'invalid-requirement',
    label: requirement.label || 'Unresolved requirement',
    status: 'unresolved',
    explanation,
    nextAction: 'Review the source-backed requirement before relying on this result.',
    evidence: requirement.sourceEvidence,
  };
}

export function formatRequirementStatus(status: string): string {
  const labels: Record<string, string> = {
    matched: 'Matched',
    not_matched: 'Not matched',
    needs_verification: 'Needs verification',
    needs_review: 'Needs review',
    document_missing: 'Document missing',
    unresolved: 'Unresolved',
    compiled: 'Active · compiled',
    disabled: 'Disabled',
    superseded: 'Superseded',
  };
  return labels[status] ?? status.replaceAll('_', ' ');
}

function evaluateRequirement(
  profile: StudentProfile,
  requirement: ScholarshipRequirement,
  documents: DocumentRecord[],
): RequirementResult {
  if (!requirement.id || !requirement.label || !requirement.field || !validOperators.has(requirement.operator)) {
    return unresolved(requirement, 'This requirement is incomplete or uses an unsupported operator, so it cannot be evaluated.');
  }
  if (requirement.enabled === false || requirement.compilationStatus === 'disabled') {
    return unresolved(requirement, 'This requirement is disabled and is not included in the eligibility decision.');
  }
  if (requirement.compilationStatus === 'needs_review') {
    return {
      requirementId: requirement.id,
      label: requirement.label,
      status: 'needs_review',
      explanation: requirement.verificationNote ??
        'This source-derived requirement needs human review and is not used to determine eligibility.',
      nextAction: 'Review the source quotation and extracted value before using this condition.',
      evidence: requirement.sourceEvidence,
    };
  }
  if (requirement.compilationStatus === 'superseded') {
    return unresolved(requirement, 'This requirement has been superseded and is not used to determine eligibility.');
  }
  if (requirement.sourceEvidence && !['exact_match', 'normalized_match'].includes(requirement.sourceEvidence.validationStatus)) {
    return unresolved(requirement, 'The attached source evidence is not verified and cannot support an eligibility decision.');
  }
  if (requirement.field === '__document__') {
    if (!requirement.requiredDocumentId) {
      return unresolved(requirement, 'The document requirement has no structured document identifier.');
    }
    const document = documents.find((item) => item.id === requirement.requiredDocumentId);
    if (!document || document.status === 'missing') {
      return {
        requirementId: requirement.id,
        label: requirement.label,
        status: 'document_missing',
        explanation: 'The required supporting document is not marked as available.',
        nextAction: `Prepare ${document?.label.toLowerCase() ?? requirement.label.toLowerCase()}.`,
        evidence: requirement.sourceEvidence,
      };
    }
    if (document.status === 'uploaded') {
      return {
        requirementId: requirement.id,
        label: requirement.label,
        status: 'needs_verification',
        explanation: `${document.label} is marked as uploaded but has not been verified.`,
        nextAction: `Verify ${document.label.toLowerCase()}.`,
        evidence: requirement.sourceEvidence,
      };
    }
    return {
      requirementId: requirement.id,
      label: requirement.label,
      status: 'matched',
      explanation: 'The required document is marked as verified.',
      evidence: requirement.sourceEvidence,
    };
  }

  const value = profileValue(profile, requirement.field);
  if (isMissing(value)) {
    return {
      requirementId: requirement.id,
      label: requirement.label,
      status: 'needs_verification',
      explanation: `Your ${requirement.field} is not in your profile, so this condition cannot be assessed yet.`,
      nextAction: requirement.failureAction ?? `Add ${requirement.field} to your student profile.`,
      evidence: requirement.sourceEvidence,
    };
  }
  if (requirement.operator !== 'exists' && expectedValueIsMissing(requirement.expectedValue)) {
    return unresolved(requirement, 'The requirement has no expected value and cannot be evaluated safely.');
  }

  if (requirement.field === 'gpa' && requirement.operator !== 'exists') {
    if (!profile.gpaScale || !requirement.expectedValueScale) {
      return unresolved(requirement, 'The academic score scales are missing, so these values cannot be compared safely.');
    }
    if (profile.gpaScale.trim().toLowerCase() !== requirement.expectedValueScale.trim().toLowerCase()) {
      return unresolved(requirement, 'The academic score scales differ, so no conversion has been assumed.');
    }
  }
  if (requirement.field === 'familyIncome' && requirement.operator !== 'exists') {
    if (!profile.incomePeriod || !requirement.expectedPeriod || profile.incomePeriod !== requirement.expectedPeriod) {
      return unresolved(requirement, 'The income period is missing or differs from the stated requirement, so these values cannot be compared.');
    }
    if (!profile.incomeCurrency || !requirement.expectedCurrency ||
      profile.incomeCurrency.toUpperCase() !== requirement.expectedCurrency.toUpperCase()) {
      return unresolved(requirement, 'The income currency is missing or differs from the stated requirement.');
    }
  }
  if (requirement.field === 'age' && requirement.operator !== 'exists') {
    if (!requirement.expectedAsOfDate || !profile.ageAsOfDate || requirement.expectedAsOfDate !== profile.ageAsOfDate) {
      return unresolved(requirement, 'The applicant age and source requirement do not share the same explicit as-of date.');
    }
  }

  let matches: boolean;
  const expected = requirement.expectedValue;
  switch (requirement.operator) {
    case 'exists':
      matches = !isMissing(value);
      break;
    case 'equals':
      if (!isRequirementScalar(value) || !isRequirementScalar(expected)) {
        return unresolved(requirement, 'The requirement values are not valid comparable values.');
      }
      matches = normalizeRequirementValue(requirement.field, value) ===
        normalizeRequirementValue(requirement.field, expected);
      break;
    case 'not_equals':
      if (!isRequirementScalar(value) || !isRequirementScalar(expected)) {
        return unresolved(requirement, 'The requirement values are not valid comparable values.');
      }
      matches = normalizeRequirementValue(requirement.field, value) !==
        normalizeRequirementValue(requirement.field, expected);
      break;
    case 'one_of':
      if (!isRequirementScalar(value) || !Array.isArray(expected) || !expected.every(isRequirementScalar)) {
        return unresolved(requirement, 'The requirement values are not valid comparable values.');
      }
      matches = expected.some((candidate) =>
        normalizeRequirementValue(requirement.field, candidate) ===
        normalizeRequirementValue(requirement.field, value));
      break;
    case 'greater_than':
    case 'less_than':
    case 'greater_than_or_equal':
    case 'less_than_or_equal': {
      const actualNumber = comparableNumber(value);
      const expectedNumber = comparableNumber(expected);
      if (actualNumber === undefined || expectedNumber === undefined) {
        return unresolved(requirement, 'The requirement values are not valid comparable numbers.');
      }
      if (requirement.operator === 'greater_than') matches = actualNumber > expectedNumber;
      else if (requirement.operator === 'less_than') matches = actualNumber < expectedNumber;
      else if (requirement.operator === 'greater_than_or_equal') matches = actualNumber >= expectedNumber;
      else matches = actualNumber <= expectedNumber;
      break;
    }
  }

  if (!matches) {
    return {
      requirementId: requirement.id,
      label: requirement.label,
      status: 'not_matched',
      explanation: `Your recorded ${requirement.field} value (${String(value)}) does not meet the stated condition (${formatExpected(requirement)}).`,
      nextAction: requirement.failureAction ?? 'Review this condition against the official scholarship rules.',
      evidence: requirement.sourceEvidence,
    };
  }

  if (requirement.requiredDocumentId) {
    const document = documents.find((item) => item.id === requirement.requiredDocumentId);
    if (!document || document.status === 'missing') {
      return {
        requirementId: requirement.id,
        label: requirement.label,
        status: 'document_missing',
        explanation: 'Your profile meets the associated condition, but the supporting document is not marked as available.',
        nextAction: `Prepare ${document?.label.toLowerCase() ?? 'the required document'}.`,
        evidence: requirement.sourceEvidence,
      };
    }
    if (document.status === 'uploaded') {
      return {
        requirementId: requirement.id,
        label: requirement.label,
        status: 'needs_verification',
        explanation: `${document.label} is marked as uploaded but has not been verified.`,
        nextAction: `Verify ${document.label.toLowerCase()}.`,
        evidence: requirement.sourceEvidence,
      };
    }
  }

  return {
    requirementId: requirement.id,
    label: requirement.label,
    status: 'matched',
    explanation: 'Your recorded information satisfies this condition.',
    evidence: requirement.sourceEvidence,
  };
}

export function evaluateEligibility(
  profile: StudentProfile,
  scholarship: Scholarship,
  documents: DocumentRecord[],
): EligibilityAssessment {
  const results = scholarship.requirements.map((requirement) => evaluateRequirement(profile, requirement, documents));
  const blockers = results.filter((result) => result.status !== 'matched');
  const scoredResults = results.filter((result) => {
    const requirement = scholarship.requirements.find((item) => item.id === result.requirementId);
    return result.status !== 'needs_review' &&
      requirement?.enabled !== false &&
      !['needs_review', 'disabled', 'superseded'].includes(requirement?.compilationStatus ?? '');
  });
  const decisionStatus = results.length === 0
    ? 'insufficient_information'
    : results.some((result) => result.status === 'not_matched')
      ? 'not_eligible'
      : blockers.length
        ? 'insufficient_information'
        : 'eligible';

  return {
    scholarshipId: scholarship.id,
    results,
    blockers,
    canApply: decisionStatus === 'eligible',
    readinessScore: scoredResults.length === 0
      ? null
      : Math.round((scoredResults.filter((result) => result.status === 'matched').length / scoredResults.length) * 100),
    decisionStatus,
  };
}

function daysRemaining(deadline: string | null, now: Date): number | null {
  if (!deadline || !isDeadlineOpenForApplication(deadline, now)) return null;
  const [year, month, day] = deadline.split('-').map(Number);
  const deadlineTime = Date.UTC(year, month - 1, day);
  const todayTime = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return Math.round((deadlineTime - todayTime) / 86400000);
}

export function generateNextActions(
  assessment: EligibilityAssessment,
  scholarship: Scholarship,
  application?: Application,
  now: Date = new Date(),
): ActionItem[] {
  const actions: ActionItem[] = [];
  const daysUntilDeadline = daysRemaining(scholarship.deadline, now);
  const submitted = application && ['applied', 'under_review', 'completed'].includes(application.stage);

  if (!submitted && daysUntilDeadline !== null) {
    for (const result of assessment.results) {
      if (!['needs_verification', 'document_missing', 'unresolved', 'needs_review'].includes(result.status)) continue;
      const requirement = scholarship.requirements.find((item) => item.id === result.requirementId);
      const isUnresolved = result.status === 'unresolved' || result.status === 'needs_review';
      actions.push({
        id: `${assessment.scholarshipId}-${result.requirementId}-action`,
        priority: daysUntilDeadline <= 3 ? 'high' : daysUntilDeadline <= 14 ? 'medium' : 'low',
        title: result.nextAction ?? (isUnresolved ? 'Review this requirement' : 'Verify your information'),
        description: `${result.explanation} · ${scholarship.title}`,
        scholarshipId: scholarship.id,
        actionType: isUnresolved ? 'review_requirement' : requirement?.requiredDocumentId ? 'upload_document' : 'verify_profile',
      });
    }
  }

  if (!submitted && daysUntilDeadline !== null && daysUntilDeadline <= 14) {
    actions.push({
      id: `${scholarship.id}-deadline-action`,
      priority: daysUntilDeadline <= 3 ? 'high' : 'medium',
      title: daysUntilDeadline === 0 ? 'Review today’s deadline' : daysUntilDeadline === 1 ? 'Review tomorrow’s deadline' : `Review deadline in ${daysUntilDeadline} days`,
      description: `${scholarship.title} · Due ${new Date(`${scholarship.deadline}T12:00:00`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}`,
      scholarshipId: scholarship.id,
      actionType: 'review_deadline',
    });
  }
  return actions;
}

export function isDeadlineOpenForApplication(deadline: string | null, now: Date = new Date()): boolean {
  if (!deadline) return false;
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(deadline);
  if (!match) return false;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const deadlineTime = Date.UTC(year, month - 1, day);
  const parsed = new Date(deadlineTime);
  if (parsed.getUTCFullYear() !== year || parsed.getUTCMonth() !== month - 1 || parsed.getUTCDate() !== day) return false;
  const todayTime = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  return deadlineTime >= todayTime;
}

export type ApplicationStageValidation = { allowed: true } | { allowed: false; reason: string };

export function validateApplicationStageChange(
  application: Application,
  nextStage: ApplicationStage,
  assessment: EligibilityAssessment,
  now: Date = new Date(),
): ApplicationStageValidation {
  if (nextStage === application.stage) return { allowed: true };
  const submittedStages: ApplicationStage[] = ['applied', 'under_review', 'completed'];
  if (submittedStages.includes(application.stage) && submittedStages.includes(nextStage)) return { allowed: true };
  if (submittedStages.includes(application.stage)) {
    return { allowed: false, reason: 'This application has already been submitted. Keep it in the submitted or outcome stages rather than reopening preparation.' };
  }
  if (nextStage === 'under_review' && application.stage !== 'applied') {
    return { allowed: false, reason: 'Mark the application as applied before moving it into review.' };
  }
  if (nextStage === 'completed') {
    return { allowed: false, reason: 'Only a submitted application can be marked completed.' };
  }
  if (nextStage !== 'ready' && nextStage !== 'applied') return { allowed: true };
  if (!isDeadlineOpenForApplication(application.deadline, now)) {
    return { allowed: false, reason: 'This scholarship deadline has passed or is unavailable. You cannot mark a new submission as ready or applied.' };
  }
  if (!assessment.canApply || assessment.decisionStatus !== 'eligible') {
    return { allowed: false, reason: 'Resolve the outstanding eligibility requirements and insufficient-information items before marking this application ready.' };
  }
  if (!application.checklist.length || !application.checklist.every((item) => item.completed)) {
    return { allowed: false, reason: 'Complete the preparation checklist before marking this application ready.' };
  }
  return { allowed: true };
}

export function reconcileApplicationStage(
  application: Application,
  assessment: EligibilityAssessment,
  now: Date = new Date(),
): Application {
  if (['applied', 'under_review', 'completed'].includes(application.stage)) return application;
  const checklistComplete = application.checklist.length > 0 && application.checklist.every((item) => item.completed);
  const requirementsReady = assessment.canApply && assessment.decisionStatus === 'eligible' && checklistComplete;
  if (application.stage === 'ready' && !requirementsReady) return { ...application, stage: 'preparing' };
  if ((application.stage === 'saved' || application.stage === 'preparing') &&
    requirementsReady && isDeadlineOpenForApplication(application.deadline, now)) {
    return { ...application, stage: 'ready' };
  }
  return application;
}

export function calculateApplicationReadiness(
  _assessment: EligibilityAssessment,
  checklist: Application['checklist'],
): number {
  return checklist.length
    ? Math.round((checklist.filter((item) => item.completed).length / checklist.length) * 100)
    : 0;
}
