import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { buildSourceCoverageMap } from '../src/features/reporting/coverageMapModel.ts';
import type { AuditResult, VerifiedClaim } from '../src/App';

const req = (key = 'eligibility', subfields = ['Academic qualifications', 'Income limits']) => ({
  requirement_key: key,
  requirement_name: key === 'eligibility' ? 'Eligibility criteria' : key,
  coverage: 'evidence_found',
  explanation: 'Test assessment',
  claims: [],
  subfield_assessments: subfields.map((subfield) => ({ subfield, coverage: 'evidence_found', claim_ids: [], explanation: '' })),
  conflict_status: 'none_detected',
  freshness_status: 'target_cycle',
  signals: [],
});

const source = (id: string, overrides: Record<string, unknown> = {}) => ({
  source_id: id,
  source_name: `${id}.pdf`,
  source_type: 'pdf',
  source_url: null,
  pages_reviewed: 2,
  pages_with_text: 2,
  pages_without_text: 0,
  review_completeness: 'complete',
  processing_status: 'ready',
  error_message: null,
  ...overrides,
});

const claim = (id: string, sourceId: string, overrides: Partial<VerifiedClaim> = {}): VerifiedClaim => ({
  claim_id: id,
  requirement_key: 'eligibility',
  requirement_name: 'Eligibility criteria',
  source_id: sourceId,
  source_name: `${sourceId}.pdf`,
  source_url: null,
  subfield: 'Academic qualifications',
  claim_text: 'Applicants must meet the academic criteria.',
  page_number: 1,
  quotation: 'Applicants must meet the academic criteria.',
  validation_status: 'exact_match',
  value_type: 'text',
  value: null,
  currency: null,
  unit_or_period: null,
  application_cycle: '2026-27',
  applicant_category: 'Undergraduate',
  date_role: null,
  ...overrides,
});

const report = (overrides: Record<string, unknown> = {}): AuditResult => ({
  scholarship_name: 'Demo Scholarship',
  target_application_cycle: '2026-27',
  applicant_category: 'Undergraduate',
  enabled_requirement_keys: ['eligibility'],
  sources: [source('source-a')],
  review_completeness: 'complete',
  analysis_status: 'completed',
  model_name: 'test-model',
  claim_count: 0,
  rejected_claim_count: 0,
  claims: [],
  requirements: [req()],
  rejected_claims: [],
  findings: [],
  verification_tasks: [],
  message: 'Evidence is limited to the reviewed sources.',
  ...overrides,
} as unknown as AuditResult);

function cellFor(result: AuditResult, requirementKey = 'eligibility', sourceId = 'source-a') {
  const model = buildSourceCoverageMap(result);
  assert.equal(model.status, 'ready');
  if (model.status !== 'ready') throw new Error('Coverage map unavailable');
  const row = model.rows.find((item) => item.requirementKey === requirementKey);
  assert.ok(row, `Missing requirement row ${requirementKey}`);
  const cell = row.cells.find((item) => item.sourceId === sourceId);
  assert.ok(cell, `Missing cell ${requirementKey}/${sourceId}`);
  return cell;
}

test('1. accepted claim maps only to its source and requirement IDs', () => {
  const result = report({
    sources: [source('source-a'), source('source-b')],
    requirements: [req(), req('application_deadline', ['Closing date'])],
    enabled_requirement_keys: ['eligibility', 'application_deadline'],
    claims: [claim('claim-1', 'source-a')],
  });
  const model = buildSourceCoverageMap(result);
  assert.equal(model.status, 'ready');
  if (model.status !== 'ready') return;
  assert.equal(model.rows.length, 2);
  assert.equal(model.rows[0].cells.find((item) => item.sourceId === 'source-a')?.state, 'evidence');
  assert.equal(model.rows[0].cells.find((item) => item.sourceId === 'source-b')?.state, 'no-evidence');
  assert.equal(model.rows[1].cells.find((item) => item.sourceId === 'source-a')?.state, 'no-evidence');
});

test('2. rejected claims are excluded from validated evidence counts', () => {
  const result = report({
    rejected_claims: [{ source_id: 'source-a', requirement_key: 'eligibility', page_number: 1, reason: 'Quote not found' }],
  });
  const cell = cellFor(result);
  assert.equal(cell.claims.length, 0);
  assert.equal(cell.state, 'no-evidence');
});

test('3. a complete source with no accepted matching claim says no validated evidence identified', () => {
  const cell = cellFor(report());
  assert.equal(cell.state, 'no-evidence');
  assert.match(cell.explanation, /not proof that the information does not exist/i);
});

