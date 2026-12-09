import type { EligibilityAssessment, Scholarship, StudentProfile } from '../types/grantly';
import { isDeadlineOpenForApplication } from './eligibility.js';

export type DeadlineUrgency = 'high' | 'medium' | 'low' | 'closed' | 'none';

export type DeadlineInfo = {
  daysUntilDeadline: number | null;
  label: string;
  urgency: DeadlineUrgency;
};

export type ScholarshipRecommendation = {
  scholarship: Scholarship;
  assessment: EligibilityAssessment;
  fitScore: number | null;
  fitLabel: 'Strong fit' | 'Potential fit' | 'Review fit' | 'Deadline passed' | 'Insufficient information';
  reasons: string[];
  reviewCount: number;
  reviewWarnings: string[];
  deadline: DeadlineInfo;
};

export type ProfileCompleteness = {
  score: number;
  completed: number;
  total: number;
  missing: string[];
  optionalMissing: string[];
};

export function getDeadlineInfo(deadline: string | null, now: Date = new Date()): DeadlineInfo {
  if (!deadline || !isValidDateOnly(deadline)) {
    return { daysUntilDeadline: null, label: 'Date unavailable', urgency: 'none' };
  }
  const [year, month, day] = deadline.split('-').map(Number);
  const deadlineUtc = Date.UTC(year, month - 1, day);
  const todayUtc = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
  const daysUntilDeadline = Math.round((deadlineUtc - todayUtc) / 86400000);
  if (daysUntilDeadline < 0) {
    const daysAgo = Math.abs(daysUntilDeadline);
    return { daysUntilDeadline, label: `Closed ${daysAgo} day${daysAgo === 1 ? '' : 's'} ago`, urgency: 'closed' };
  }
  if (daysUntilDeadline === 0) return { daysUntilDeadline, label: 'Due today', urgency: 'high' };
  return {
    daysUntilDeadline,
    label: `${daysUntilDeadline} day${daysUntilDeadline === 1 ? '' : 's'} left`,
    urgency: daysUntilDeadline <= 3 ? 'high' : daysUntilDeadline <= 14 ? 'medium' : 'low',
  };
}

function isValidDateOnly(value: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const [year, month, day] = value.split('-').map(Number);
  const date = new Date(Date.UTC(year, month - 1, day));
  return date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day;
}

export function getProfileCompleteness(profile: StudentProfile): ProfileCompleteness {
  const coreChecks: Array<[string, boolean]> = [
    ['Full name', Boolean(profile.name?.trim())],
    ['Email address', Boolean(profile.email?.trim())],
    ['Study level', Boolean(profile.level)],
    ['State or union territory', Boolean(profile.state?.trim())],
  ];
  const optionalChecks: Array<[string, boolean]> = [
    ['Academic score', typeof profile.gpa === 'number' && Number.isFinite(profile.gpa)],
    ['Family income and period', typeof profile.familyIncome === 'number' && Boolean(profile.incomePeriod) && Boolean(profile.incomeCurrency)],
    ['Applicant category', Boolean(profile.category?.trim())],
  ];
  const completed = coreChecks.filter(([, done]) => done).length;
  return {
    score: Math.round((completed / coreChecks.length) * 100),
    completed,
    total: coreChecks.length,
    missing: coreChecks.filter(([, done]) => !done).map(([label]) => label),
    optionalMissing: optionalChecks.filter(([, done]) => !done).map(([label]) => label),
  };
}

function missingAssessment(scholarshipId: string): EligibilityAssessment {
  return {
    scholarshipId,
    results: [],
    blockers: [],
    canApply: false,
    readinessScore: null,
    decisionStatus: 'insufficient_information',
  };
}

function compareAwardDescending(left: number | null, right: number | null): number {
  if (left === null && right === null) return 0;
  if (left === null) return 1;
  if (right === null) return -1;
  return right - left;
}

