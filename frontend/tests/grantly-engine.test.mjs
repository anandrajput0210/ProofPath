import test from 'node:test';
import assert from 'node:assert/strict';
import {
  calculateApplicationReadiness,
  evaluateEligibility,
  formatRequirementStatus,
  generateNextActions,
  isDeadlineOpenForApplication,
  reconcileApplicationStage,
  validateApplicationStageChange,
} from '../.engine-test-build/engine/eligibility.js';
import {
  getDeadlineInfo,
  getProfileCompleteness,
  rankScholarships,
  sortRecommendationsByDeadline,
} from '../.engine-test-build/engine/recommendations.js';
import {
  getComparisonHighlights,
  summarizeRequirementAttention,
} from '../.engine-test-build/engine/comparison.js';
import { initialState, scholarships } from '../.engine-test-build/data/grantlySeed.js';
import { normalizeIndianCurrency } from '../.engine-test-build/engine/normalization.js';

const now = new Date(2026, 10, 7, 12);
const scholarship = {
  id: 'sample-scholarship',
  title: 'Sample Education Grant',
  provider: 'Demo Provider',
  amount: 50000,
  currency: 'INR',
  deadline: '2099-01-01',
  studyLevel: 'undergraduate',
  category: 'merit',
  description: 'Test fixture only.',
  sourceUrl: 'https://example.org/demo',
  provenance: 'fictional_demo',
  requirements: [
    {
      id: 'minimum-gpa',
      label: 'Minimum GPA of 7.5',
      field: 'gpa',
      operator: 'greater_than_or_equal',
      expectedValue: 7.5,
      expectedValueScale: '10',
      failureAction: 'Add your latest GPA to your profile.',
    },
    {
      id: 'transcript',
      label: 'Academic transcript',
      field: 'level',
      operator: 'equals',
      expectedValue: 'undergraduate',
      requiredDocumentId: 'academic-transcript',
    },
  ],
};

const profile = {
  name: 'Demo Student',
  email: 'demo@example.org',
  level: 'undergraduate',
  gpa: 8.2,
  gpaScale: '10',
  familyIncome: 420000,
  incomePeriod: 'annual',
  incomeCurrency: 'INR',
  category: 'general',
  state: 'Karnataka',
  age: null,
  ageAsOfDate: null,
  attributes: {},
};
const document = (status) => [{
  id: 'academic-transcript',
  category: 'Academic',
  label: 'Academic transcript',
  status,
  updatedAt: '2098-01-01T00:00:00.000Z',
}];
const checklist = [
  { id: 'task-1', task: 'Review requirements', completed: true },
  { id: 'task-2', task: 'Complete form', completed: true },
];
const application = (stage = 'preparing', items = checklist, deadline = scholarship.deadline) => ({
  scholarshipId: scholarship.id,
  stage,
  checklist: items,
  deadline,
});
const evaluate = (options = {}) => evaluateEligibility(
  options.profile ?? profile,
  options.scholarship ?? scholarship,
  options.documents ?? document('verified'),
);

test('missing profile data remains unresolved, not a hard mismatch', () => {
  const result = evaluate({ profile: { ...profile, gpa: null } });
  assert.equal(result.results.find((item) => item.requirementId === 'minimum-gpa').status, 'needs_verification');
  assert.equal(result.decisionStatus, 'insufficient_information');
  assert.equal(result.canApply, false);
});

test('a value below a mandatory threshold is explicitly not matched', () => {
  const result = evaluate({ profile: { ...profile, gpa: 6.9 } });
  assert.equal(result.results.find((item) => item.requirementId === 'minimum-gpa').status, 'not_matched');
  assert.equal(result.decisionStatus, 'not_eligible');
});

test('a missing supporting document blocks eligibility', () => {
  const result = evaluate({ documents: document('missing') });
  assert.equal(result.results.find((item) => item.requirementId === 'transcript').status, 'document_missing');
  assert.match(result.results.find((item) => item.requirementId === 'transcript').nextAction, /Prepare academic transcript/i);
});

test('an uploaded but unverified document remains unresolved', () => {
  const result = evaluate({ documents: document('uploaded') });
  const transcript = result.results.find((item) => item.requirementId === 'transcript');
  assert.equal(transcript.status, 'needs_verification');
  assert.match(transcript.explanation, /uploaded but has not been verified/i);
});

test('a verified document can satisfy its requirement', () => {
  assert.equal(evaluate().decisionStatus, 'eligible');
  assert.equal(evaluate().canApply, true);
});

