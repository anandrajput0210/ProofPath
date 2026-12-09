import type { ScholarshipRecommendation } from './recommendations.js';

export type ComparisonHighlight = {
  id: 'profile-fit' | 'award' | 'deadline' | 'attention';
  label: string;
  value: string;
  detail: string;
  scholarshipIds: string[];
  tone: 'green' | 'blue' | 'amber' | 'slate';
};

const currency = (amount: number) => `₹${amount.toLocaleString('en-IN')}`;

function describeLeaders(
  entries: ScholarshipRecommendation[],
  score: (item: ScholarshipRecommendation) => number,
  compare: (left: number, right: number) => number,
): ScholarshipRecommendation[] {
  if (!entries.length) return [];
  const best = entries.reduce((current, item) => compare(score(item), score(current)) > 0 ? item : current);
  return entries.filter((item) => compare(score(item), score(best)) === 0);
}

function names(items: ScholarshipRecommendation[]): string {
  return items.map((item) => item.scholarship.title).join(', ');
}

function leaderPrefix(items: ScholarshipRecommendation[]): string {
  return items.length > 1 ? 'Shared by ' : '';
}

export function getComparisonHighlights(items: ScholarshipRecommendation[]): ComparisonHighlight[] {
  if (!items.length) return [];
  const fitEntries = items.filter((item) => item.fitScore !== null);
  const fitLeaders = describeLeaders(fitEntries, (item) => item.fitScore ?? -1, (left, right) => left - right);
  const awardEntries = items.filter((item) => item.scholarship.amount !== null && Number.isFinite(item.scholarship.amount));
  const awardLeaders = describeLeaders(awardEntries, (item) => item.scholarship.amount ?? -1, (left, right) => left - right);
  const openDeadlineItems = items.filter((item) =>
    item.deadline.daysUntilDeadline !== null && item.deadline.daysUntilDeadline >= 0);
  const soonest = openDeadlineItems.length
    ? Math.min(...openDeadlineItems.map((item) => item.deadline.daysUntilDeadline ?? Number.MAX_SAFE_INTEGER))
    : null;
  const deadlineLeaders = soonest === null
    ? []
    : openDeadlineItems.filter((item) => item.deadline.daysUntilDeadline === soonest);
  const assessed = items.filter((item) => item.assessment.results.length > 0);
  const attentionCount = (item: ScholarshipRecommendation) =>
    item.assessment.results.filter((result) => result.status !== 'matched').length;
  const attentionLeaders = describeLeaders(assessed, attentionCount, (left, right) => right - left);
  const fitWinner = fitLeaders[0];
  const awardWinner = awardLeaders[0];
  const deadlineWinner = deadlineLeaders[0];
  const attentionWinner = attentionLeaders[0];

  return [
    {
      id: 'profile-fit',
      label: 'Strongest profile fit',
      value: !fitWinner ? 'Insufficient information' : fitLeaders.length > 1 ? `Tie · ${fitWinner.fitScore}/100` : `${fitWinner.fitScore}/100`,
      detail: fitWinner
        ? `${leaderPrefix(fitLeaders)}${names(fitLeaders)}. This is a requirement-alignment index, not an award probability.`
        : 'No selected opportunity has a complete eligibility assessment.',
      scholarshipIds: fitLeaders.map((item) => item.scholarship.id),
      tone: 'green',
    },
    {
      id: 'award',
      label: 'Highest award amount',
      value: !awardWinner ? 'Not stated' : awardLeaders.length > 1 ? `Tie · ${currency(awardWinner.scholarship.amount ?? 0)}` : currency(awardWinner.scholarship.amount ?? 0),
      detail: awardWinner
        ? `${leaderPrefix(awardLeaders)}${names(awardLeaders)}. Compare award conditions with the provider's source.`
        : 'No comparable award amount is available for the selected opportunities.',
      scholarshipIds: awardLeaders.map((item) => item.scholarship.id),
      tone: 'blue',
    },
    {
      id: 'deadline',
      label: 'Soonest open deadline',
      value: deadlineWinner?.scholarship.deadline ?? 'No open deadlines',
      detail: deadlineWinner
        ? `${leaderPrefix(deadlineLeaders)}${names(deadlineLeaders)}. ${deadlineWinner.deadline.label}.`
        : 'Every selected opportunity has a past or unavailable deadline.',
      scholarshipIds: deadlineLeaders.map((item) => item.scholarship.id),
      tone: 'amber',
    },
    {
      id: 'attention',
      label: 'Fewest requirements needing attention',
      value: !attentionWinner
        ? 'Insufficient information'
        : `${attentionCount(attentionWinner)} item${attentionCount(attentionWinner) === 1 ? '' : 's'}`,
      detail: attentionWinner
        ? `${leaderPrefix(attentionLeaders)}${names(attentionLeaders)}. Counts unresolved, missing-document, and not-matched requirements.`
        : 'No selected opportunity has requirement results to compare.',
      scholarshipIds: attentionLeaders.map((item) => item.scholarship.id),
      tone: 'slate',
    },
  ];
}

export function summarizeRequirementAttention(item: ScholarshipRecommendation): string {
  if (!item.assessment.results.length) return 'Eligibility information is insufficient to summarize requirement attention.';
  const counts = {
    verification: item.assessment.results.filter((result) => result.status === 'needs_verification' || result.status === 'unresolved').length,
    documents: item.assessment.results.filter((result) => result.status === 'document_missing').length,
    mismatched: item.assessment.results.filter((result) => result.status === 'not_matched').length,
  };
  const parts: string[] = [];
  if (counts.verification) parts.push(`${counts.verification} requirement${counts.verification === 1 ? '' : 's'} need${counts.verification === 1 ? 's' : ''} verification or review`);
  if (counts.documents) parts.push(`${counts.documents} required document${counts.documents === 1 ? '' : 's'} missing`);
  if (counts.mismatched) parts.push(`${counts.mismatched} requirement${counts.mismatched === 1 ? '' : 's'} not matched`);
  if (!parts.length) return 'All listed requirements currently match.';
  const total = counts.verification + counts.documents + counts.mismatched;
  return `${total} item${total === 1 ? '' : 's'} need${total === 1 ? 's' : ''} attention: ${parts.join('; ')}.`;
}