test('4. a failed source shows unable to assess, never no evidence', () => {
  const result = report({ sources: [source('source-a', { processing_status: 'failed', review_completeness: 'partial', error_message: 'internal network trace' })] });
  const cell = cellFor(result);
  assert.equal(cell.state, 'unable');
  assert.doesNotMatch(cell.explanation, /internal network trace/i);
});

test('5. partial processing with accepted evidence retains evidence and adds incomplete warning', () => {
  const result = report({
    sources: [source('source-a', { review_completeness: 'partial', pages_without_text: 1 })],
    claims: [claim('claim-1', 'source-a')],
  });
  const cell = cellFor(result);
  assert.equal(cell.state, 'evidence');
  assert.ok(cell.signals.includes('Review incomplete'));
  assert.match(cell.explanation, /not fully processed/i);
});

test('6. earlier-cycle evidence is shown without inventing a conflict', () => {
  const result = report({
    claims: [claim('claim-old', 'source-a', { application_cycle: '2025-26' })],
    findings: [{ finding_id: 'finding-old', requirement_key: 'eligibility', finding_type: 'earlier_cycle', claim_ids: ['claim-old'], severity: 'high', title: 'Earlier-cycle information detected', explanation: '', recommended_action: '' }],
  });
  const cell = cellFor(result);
  assert.ok(cell.signals.includes('Earlier-cycle evidence'));
  assert.ok(!cell.signals.includes('Potential conflict'));
});

test('7. potential-conflict badges follow only existing linked claim IDs', () => {
  const result = report({
    sources: [source('source-a'), source('source-b'), source('source-c')],
    claims: [claim('claim-a', 'source-a'), claim('claim-b', 'source-b'), claim('claim-c', 'source-c')],
    findings: [{ finding_id: 'conflict-1', requirement_key: 'eligibility', finding_type: 'potential_conflict', claim_ids: ['claim-a', 'claim-b'], severity: 'high', title: 'Potential conflict', explanation: '', recommended_action: '' }],
  });
  assert.ok(cellFor(result, 'eligibility', 'source-a').signals.includes('Potential conflict'));
  assert.ok(cellFor(result, 'eligibility', 'source-b').signals.includes('Potential conflict'));
  assert.ok(!cellFor(result, 'eligibility', 'source-c').signals.includes('Potential conflict'));
});

test('8. multiple accepted claims remain inspectable in the same source cell', () => {
  const result = report({ claims: [claim('claim-1', 'source-a'), claim('claim-2', 'source-a', { subfield: 'Income limits', page_number: 2 })] });
  const cell = cellFor(result);
  assert.equal(cell.claims.length, 2);
  assert.equal(cell.canInspect, true);
});

test('9. historical report uses its own enabled requirements and source snapshot', () => {
  const historical = report({
    enabled_requirement_keys: ['eligibility'],
    requirements: [req(), req('application_deadline', ['Closing date'])],
    sources: [source('historical-source')],
    claims: [claim('historical-claim', 'historical-source')],
  });
  const currentProjectInputs = { enabled_requirement_keys: ['application_deadline'], sources: [source('newly-added-source')] };
  const model = buildSourceCoverageMap(historical);
  assert.equal(model.status, 'ready');
  if (model.status !== 'ready') return;
  assert.deepEqual(model.rows.map((item) => item.requirementKey), ['eligibility']);
  assert.deepEqual(model.sources.map((item) => item.sourceId), ['historical-source']);
  assert.ok(!model.sources.some((item) => item.sourceId === currentProjectInputs.sources[0].source_id));
});

test('10. changing current project inputs cannot mutate an old report map', () => {
  const historical = report({ sources: [source('old-source')], claims: [claim('old-claim', 'old-source')] });
  const before = buildSourceCoverageMap(historical);
  const editedCurrentInputs = { sources: [source('new-source')], enabled_requirement_keys: ['application_deadline'] };
  void editedCurrentInputs;
  const after = buildSourceCoverageMap(historical);
  assert.deepEqual(after, before);
  assert.equal(cellFor(historical, 'eligibility', 'old-source').state, 'evidence');
});

test('11. missing/deleted source detail falls back to stable claim source ID without crashing', () => {
  const result = report({ sources: [], claims: [claim('claim-orphan', 'deleted-source')] });
  const model = buildSourceCoverageMap(result);
  assert.equal(model.status, 'ready');
  if (model.status !== 'ready') return;
  assert.equal(model.sources[0].sourceId, 'deleted-source');
  assert.equal(model.sources[0].title, 'deleted-source.pdf');
  assert.equal(model.rows[0].cells[0].state, 'evidence');
  assert.ok(model.rows[0].cells[0].signals.includes('Review status unavailable'));
});