test('document actions route from structured requirement metadata', () => {
  const result = evaluate({ documents: document('uploaded') });
  const action = generateNextActions(result, scholarship, undefined, now).find((item) => item.id.includes('transcript'));
  assert.equal(action.actionType, 'upload_document');
  assert.match(action.title, /Verify academic transcript/i);
});

test('missing profile information routes to profile review', () => {
  const result = evaluate({ profile: { ...profile, gpa: null } });
  const action = generateNextActions(result, scholarship, undefined, now).find((item) => item.id.includes('minimum-gpa'));
  assert.equal(action.actionType, 'verify_profile');
  assert.match(action.title, /Add your latest GPA/i);
});

test('verified documents do not generate document actions', () => {
  const actions = generateNextActions(evaluate(), scholarship, undefined, now);
  assert.equal(actions.some((item) => item.id.includes('transcript')), false);
});

test('submitted applications suppress preparation and deadline actions', () => {
  assert.deepEqual(generateNextActions(evaluate({ documents: document('missing') }), scholarship, application('applied'), now), []);
});

test('a ready application returns to preparation when eligibility regresses', () => {
  const result = evaluate({ documents: document('missing') });
  assert.equal(reconcileApplicationStage(application('ready'), result, now).stage, 'preparing');
});

test('completed requirements and checklist can promote preparation to ready', () => {
  assert.equal(reconcileApplicationStage(application(), evaluate(), now).stage, 'ready');
});

test('historical submitted stages are preserved after profile changes', () => {
  const result = evaluate({ profile: { ...profile, gpa: 4 }, documents: document('missing') });
  assert.equal(reconcileApplicationStage(application('applied'), result, now).stage, 'applied');
});

test('application readiness measures checklist progress independently', () => {
  assert.equal(calculateApplicationReadiness(evaluate(), [
    { id: 'one', task: 'One', completed: true },
    { id: 'two', task: 'Two', completed: false },
  ]), 50);
  assert.equal(calculateApplicationReadiness(evaluate(), []), 0);
});

test('empty requirements are insufficient information, never a perfect match', () => {
  const result = evaluate({ scholarship: { ...scholarship, requirements: [] } });
  assert.equal(result.canApply, false);
  assert.equal(result.readinessScore, null);
  assert.equal(result.decisionStatus, 'insufficient_information');
});

test('disabled requirements are excluded from eligibility results', () => {
  const result = evaluate({ scholarship: { ...scholarship, requirements: [{ ...scholarship.requirements[0], enabled: false }] } });
  assert.equal(result.results.length, 0);
  assert.equal(result.canApply, false);
  assert.equal(result.decisionStatus, 'insufficient_information');
});

test('all disabled requirements cannot yield eligibility', () => {
  const result = evaluate({ scholarship: { ...scholarship, requirements: scholarship.requirements.map((item) => ({ ...item, compilationStatus: 'disabled' })) } });
  assert.equal(result.decisionStatus, 'insufficient_information');
  assert.equal(result.readinessScore, null);
});

test('review-needed status is distinct from unresolved in the displayed label', () => {
  assert.equal(formatRequirementStatus('needs_review'), 'Needs review');
  assert.notEqual(formatRequirementStatus('needs_review'), formatRequirementStatus('unresolved'));
});

test('review-only requirements do not affect eligibility scores or recommendation ranking', () => {
  const reviewRequirement = {
    ...scholarship.requirements[0],
    id: 'income-review',
    label: 'Annual family income limit',
    field: 'familyIncome',
    compilationStatus: 'needs_review',
    originalMachineValue: 5,
    extractedUnit: 'rupees per annum',
    normalizedValue: '500000',
    expectedCurrency: 'INR',
    expectedPeriod: 'annual',
    verificationNote: 'The extracted unit conflicts with the source quotation.',
  };
  const reviewOnlyScholarship = { ...scholarship, requirements: [reviewRequirement] };
  const reviewOnlyAssessment = evaluate({ scholarship: reviewOnlyScholarship });
  const [reviewOnly] = rankScholarships(
    [reviewOnlyScholarship],
    { [reviewOnlyScholarship.id]: reviewOnlyAssessment },
    now,
  );
  const [withoutRequirements] = rankScholarships(
    [{ ...scholarship, requirements: [] }],
    {},
    now,
  );

  assert.equal(reviewOnlyAssessment.results[0].status, 'needs_review');
  assert.equal(reviewOnlyAssessment.readinessScore, null);
  assert.equal(reviewOnlyAssessment.canApply, false);
  assert.equal(reviewOnly.fitScore, null);
  assert.equal(reviewOnly.fitLabel, 'Insufficient information');
  assert.equal(reviewOnly.reviewCount, 1);
  assert.equal(reviewOnly.reviewWarnings[0], reviewRequirement.verificationNote);
  assert.equal(reviewOnly.fitScore, withoutRequirements.fitScore);
  assert.equal(reviewOnly.fitLabel, withoutRequirements.fitLabel);
});