export function rankScholarships(
  scholarships: Scholarship[],
  assessments: Record<string, EligibilityAssessment>,
  now: Date = new Date(),
): ScholarshipRecommendation[] {
  const ranked = scholarships.map((scholarship): ScholarshipRecommendation => {
    const assessment = assessments[scholarship.id] ?? missingAssessment(scholarship.id);
    const reviewResults = assessment.results.filter((result) => result.status === 'needs_review');
    const reviewWarnings = reviewResults.map((result) => result.explanation);
    const scoredResults = assessment.results.filter((result) => {
      const requirement = scholarship.requirements.find((item) => item.id === result.requirementId);
      return result.status !== 'needs_review' &&
        requirement?.enabled !== false &&
        !['needs_review', 'disabled', 'superseded'].includes(requirement?.compilationStatus ?? '');
    });
    const matched = scoredResults.filter((result) => result.status === 'matched').length;
    const unresolved = scoredResults.filter((result) =>
      result.status === 'needs_verification' || result.status === 'document_missing' || result.status === 'unresolved').length;
    const mismatched = scoredResults.filter((result) => result.status === 'not_matched').length;
    const hasAssessment = scoredResults.length > 0;
    const reviewOnlyBlocker = reviewResults.length > 0 &&
      scoredResults.length > 0 &&
      scoredResults.every((result) => result.status === 'matched');
    const fitScore = hasAssessment && (
      assessment.decisionStatus !== 'insufficient_information' || reviewOnlyBlocker
    )
      ? Math.round(((matched + unresolved * 0.5) / scoredResults.length) * 100)
      : null;
    const deadline = getDeadlineInfo(scholarship.deadline, now);
    const fitLabel = deadline.urgency === 'closed'
      ? 'Deadline passed'
      : !hasAssessment
        ? 'Insufficient information'
        : mismatched > 0
          ? 'Review fit'
          : unresolved > 0
            ? 'Potential fit'
            : 'Strong fit';
    const reasons: string[] = [];
    if (!hasAssessment) {
      reasons.push('Eligibility has not been evaluated against any valid requirements');
    } else if (mismatched > 0) {
      reasons.push(`${mismatched} requirement${mismatched === 1 ? '' : 's'} do not currently match`);
    } else if (unresolved > 0) {
      reasons.push(`${unresolved} item${unresolved === 1 ? '' : 's'} need${unresolved === 1 ? 's' : ''} verification, review, or a document`);
    } else {
      reasons.push('All listed requirements currently match');
    }
    if (hasAssessment) reasons.push(`${matched} of ${scoredResults.length} active compiled requirements currently matched`);
    if (deadline.daysUntilDeadline !== null && deadline.daysUntilDeadline >= 0) {
      reasons.push(`Application ${deadline.label.toLowerCase()}`);
    }
    return {
      scholarship,
      assessment,
      fitScore,
      fitLabel,
      reasons,
      reviewCount: reviewResults.length,
      reviewWarnings,
      deadline,
    };
  });

  const fitOrder = (item: ScholarshipRecommendation) => {
    if (item.fitLabel === 'Deadline passed') return 4;
    if (item.fitLabel === 'Insufficient information') return 3;
    if (item.fitLabel === 'Review fit') return 2;
    if (item.fitLabel === 'Potential fit') return 1;
    return 0;
  };
  return ranked.sort((left, right) =>
    fitOrder(left) - fitOrder(right) ||
    (right.fitScore ?? -1) - (left.fitScore ?? -1) ||
    (left.deadline.daysUntilDeadline ?? Number.MAX_SAFE_INTEGER) - (right.deadline.daysUntilDeadline ?? Number.MAX_SAFE_INTEGER) ||
    compareAwardDescending(left.scholarship.amount, right.scholarship.amount),
  );
}

export function sortRecommendationsByDeadline<T extends ScholarshipRecommendation>(items: T[]): T[] {
  return [...items].sort((left, right) => {
    const leftClosed = left.deadline.daysUntilDeadline === null || left.deadline.daysUntilDeadline < 0 ? 1 : 0;
    const rightClosed = right.deadline.daysUntilDeadline === null || right.deadline.daysUntilDeadline < 0 ? 1 : 0;
    return leftClosed - rightClosed ||
      (left.deadline.daysUntilDeadline ?? Number.MAX_SAFE_INTEGER) - (right.deadline.daysUntilDeadline ?? Number.MAX_SAFE_INTEGER) ||
      (right.fitScore ?? -1) - (left.fitScore ?? -1);
  });
}