test('12. mobile disclosure and keyboard-accessible evidence controls are present', () => {
  const component = readFileSync(resolve(process.cwd(), 'src/components/SourceCoverageMap.tsx'), 'utf8');
  const styles = readFileSync(resolve(process.cwd(), 'src/styles.css'), 'utf8');
  assert.match(component, /<table className="source-coverage-table">/);
  assert.match(component, /<th scope="col"/);
  assert.match(component, /<th scope="row"/);
  assert.match(component, /<details className="source-coverage-mobile-row"/);
  assert.match(component, /<button[\s\S]*?type="button"/);
  assert.match(component, /event\.key === 'Escape'/);
  assert.match(component, /panelHeadingRef\.current\?\.focus\(\)/);
  assert.match(component, /triggerRef\.current\?\.focus\(\)/);
  assert.match(styles, /\.source-coverage-mobile/);
  assert.match(styles, /\.source-coverage-table-wrap/);
});

test('13. source-level partial coverage is shown only from mapped subfields on a complete source', () => {
  const result = report({
    requirements: [req('eligibility', ['Academic qualifications', 'Income limits', 'Age limits'])],
    claims: [claim('claim-academic', 'source-a', { subfield: 'Academic qualifications' })],
  });
  const cell = cellFor(result);
  assert.ok(cell.signals.includes('Partial coverage'));

  const incomplete = report({
    requirements: [req('eligibility', ['Academic qualifications', 'Income limits', 'Age limits'])],
    sources: [source('source-a', { review_completeness: 'partial', pages_without_text: 1 })],
    claims: [claim('claim-academic', 'source-a', { subfield: 'Academic qualifications' })],
  });
  assert.ok(!cellFor(incomplete).signals.includes('Partial coverage'));
});

test('14. unclear claim cycle is labeled without asserting an earlier-cycle warning', () => {
  const result = report({ claims: [claim('claim-unknown-cycle', 'source-a', { application_cycle: null })] });
  const cell = cellFor(result);
  assert.ok(cell.signals.includes('Cycle unclear'));
  assert.ok(!cell.signals.includes('Earlier-cycle evidence'));
});

test('15. explicit cycle-mismatch findings are shown only on their linked claim cells', () => {
  const result = report({
    sources: [source('source-a'), source('source-b')],
    claims: [
      claim('claim-a', 'source-a', { application_cycle: '2025-26' }),
      claim('claim-b', 'source-b', { application_cycle: '2024-25' }),
    ],
    findings: [{ finding_id: 'cycle-mismatch', requirement_key: 'eligibility', finding_type: 'cycle_mismatch', claim_ids: ['claim-a'], severity: 'medium', title: 'Different cycle', explanation: '', recommended_action: '' }],
  });
  assert.ok(cellFor(result, 'eligibility', 'source-a').signals.includes('Different cycle'));
  assert.ok(!cellFor(result, 'eligibility', 'source-b').signals.includes('Different cycle'));
});

test('16. missing historical processing metadata is unable to assess, not no evidence', () => {
  const result = report({
    sources: [{ source_id: 'source-a', source_name: 'source-a.pdf', source_type: 'pdf', source_url: null }],
  });
  const cell = cellFor(result);
  assert.equal(cell.state, 'unable');
  assert.ok(cell.signals.includes('Review status unavailable'));
  assert.match(cell.explanation, /does not establish that this source was successfully analyzed/i);
});

test('17. a report with no enabled requirement assessments returns a safe unavailable state', () => {
  const result = report({ enabled_requirement_keys: [], requirements: [], sources: [source('source-a')] });
  const model = buildSourceCoverageMap(result);
  assert.equal(model.status, 'unavailable');
  if (model.status === 'unavailable') assert.match(model.reason, /does not contain any enabled requirement assessments/i);
});


test('18. a ready source is not treated as having no evidence when the report does not establish a completed analysis', () => {
  const result = report({ analysis_status: 'in_progress' });
  const cell = cellFor(result);
  assert.equal(cell.state, 'unable');
  assert.match(cell.explanation, /does not establish that the relevant analysis completed successfully/i);
});

test('19. evidence with unavailable processing metadata carries a visible cautious explanation', () => {
  const result = report({
    sources: [{ source_id: 'source-a', source_name: 'source-a.pdf', source_type: 'pdf', source_url: null }],
    claims: [claim('claim-legacy', 'source-a')],
  });
  const cell = cellFor(result);
  assert.equal(cell.state, 'evidence');
  assert.ok(cell.signals.includes('Review status unavailable'));
  assert.match(cell.explanation, /does not contain enough source-processing metadata/i);
  const component = readFileSync(resolve(process.cwd(), 'src/components/SourceCoverageMap.tsx'), 'utf8');
  assert.match(component, /cell\.signals\.includes\('Review status unavailable'\)/);
});