test('review requirements do not change scoring for approved requirements', () => {
  const reviewRequirement = {
    ...scholarship.requirements[0],
    id: 'income-review',
    label: 'Annual family income limit',
    field: 'familyIncome',
    compilationStatus: 'needs_review',
    expectedCurrency: 'INR',
    expectedPeriod: 'annual',
    verificationNote: 'Confirm the extracted amount.',
  };
  const item = { ...scholarship, requirements: [scholarship.requirements[0], reviewRequirement] };
  const assessment = evaluate({ scholarship: item });
  const [recommendation] = rankScholarships([item], { [item.id]: assessment }, now);

  assert.deepEqual(assessment.results.map((result) => result.status), ['matched', 'needs_review']);
  assert.equal(assessment.readinessScore, 100);
  assert.equal(recommendation.fitScore, 100);
  assert.equal(recommendation.reviewCount, 1);
  assert.ok(recommendation.reasons.includes('1 of 1 active compiled requirements currently matched'));
});

test('missing assessments rank as insufficient information, not perfect fits', () => {
  const [recommendation] = rankScholarships([scholarship], {}, now);
  assert.equal(recommendation.fitScore, null);
  assert.equal(recommendation.fitLabel, 'Insufficient information');
  assert.match(recommendation.reasons[0], /not been evaluated/i);
});

test('an empty assessment has no artificial fit score', () => {
  const empty = { ...evaluate(), results: [], blockers: [], canApply: false, readinessScore: null, decisionStatus: 'insufficient_information' };
  const [recommendation] = rankScholarships([scholarship], { [scholarship.id]: empty }, now);
  assert.equal(recommendation.fitScore, null);
  assert.equal(recommendation.fitLabel, 'Insufficient information');
});

test('partially matched assessments remain unscored when information is insufficient', () => {
  const incomplete = evaluate({ profile: { ...profile, gpa: null } });
  assert.ok(incomplete.results.some((item) => item.status === 'matched'));
  const [recommendation] = rankScholarships([scholarship], { [scholarship.id]: incomplete }, now);
  assert.equal(recommendation.fitScore, null);
  assert.equal(recommendation.fitLabel, 'Potential fit');
});

test('unknown award amounts stay unknown in comparisons', () => {
  const item = { ...scholarship, amount: null, deadline: null };
  const recommendation = rankScholarships([item], { [item.id]: evaluate({ scholarship: item }) }, now)[0];
  const award = getComparisonHighlights([recommendation]).find((highlight) => highlight.id === 'award');
  assert.equal(award.value, 'Not stated');
  assert.deepEqual(award.scholarshipIds, []);
});

test('invalid deadlines are unavailable rather than open', () => {
  assert.equal(isDeadlineOpenForApplication('2026-02-30', now), false);
  assert.equal(isDeadlineOpenForApplication(null, now), false);
  assert.deepEqual(getDeadlineInfo('2026-02-30', now), { daysUntilDeadline: null, label: 'Date unavailable', urgency: 'none' });
});

test('deadline urgency uses calendar days and keeps the donor boundaries', () => {
  assert.equal(getDeadlineInfo('2026-11-18', now).urgency, 'medium');
  assert.equal(getDeadlineInfo('2026-11-10', now).urgency, 'high');
  assert.equal(getDeadlineInfo('2026-11-07', now).urgency, 'high');
  assert.equal(getDeadlineInfo('2026-11-06', now).urgency, 'closed');
  assert.equal(getDeadlineInfo('bad-date', now).urgency, 'none');
});

test('profile completeness excludes optional sensitive enrichment fields', () => {
  const result = getProfileCompleteness({ ...profile, gpa: null, familyIncome: null, incomePeriod: null, incomeCurrency: null, category: null });
  assert.equal(result.score, 100);
  assert.deepEqual(result.optionalMissing, ['Academic score', 'Family income and period', 'Applicant category']);
});

test('recommendations explain fit and rank strong matches ahead of blockers', () => {
  const assessment = evaluate({ documents: document('uploaded') });
  const recommendation = rankScholarships([scholarship], { [scholarship.id]: assessment }, now)[0];
  assert.equal(recommendation.fitLabel, 'Potential fit');
  assert.equal(recommendation.fitScore, null);
  assert.ok(recommendation.reasons.some((reason) => reason.includes('needs verification')));
  const blocked = { ...scholarship, id: 'blocked' };
  const ranked = rankScholarships(
    [blocked, scholarship],
    { [blocked.id]: evaluate({ scholarship: blocked, profile: { ...profile, gpa: 4 } }), [scholarship.id]: evaluate() },
    now,
  );
  assert.equal(ranked[0].scholarship.id, scholarship.id);
});

test('deadline reminders use the expected priority within fourteen days', () => {
  const dueSoon = { ...scholarship, deadline: '2026-11-18' };
  const action = generateNextActions(evaluate(), dueSoon, undefined, now).at(-1);
  assert.equal(action.priority, 'medium');
  assert.match(action.title, /11 days/i);
});

test('closed opportunities are labelled separately from profile mismatch', () => {
  const closed = { ...scholarship, deadline: '2026-11-06' };
  const recommendation = rankScholarships([closed], { [closed.id]: evaluate({ scholarship: closed }) }, now)[0];
  assert.equal(recommendation.fitLabel, 'Deadline passed');
});

test('comparison highlights independent leaders and preserves ties', () => {
  const records = scholarships.slice(0, 3);
  const assessments = Object.fromEntries(records.map((item) => [item.id, evaluate({ scholarship: item })]));
  const recommendations = rankScholarships(records, assessments, now);
  const highlights = getComparisonHighlights(recommendations);
  assert.deepEqual(highlights.map((item) => item.id), ['profile-fit', 'award', 'deadline', 'attention']);
  assert.ok(highlights[0].value.includes('/100'));
  assert.ok(highlights[1].value.startsWith('₹'));
  assert.ok(highlights.every((item) => item.scholarshipIds.length > 0));
  const tied = records.slice(0, 2).map((item, index) => ({
    ...recommendations[index],
    scholarship: { ...item, amount: 50000 },
  }));
  assert.match(getComparisonHighlights(tied).find((item) => item.id === 'award').value, /^Tie/);
});

test('requirement attention summaries communicate unresolved and document states', () => {
  const recommendation = rankScholarships(
    [scholarship],
    { [scholarship.id]: evaluate({ documents: document('missing') }) },
    now,
  )[0];
  assert.match(summarizeRequirementAttention(recommendation), /required document missing/i);
  const unknown = rankScholarships([{ ...scholarship, id: 'unknown' }], {}, now)[0];
  assert.match(summarizeRequirementAttention(unknown), /insufficient/i);
});

test('deadline sorting keeps open opportunities ahead of expired ones without mutating input', () => {
  const active = { ...scholarship, id: 'active', deadline: '2099-01-01' };
  const closed = { ...scholarship, id: 'closed', deadline: '2000-01-01' };
  const sortedByFit = rankScholarships([closed, active], {
    active: evaluate({ scholarship: active }),
    closed: evaluate({ scholarship: closed }),
  }, now);
  const input = [...sortedByFit].reverse();
  assert.deepEqual(sortRecommendationsByDeadline(input).map((item) => item.scholarship.id), ['active', 'closed']);
  assert.deepEqual(input.map((item) => item.scholarship.id), ['closed', 'active']);
});

test('new applications cannot become ready or applied after the deadline', () => {
  const expired = application('preparing', checklist, '2026-11-06');
  assert.equal(validateApplicationStageChange(expired, 'ready', evaluate(), now).allowed, false);
  assert.equal(validateApplicationStageChange(expired, 'applied', evaluate(), now).allowed, false);
});

test('ready requires both eligible requirements and a complete preparation checklist', () => {
  const incomplete = application('preparing', [{ id: 'task', task: 'Complete form', completed: false }]);
  const checklistGate = validateApplicationStageChange(incomplete, 'applied', evaluate(), now);
  assert.equal(checklistGate.allowed, false);
  assert.match(checklistGate.reason, /checklist/i);
  const unresolvedGate = validateApplicationStageChange(application(), 'ready', evaluate({ documents: document('missing') }), now);
  assert.equal(unresolvedGate.allowed, false);
});

test('expired preparation does not auto-promote, but historical ready state remains', () => {
  const result = evaluate();
  assert.equal(reconcileApplicationStage(application('preparing', checklist, '2026-11-06'), result, now).stage, 'preparing');
  assert.equal(reconcileApplicationStage(application('ready', checklist, '2026-11-06'), result, now).stage, 'ready');
});

test('application stage transitions cannot skip submission or reopen a submitted application', () => {
  const transition = validateApplicationStageChange(application(), 'under_review', evaluate(), now);
  assert.equal(transition.allowed, false);
  assert.match(transition.reason, /mark the application as applied/i);
  assert.equal(validateApplicationStageChange(application('applied'), 'preparing', evaluate(), now).allowed, false);
  assert.deepEqual(validateApplicationStageChange(application('applied'), 'under_review', evaluate(), now), { allowed: true });
  assert.deepEqual(validateApplicationStageChange(application('applied'), 'completed', evaluate(), now), { allowed: true });
});

test('GPA requirements with incompatible or missing scales remain unresolved', () => {
  const requirement = scholarship.requirements[0];
  const mismatched = evaluate({ profile: { ...profile, gpaScale: '4' } });
  assert.equal(mismatched.results.find((item) => item.requirementId === requirement.id).status, 'unresolved');
  const unknown = evaluate({ profile: { ...profile, gpaScale: null } });
  assert.equal(unknown.results.find((item) => item.requirementId === requirement.id).status, 'unresolved');
});

test('income requirements do not compare missing or different periods', () => {
  const incomeRequirement = {
    id: 'income',
    label: 'Annual income at most 5 lakh',
    field: 'familyIncome',
    operator: 'less_than_or_equal',
    expectedValue: 500000,
    expectedPeriod: 'annual',
    expectedCurrency: 'INR',
  };
  const incomeScholarship = { ...scholarship, requirements: [incomeRequirement] };
  const monthly = evaluate({ scholarship: incomeScholarship, profile: { ...profile, incomePeriod: 'monthly' } });
  assert.equal(monthly.results[0].status, 'unresolved');
  const noPeriod = evaluate({ scholarship: incomeScholarship, profile: { ...profile, incomePeriod: null } });
  assert.equal(noPeriod.results[0].status, 'unresolved');
});

test('age requirements require an exact source and profile as-of date', () => {
  const ageRequirement = {
    id: 'age',
    label: 'At least 18 years as of 2026-03-31',
    field: 'age',
    operator: 'greater_than_or_equal',
    expectedValue: 18,
    expectedAsOfDate: '2026-03-31',
  };
  const ageScholarship = { ...scholarship, requirements: [ageRequirement] };
  const sameDate = evaluate({
    scholarship: ageScholarship,
    profile: { ...profile, age: 18, ageAsOfDate: '2026-03-31' },
  });
  assert.equal(sameDate.decisionStatus, 'eligible');
  const differentDate = evaluate({
    scholarship: ageScholarship,
    profile: { ...profile, age: 20, ageAsOfDate: '2026-04-01' },
  });
  assert.equal(differentDate.results[0].status, 'unresolved');
});

test('study levels, categories, and Indian states normalize only to controlled values', () => {
  const normalizedScholarship = {
    ...scholarship,
    requirements: [
      { id: 'level', label: 'Undergraduate', field: 'level', operator: 'equals', expectedValue: 'UNDERGRADUATE' },
      { id: 'category', label: 'OBC', field: 'category', operator: 'equals', expectedValue: 'Other Backward Classes' },
      { id: 'state', label: 'Odisha', field: 'state', operator: 'equals', expectedValue: 'Orissa' },
    ],
  };
  const result = evaluate({ scholarship: normalizedScholarship, profile: { ...profile, category: 'OBC', state: 'ODISHA' } });
  assert.equal(result.canApply, true);
  assert.equal(normalizeIndianCurrency('5 lakhs'), null);
  assert.equal(normalizeIndianCurrency('₹'), 'INR');
});

test('donor scholarships remain explicitly marked as fictional demonstrations', () => {
  assert.equal(scholarships.length, 6);
  assert.ok(scholarships.every((item) => item.provenance === 'fictional_demo'));
  assert.match(scholarships[0].sourceUrl, /example\.org/);
  const assessment = evaluate({
    scholarship: scholarships.find((item) => item.id === 'future-engineers'),
    profile: initialState.profile,
    documents: initialState.documents,
  });
  assert.equal(assessment.results.find((item) => item.requirementId === 'fe-transcript').status, 'needs_verification');
});
