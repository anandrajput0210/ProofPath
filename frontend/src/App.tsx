import { useEffect, useRef, useState } from 'react';
import SourceCoverageMapView from './components/SourceCoverageMap';
import GrantlyWorkspace, { type AuditHandoff, type GrantProofWorkflow } from './components/GrantlyWorkspace';
import type { ChangeEvent, DragEvent } from 'react';
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ClipboardCheck,
  ClipboardList,
  Copy,
  Check,
  Sparkles,
  FileText,
  Fingerprint,
  Globe,
  FolderOpen,
  Trash2,
  LoaderCircle,
  Plus,
  ScanSearch,
  ShieldCheck,
  UploadCloud,
  X,
} from 'lucide-react';

type RequirementTemplate = {
  key: string;
  name: string;
  description: string;
  subfields: string[];
};

type PublicConfig = {
  gemini_configured: boolean;
  model_name: string | null;
  requirements: RequirementTemplate[];
};

export type SourceReview = {
  source_id: string;
  source_name: string;
  source_type: 'pdf' | 'url';
  source_url: string | null;
  pages_reviewed: number;
  pages_with_text: number;
  pages_without_text: number;
  review_completeness: 'complete' | 'partial';
  processing_status: 'ready' | 'failed';
  error_message: string | null;
};

export type VerifiedClaim = {
  claim_id: string;
  requirement_key: string;
  requirement_name: string;
  source_id: string;
  source_name: string;
  source_url: string | null;
  subfield: string | null;
  claim_text: string;
  page_number: number;
  quotation: string;
  validation_status: 'exact_match' | 'normalized_match';
  value_type: string;
  value: string | null;
  currency: string | null;
  unit_or_period: string | null;
  application_cycle: string | null;
  applicant_category: string | null;
  date_role: string | null;
};

export type RequirementAssessment = {
  requirement_key: string;
  requirement_name: string;
  coverage: 'evidence_found' | 'partially_answered' | 'not_identified_in_reviewed_material' | 'unable_to_assess';
  explanation: string;
  claims: VerifiedClaim[];
  subfield_assessments: SubfieldAssessment[];
  conflict_status: string;
  freshness_status: string;
  signals: string[];
};

export type SubfieldAssessment = {
  subfield: string;
  coverage: 'evidence_found' | 'not_identified_in_reviewed_material' | 'unable_to_assess';
  claim_ids: string[];
  explanation: string;
};

export type IntelligenceFinding = {
  finding_id: string;
  requirement_key: string;
  finding_type: string;
  severity: 'high' | 'medium' | 'low';
  title: string;
  explanation: string;
  claim_ids: string[];
  recommended_action: string;
};

export type VerificationTask = {
  task_id: string;
  requirement_key: string | null;
  priority: 'high' | 'medium' | 'low';
  title: string;
  reason: string;
  action: string;
  related_finding_ids: string[];
};

export type RejectedClaim = { requirement_key: string; page_number: number; reason: string; subfield?: string | null; source_id?: string | null };

export type AuditResult = {
  scholarship_name: string;
  target_application_cycle: string | null;
  applicant_category: string | null;
  enabled_requirement_keys: string[];
  sources: SourceReview[];
  review_completeness: 'complete' | 'partial';
  analysis_status: string;
  model_name: string;
  claim_count: number;
  rejected_claim_count: number;
  claims: VerifiedClaim[];
  requirements: RequirementAssessment[];
  rejected_claims: RejectedClaim[];
  findings: IntelligenceFinding[];
  verification_tasks: VerificationTask[];
  message: string;
};

type ViewState = 'setup' | 'analyzing' | 'report';
type ProjectRef = { id: string; token: string; scholarship_name: string; updated_at?: string | null };
type SavedSource = {
  id: string; source_type: 'pdf' | 'url'; source_name: string; source_url: string | null;
  pages_reviewed: number; pages_with_text: number; pages_without_text: number;
  review_completeness: string; processing_status: 'ready' | 'failed'; error_message: string | null;
};
type RunSummary = {
  id: string; status: 'queued' | 'running' | 'completed' | 'failed'; input_version: number;
  model_name: string; prompt_version: string; error_message: string | null;
  created_at: string; started_at: string | null; completed_at: string | null;
};
const PROJECT_STORAGE_KEY = 'proofpath.savedProjects.v1';
const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');
const MAX_SOURCES = 3;

function formatFileSize(bytes: number): string {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(2)} MB`;
}

function coverageLabel(coverage: RequirementAssessment['coverage']): string {
  if (coverage === 'evidence_found') return 'Evidence found';
  if (coverage === 'partially_answered') return 'Partially answered';
  if (coverage === 'unable_to_assess') return 'Unable to assess';
  return 'No validated evidence identified';
}

function getAdditionalSignals(item: RequirementAssessment, result: AuditResult): string[] {
  const signals = [...(item.signals || [])];
  const rejectedCount = result.rejected_claims.filter((claim) => claim.requirement_key === item.requirement_key).length;
  if (rejectedCount) signals.push(`${rejectedCount} candidate claim(s) excluded`);
  return [...new Set(signals)];
}


type GroupedVerificationTask = {
  key: string;
  priority: VerificationTask['priority'];
  title: string;
  reason: string;
  action: string;
  tasks: VerificationTask[];
  requirementNames: string[];
  requirementKeys: string[];
  relatedFindingIds: string[];
};

type GroupedIntelligenceFinding = {
  key: string;
  severity: IntelligenceFinding['severity'];
  title: string;
  explanation: string;
  recommendedAction: string;
  findings: IntelligenceFinding[];
  requirementNames: string[];
  claimIds: string[];
};

function groupVerificationTasks(
  tasks: VerificationTask[],
  requirements: RequirementAssessment[],
): GroupedVerificationTask[] {
  const names = new Map(requirements.map((item) => [item.requirement_key, item.requirement_name]));
  const groups = new Map<string, GroupedVerificationTask>();
  for (const task of tasks) {
    const key = [task.priority, task.title, task.reason, task.action].map((value) => value.trim().toLowerCase()).join('::');
    const group = groups.get(key) || {
      key,
      priority: task.priority,
      title: task.title,
      reason: task.reason,
      action: task.action,
      tasks: [],
      requirementNames: [],
      requirementKeys: [],
      relatedFindingIds: [],
    };
    group.tasks.push(task);
    if (task.requirement_key) {
      const name = names.get(task.requirement_key) || task.requirement_key;
      if (!group.requirementNames.includes(name)) group.requirementNames.push(name);
      if (!group.requirementKeys.includes(task.requirement_key)) group.requirementKeys.push(task.requirement_key);
    }
    for (const findingId of task.related_finding_ids || []) {
      if (!group.relatedFindingIds.includes(findingId)) group.relatedFindingIds.push(findingId);
    }
    groups.set(key, group);
  }
  const rank: Record<VerificationTask['priority'], number> = { high: 0, medium: 1, low: 2 };
  return [...groups.values()].sort((a, b) => rank[a.priority] - rank[b.priority]);
}

function groupIntelligenceFindings(
  findings: IntelligenceFinding[],
  requirements: RequirementAssessment[],
): GroupedIntelligenceFinding[] {
  const names = new Map(requirements.map((item) => [item.requirement_key, item.requirement_name]));
  const groups = new Map<string, GroupedIntelligenceFinding>();
  for (const finding of findings) {
    const key = [finding.finding_type, finding.severity, finding.title, finding.explanation, finding.recommended_action]
      .map((value) => value.trim().toLowerCase()).join('::');
    const group = groups.get(key) || {
      key,
      severity: finding.severity,
      title: finding.title,
      explanation: finding.explanation,
      recommendedAction: finding.recommended_action,
      findings: [],
      requirementNames: [],
      claimIds: [],
    };
    group.findings.push(finding);
    const name = names.get(finding.requirement_key) || finding.requirement_key;
    if (!group.requirementNames.includes(name)) group.requirementNames.push(name);
    for (const claimId of finding.claim_ids) {
      if (!group.claimIds.includes(claimId)) group.claimIds.push(claimId);
    }
    groups.set(key, group);
  }
  return [...groups.values()];
}

function VerificationTaskCard({
  group,
  onDraft,
  draftingKey,
}: {
  group: GroupedVerificationTask;
  onDraft: (requirementKey: string, findingIds: string[]) => void;
  draftingKey: string | null;
}) {
  return (
    <article className="verification-item">
      <span className={`priority-pill priority-${group.priority}`}>{group.priority}</span>
      <div>
        <div className="verification-item-heading">
          <strong>{group.title}</strong>
          {group.tasks.length > 1 && <span className="group-count">{group.tasks.length} related checks</span>}
        </div>
        <p>{group.reason}</p>
        <small>{group.action}</small>
        {group.requirementNames.length > 0 && (
          <div className="grouped-requirements"><span>Requirements:</span> {group.requirementNames.join(' · ')}</div>
        )}
        {group.requirementKeys.length > 0 && (
          <div className="inquiry-action-row">
            {group.requirementKeys.map((key) => {
              const requirementName = group.requirementNames[group.requirementKeys.indexOf(key)] || key;
              return (
                <button className="inquiry-action-button" type="button" key={key}
                  onClick={() => onDraft(key, group.relatedFindingIds)} disabled={draftingKey !== null}>
                  {draftingKey === key ? <LoaderCircle className="spin" size={13} /> : <Sparkles size={13} />}
                  {draftingKey === key ? 'Drafting…' : `Generate official inquiry draft · ${requirementName}`}
                </button>
              );
            })}
          </div>
        )}
      </div>
    </article>
  );
}

function sameKnownContextValue(a: string | null | undefined, b: string | null | undefined): boolean {
  const left = (a || '').trim().toLocaleLowerCase();
  const right = (b || '').trim().toLocaleLowerCase();
  return Boolean(left && right && left === right);
}

function sameClaimContext(a: VerifiedClaim, b: VerifiedClaim): boolean {
  if (a.value_type !== b.value_type || a.value_type === 'none' || a.value_type === 'text') return false;
  // Unknown == unknown is not evidence that two clauses apply to the same cohort or cycle.
  if (!sameKnownContextValue(a.application_cycle, b.application_cycle)) return false;
  if (!sameKnownContextValue(a.applicant_category, b.applicant_category)) return false;
  if (a.value_type === 'money' || a.value_type === 'number') {
    // Compare amounts/counts only when both sides state the same unit or payment period.
    if (!sameKnownContextValue(a.unit_or_period, b.unit_or_period)) return false;
  }
  if (a.value_type === 'money' && !sameKnownContextValue(a.currency, b.currency)) return false;
  if (a.value_type === 'date' && !sameKnownContextValue(a.date_role, b.date_role)) return false;
  return true;
}

function normalizedClaimValue(claim: VerifiedClaim): string {
  const raw = (claim.value || '').trim();
  if ((claim.value_type === 'money' || claim.value_type === 'number') && raw) {
    const numericText = raw.replace(/,/g, '').trim();
    if (/^[+-]?\d+(?:\.\d+)?$/.test(numericText)) {
      const numeric = Number(numericText);
      if (Number.isFinite(numeric)) return String(numeric);
    }
  }
  return raw.toLocaleLowerCase();
}

function comparisonStatus(claims: VerifiedClaim[]): 'potential_difference' | 'aligned' | 'context_differs' | 'manual_review' {
  const pairs: Array<{ a: VerifiedClaim; b: VerifiedClaim }> = [];
  for (let i = 0; i < claims.length; i += 1) {
    for (let j = i + 1; j < claims.length; j += 1) {
      if (claims[i].source_id !== claims[j].source_id) pairs.push({ a: claims[i], b: claims[j] });
    }
  }
  if (!pairs.length) return 'manual_review';
  const comparable = pairs.filter(({ a, b }) => Boolean(a.value && b.value) && sameClaimContext(a, b));
  if (!comparable.length) return 'context_differs';
  if (comparable.some(({ a, b }) => normalizedClaimValue(a) !== normalizedClaimValue(b))) return 'potential_difference';
  return 'aligned';
}

function VersionComparisonMatrix({ report }: { report: AuditResult }) {
  const hasMultipleSources = report.sources.length > 1;
  const rows = report.requirements.map((requirement) => ({
    requirement,
    claims: report.claims.filter((claim) => claim.requirement_key === requirement.requirement_key),
  }));
  return (
    <section className="version-matrix-section">
      <div className="section-title-row">
        <div><span className="step-label">SOURCE-TO-SOURCE REVIEW</span><h2>Version comparison matrix</h2>
          <p>Accepted, quotation-validated claims are compared side by side. A value difference is a review signal, not a confirmed contradiction.</p>
        </div>
        <span className="muted-label">{report.sources.length} source(s) · {report.claims.length} accepted claim(s)</span>
      </div>
      {!hasMultipleSources ? (
        <div className="matrix-empty"><AlertCircle size={17} /><span>Add at least two sources to compare versions. Current claims remain inspectable in Evidence.</span></div>
      ) : (
        <div className="version-matrix-wrap">
          <table className="version-matrix-table">
            <thead><tr><th>Requirement</th>{report.sources.map((source) => <th key={source.source_id}>{source.source_name}</th>)}</tr></thead>
            <tbody>{rows.map(({ requirement, claims }) => {
              const status = comparisonStatus(claims);
              const label = status === 'potential_difference' ? 'Potential difference · verify' : status === 'aligned' ? 'Comparable values align' : status === 'context_differs' ? 'Context missing or differs · not comparable' : 'Manual review';
              return (
                <tr className={status === 'potential_difference' ? 'matrix-row-warning' : ''} key={requirement.requirement_key}>
                  <th scope="row"><strong>{requirement.requirement_name}</strong><span className={`matrix-status matrix-${status}`}>{label}</span></th>
                  {report.sources.map((source) => {
                    const sourceClaims = claims.filter((claim) => claim.source_id === source.source_id);
                    return <td key={source.source_id}>
                      {sourceClaims.length ? <div className="matrix-claim-list">{sourceClaims.map((claim) => (
                        <article className="matrix-claim" key={claim.claim_id}>
                          <span className="matrix-page">{source.source_name} · p. {claim.page_number}</span>
                          <strong>{claim.value ? [claim.value, claim.currency, claim.unit_or_period].filter(Boolean).join(' · ') : (claim.subfield || 'Extracted passage')}</strong>
                          <p>{claim.claim_text}</p>
                          <blockquote>“{claim.quotation}”</blockquote>
                          <span className="matrix-context">{[claim.application_cycle, claim.applicant_category, claim.date_role].filter(Boolean).join(' · ') || 'No additional comparison context recorded'}</span>
                        </article>
                      ))}</div> : <span className="matrix-no-claim">{source.processing_status !== 'ready' ? 'Unable to assess: source processing failed' : source.review_completeness === 'partial' ? 'Review incomplete; no validated claim shown' : 'No validated evidence identified in reviewed material'}</span>}
                    </td>;
                  })}
                </tr>
              );
            })}</tbody>
          </table>
        </div>
      )}
      <p className="matrix-footnote">Only claims that passed the existing source/page quotation checks appear here. Comparisons require matching structured context; differences without matching context are not labeled conflicts. Every displayed claim retains its source page.</p>
    </section>
  );
}

function EvidenceCard({ claim }: { claim: VerifiedClaim }) {
  const interpretedValue = claim.value
    ? [claim.value, claim.currency, claim.unit_or_period].filter(Boolean).join(' · ')
    : null;

  return (
    <article className="claim-card">
      <div className="claim-title">
        <div>
          <span className="step-label">AI-EXTRACTED CLAIM · QUOTATION MATCHED</span>
          <h3>{claim.subfield || claim.requirement_name}</h3>
        </div>
        <span className="verified-pill"><ShieldCheck size={14} /> {claim.validation_status === 'exact_match' ? 'Exact quote matched' : 'Whitespace-normalized match'}</span>
      </div>
      <p className="claim-text"><span className="claim-interpretation-label">AI interpretation:</span> {claim.claim_text}</p>
      {interpretedValue && (
        <div className="claim-meta">
          <span>Extracted value · AI interpretation, not independently certified</span>
          <strong>{interpretedValue}</strong>
        </div>
      )}
      {(claim.application_cycle || claim.applicant_category || claim.date_role) && (
        <div className="claim-context">
          {claim.application_cycle && <span>Cycle: {claim.application_cycle}</span>}
          {claim.applicant_category && <span>Applicant: {claim.applicant_category}</span>}
          {claim.date_role && <span>Date role: {claim.date_role}</span>}
        </div>
      )}
      <div className="evidence-box">
        <div className="evidence-header">
          <span><ScanSearch size={15} /> SUPPORTING PASSAGE</span>
          <span>PAGE {claim.page_number}</span>
        </div>
        <blockquote>“{claim.quotation}”</blockquote>
        <div className="evidence-footer">
          <span>{claim.source_name}</span>
          <span className="exact-match">{claim.validation_status === 'exact_match' ? 'EXACT TEXT MATCH' : 'NORMALIZED TEXT MATCH'}</span>
        </div>
        {claim.source_url && <a className="source-link" href={claim.source_url} target="_blank" rel="noreferrer">Open original webpage</a>}
      </div>
    </article>
  );
}

export default function App() {
  const inputRef = useRef<HTMLInputElement>(null);
  const evidenceDisclosureRef = useRef<HTMLDetailsElement>(null);
  const [workflow, setWorkflow] = useState<GrantProofWorkflow | 'audit'>('opportunities');
  const [auditHandoff, setAuditHandoff] = useState<AuditHandoff | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [urls, setUrls] = useState<string[]>([]);
  const [urlDraft, setUrlDraft] = useState('');
  const [scholarshipName, setScholarshipName] = useState('');
  const [targetCycle, setTargetCycle] = useState('');
  const [applicantCategory, setApplicantCategory] = useState('');
  const [enabledKeys, setEnabledKeys] = useState<string[]>([]);
  const [selectedSubfields, setSelectedSubfields] = useState<Record<string, string[]>>({});
  const [result, setResult] = useState<AuditResult | null>(null);
  const [config, setConfig] = useState<PublicConfig | null>(null);
  const [configError, setConfigError] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [view, setView] = useState<ViewState>('setup');
  const [reportStale, setReportStale] = useState(false);
  const [expandedKeys, setExpandedKeys] = useState<string[]>([]);
  const [savedProjects, setSavedProjects] = useState<ProjectRef[]>([]);
  const [activeProject, setActiveProject] = useState<ProjectRef | null>(null);
  const [savedSources, setSavedSources] = useState<SavedSource[]>([]);
  const [runHistory, setRunHistory] = useState<RunSummary[]>([]);
  const [currentRunId, setCurrentRunId] = useState<string | null>(null);
  const [draftingKey, setDraftingKey] = useState<string | null>(null);
  const [draftModal, setDraftModal] = useState<{ requirementName: string; subfieldName: string | null; subject: string; body: string; hasValidatedEvidence: boolean; evidenceReferences: Array<{ source_name: string; page_number: number; quotation: string; validation_status: string }> } | null>(null);
  const [draftError, setDraftError] = useState('');
  const [draftCopied, setDraftCopied] = useState(false);

  function markInputsChanged() {
    if (result) setReportStale(true);
  }

  useEffect(() => {
    try {
      const stored = JSON.parse(localStorage.getItem(PROJECT_STORAGE_KEY) || '[]') as ProjectRef[];
      if (Array.isArray(stored)) setSavedProjects(stored.filter((item) => item && item.id && item.token));
    } catch {
      localStorage.removeItem(PROJECT_STORAGE_KEY);
    }
    let active = true;
    fetch(`${API_BASE}/api/config`)
      .then(async (response) => {
        if (!response.ok) throw new Error('Could not read API configuration.');
        return response.json() as Promise<PublicConfig>;
      })
      .then((payload) => {
        if (!active) return;
        if (!payload || !Array.isArray(payload.requirements)) throw new Error('The API returned an unexpected configuration response.');
        setConfig(payload);
        setConfigError('');
        setEnabledKeys(payload.requirements.map((item) => item.key));
        setSelectedSubfields(Object.fromEntries(payload.requirements.map((item) => [item.key, item.subfields || []])));
      })
      .catch((err: unknown) => {
        if (!active) return;
        setConfig(null);
        setConfigError(err instanceof Error ? err.message : 'Could not connect to the GrantProof API.');
      });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!draftModal) return;
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setDraftModal(null);
    };
    window.addEventListener('keydown', closeOnEscape);
    return () => window.removeEventListener('keydown', closeOnEscape);
  }, [draftModal]);

  const sourceCount = savedSources.length + files.length + urls.length;

  function addFiles(incoming: FileList | File[]) {
    const picked = Array.from(incoming);
    const invalid = picked.find((file) => file.type !== 'application/pdf' && !file.name.toLowerCase().endsWith('.pdf'));
    if (invalid) {
      setError(`${invalid.name} is not a PDF. Only PDF files are supported.`);
      return;
    }
    const remaining = MAX_SOURCES - savedSources.length - urls.length - files.length;
    if (remaining <= 0) {
      setError(`The MVP supports at most ${MAX_SOURCES} sources per audit.`);
      return;
    }
    const accepted = picked.slice(0, remaining);
    setFiles((current) => [...current, ...accepted]);
    if (accepted.length) markInputsChanged();
    setError(picked.length > remaining ? `Only ${remaining} additional source(s) could be added. The source limit is ${MAX_SOURCES}.` : '');
  }

  function onFileInput(event: ChangeEvent<HTMLInputElement>) {
    if (event.target.files) addFiles(event.target.files);
    event.target.value = '';
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (event.dataTransfer.files) addFiles(event.dataTransfer.files);
  }

  function addUrl() {
    const value = urlDraft.trim();
    if (!value) return;
    let parsed: URL;
    try { parsed = new URL(value); } catch {
      setError('Enter a complete URL, including https://.');
      return;
    }
    if (!['http:', 'https:'].includes(parsed.protocol)) {
      setError('Only HTTP and HTTPS URLs are supported.');
      return;
    }
    if (sourceCount >= MAX_SOURCES) {
      setError(`The MVP supports at most ${MAX_SOURCES} sources per audit.`);
      return;
    }
    if (urls.includes(value)) {
      setError('That URL is already in the source list.');
      return;
    }
    setUrls((current) => [...current, value]);
    markInputsChanged();
    setUrlDraft('');
    setError('');
  }

  function toggleRequirement(key: string) {
    setEnabledKeys((current) => current.includes(key) ? current.filter((item) => item !== key) : [...current, key]);
    markInputsChanged();
  }

  function toggleSubfield(key: string, subfield: string) {
    setSelectedSubfields((current) => {
      const selected = current[key] || [];
      const next = selected.includes(subfield) ? selected.filter((item) => item !== subfield) : [...selected, subfield];
      return { ...current, [key]: next };
    });
    markInputsChanged();
  }

  function storeProjectRef(reference: ProjectRef) {
    const next = [reference, ...savedProjects.filter((item) => item.id !== reference.id)].slice(0, 20);
    setSavedProjects(next);
    // MVP anonymous-project capability tokens are stored locally so a refresh can reopen saved projects.
    // Production should replace this with authenticated user sessions and server-side ownership.
    localStorage.setItem(PROJECT_STORAGE_KEY, JSON.stringify(next));
  }

  async function projectRequest(path: string, reference: ProjectRef, init: RequestInit = {}) {
    const headers = new Headers(init.headers || {});
    headers.set('X-Project-Token', reference.token);
    const response = await fetch(`${API_BASE}${path}`, { ...init, headers, credentials: 'include' });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = typeof payload.detail === 'string' ? payload.detail : `Project request failed (${response.status}).`;
      throw new Error(detail);
    }
    return payload;
  }

  async function loadAuditHandoff(reference: ProjectRef) {
    const payload = await projectRequest(`/api/projects/${reference.id}/compiled-requirements`, reference);
    if (typeof payload.scholarship_id !== 'string' || !payload.scholarship_id) {
      setAuditHandoff(null);
      return;
    }
    setAuditHandoff({
      projectId: reference.id,
      projectToken: reference.token,
      scholarshipId: payload.scholarship_id,
    });
  }

  async function refreshHistory(reference: ProjectRef) {
    const payload = await projectRequest(`/api/projects/${reference.id}/analysis-runs`, reference);
    setRunHistory(Array.isArray(payload.runs) ? payload.runs : []);
  }

  async function waitForRun(reference: ProjectRef, runId: string) {
    let runStatus = 'queued';
    for (let attempt = 0; attempt < 240; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 1250));
      const run = await projectRequest(`/api/projects/${reference.id}/analysis-runs/${runId}`, reference);
      runStatus = run.status;
      if (runStatus === 'completed') return;
      if (runStatus === 'failed') throw new Error(run.error_message || 'The saved analysis run failed.');
    }
    throw new Error('Analysis is taking longer than expected. Reopen this project to check its run status.');
  }

  async function loadSavedProject(reference: ProjectRef) {
    setBusy(true);
    setError('');
    try {
      const project = await projectRequest(`/api/projects/${reference.id}`, reference);
      const currentRef = { ...reference, scholarship_name: project.scholarship_name, updated_at: project.updated_at };
      setActiveProject(currentRef);
      storeProjectRef(currentRef);
      setScholarshipName(project.scholarship_name || '');
      setTargetCycle(project.target_application_cycle || '');
      setApplicantCategory(project.applicant_category || '');
      const requirements = Array.isArray(project.requirements) ? project.requirements : [];
      setEnabledKeys(requirements.filter((item: { enabled: boolean }) => item.enabled).map((item: { requirement_key: string }) => item.requirement_key));
      setSelectedSubfields(Object.fromEntries(requirements.map((item: { requirement_key: string; selected_subfields: string[] }) => [item.requirement_key, item.selected_subfields || []])));
      setSavedSources(project.sources || []);
      setFiles([]);
      setUrls([]);
      setUrlDraft('');
      setResult(null);
      setReportStale(false);
      setCurrentRunId(null);
      await refreshHistory(currentRef);
      let activeRunError = '';
      if (project.active_run?.id) {
        setView('analyzing');
        setCurrentRunId(project.active_run.id);
        try {
          await waitForRun(currentRef, project.active_run.id);
        } catch (runError) {
          // A failed/interrupted rerun must not hide the last successful report.
          activeRunError = runError instanceof Error ? runError.message : 'The active analysis run failed.';
        }
        await refreshHistory(currentRef);
      }
      try {
        const reportPayload = await projectRequest(`/api/projects/${reference.id}/report`, currentRef);
        setResult(reportPayload.report as AuditResult);
        setReportStale(Boolean(reportPayload.is_outdated));
        setCurrentRunId(reportPayload.run_id);
        try {
          await loadAuditHandoff(currentRef);
        } catch (handoffError) {
          setError(`The report is ready, but its opportunity link could not be loaded: ${handoffError instanceof Error ? handoffError.message : 'Unexpected response.'}`);
        }
        setView('report');
        if (activeRunError) setError(`${activeRunError} The last successful report is still available below.`);
      } catch {
        setView('setup');
        if (activeRunError) setError(activeRunError);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not open the saved project.');
    } finally {
      setBusy(false);
    }
  }

  async function viewHistoricalReport(runId: string) {
    if (!activeProject) return;
    setBusy(true);
    try {
      const payload = await projectRequest(`/api/projects/${activeProject.id}/analysis-runs/${runId}/report`, activeProject);
      setResult(payload.report as AuditResult);
      setCurrentRunId(runId);
      setReportStale(Boolean(payload.is_outdated));
      try {
        await loadAuditHandoff(activeProject);
      } catch (handoffError) {
        setError(`The report is ready, but its opportunity link could not be loaded: ${handoffError instanceof Error ? handoffError.message : 'Unexpected response.'}`);
      }
      setView('report');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not load the selected report.');
    } finally {
      setBusy(false);
    }
  }

  async function removeSavedSource(sourceId: string) {
    if (!activeProject) return;
    try {
      await projectRequest(`/api/projects/${activeProject.id}/sources/${sourceId}`, activeProject, { method: 'DELETE' });
      setSavedSources((current) => current.filter((source) => source.id !== sourceId));
      markInputsChanged();
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not remove the saved source.');
    }
  }

  async function deleteSavedProject(reference: ProjectRef) {
    if (!window.confirm(`Delete saved project “${reference.scholarship_name}” and its sources/reports from the database? This cannot be undone.`)) return;
    try {
      await projectRequest(`/api/projects/${reference.id}`, reference, { method: 'DELETE' });
      const next = savedProjects.filter((item) => item.id !== reference.id);
      setSavedProjects(next);
      localStorage.setItem(PROJECT_STORAGE_KEY, JSON.stringify(next));
      if (activeProject?.id === reference.id) startNewProject();
      setError('');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not delete the saved project.');
    }
  }

  function startNewProject() {
    setActiveProject(null);
    setSavedSources([]);
    setFiles([]);
    setUrls([]);
    setUrlDraft('');
    setResult(null);
    setRunHistory([]);
    setCurrentRunId(null);
    setReportStale(false);
    setAuditHandoff(null);
    setError('');
    setScholarshipName('');
    setTargetCycle('');
    setApplicantCategory('');
    setView('setup');
    if (config) {
      setEnabledKeys(config.requirements.map((item) => item.key));
      setSelectedSubfields(Object.fromEntries(config.requirements.map((item) => [item.key, item.subfields || []])));
    }
  }

  async function audit() {
    if (!scholarshipName.trim()) {
      setError('Enter the scholarship name before starting the audit.');
      return;
    }
    if (sourceCount === 0) {
      setError('Add at least one PDF or public webpage URL to this saved project.');
      return;
    }
    if (enabledKeys.length === 0) {
      setError('Enable at least one application requirement in the checklist.');
      return;
    }
    setBusy(true);
    setError('');
    setView('analyzing');
    let reference = activeProject;
    try {
      const projectInput = {
        scholarship_name: scholarshipName.trim(),
        target_application_cycle: targetCycle.trim() || null,
        applicant_category: applicantCategory.trim() || null,
        enabled_requirement_keys: enabledKeys,
        selected_subfields: selectedSubfields,
      };
      if (!reference) {
        const authResponse = await fetch(`${API_BASE}/api/auth/me`, { credentials: 'include' });
        let csrfToken = '';
        if (authResponse.ok) {
          const authPayload = await authResponse.json() as { csrf_token?: unknown };
          if (typeof authPayload.csrf_token !== 'string' || !authPayload.csrf_token) {
            throw new Error('Could not retrieve the CSRF token for the authenticated project request.');
          }
          csrfToken = authPayload.csrf_token;
        } else if (authResponse.status !== 401) {
          throw new Error(`Could not verify the current session (HTTP ${authResponse.status}).`);
        }
        const createResponse = await fetch(`${API_BASE}/api/projects`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            ...(csrfToken ? { 'X-CSRF-Token': csrfToken } : {}),
          },
          credentials: 'include',
          body: JSON.stringify(projectInput),
        });
        const createPayload = await createResponse.json().catch(() => ({}));
        if (!createResponse.ok) throw new Error(typeof createPayload.detail === 'string' ? createPayload.detail : 'Could not create the saved project.');
        reference = {
          id: createPayload.project.id,
          token: createPayload.access_token,
          scholarship_name: createPayload.project.scholarship_name,
          updated_at: createPayload.project.updated_at,
        } as ProjectRef;
        setActiveProject(reference);
        storeProjectRef(reference);
      } else {
        await projectRequest(`/api/projects/${reference.id}`, reference, {
          method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(projectInput),
        });
        reference = { ...reference, scholarship_name: scholarshipName.trim() };
        setActiveProject(reference);
        storeProjectRef(reference);
      }

      if (files.length > 0 || urls.length > 0) {
        const sourceBody = new FormData();
        sourceBody.append('urls_json', JSON.stringify(urls));
        files.forEach((file) => sourceBody.append('files', file));
        const sourcePayload = await projectRequest(`/api/projects/${reference.id}/sources`, reference, { method: 'POST', body: sourceBody });
        setSavedSources((current) => [...current, ...(sourcePayload.sources || [])]);
        setFiles([]);
        setUrls([]);
      }

      const started = await projectRequest(`/api/projects/${reference.id}/analysis-runs`, reference, { method: 'POST' });
      const runId = started.run_id as string;
      setCurrentRunId(runId);
      try {
        await waitForRun(reference, runId);
      } catch (runError) {
        throw new Error(`${runError instanceof Error ? runError.message : 'Analysis failed.'} Your previous completed report, if any, remains saved.`);
      }

      const reportPayload = await projectRequest(`/api/projects/${reference.id}/analysis-runs/${runId}/report`, reference);
      const nextResult = reportPayload.report as AuditResult;
      setResult(nextResult);
      setReportStale(Boolean(reportPayload.is_outdated));
      const unresolvedKeys = nextResult.requirements
        .filter((item) => item.coverage !== 'evidence_found' || nextResult.rejected_claims.some((claim) => claim.requirement_key === item.requirement_key))
        .map((item) => item.requirement_key);
      setExpandedKeys(unresolvedKeys.length > nextResult.requirements.length / 2 ? [] : unresolvedKeys);
      await refreshHistory(reference);
      const projectPayload = await projectRequest(`/api/projects/${reference.id}`, reference);
      setSavedSources(projectPayload.sources || []);
      try {
        await loadAuditHandoff(reference);
      } catch (handoffError) {
        setError(`The audit report is ready, but its opportunity link could not be loaded: ${handoffError instanceof Error ? handoffError.message : 'Unexpected response.'}`);
      }
      setView('report');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unexpected error while contacting the GrantProof API.');
      setView(result ? 'report' : 'setup');
      if (reference) {
        try { await refreshHistory(reference); } catch { /* Keep the analysis error visible. */ }
      }
    } finally {
      setBusy(false);
    }
  }

  async function generateInquiryDraft(requirementKey: string, findingIds: string[] = [], subfieldName: string | null = null) {
    if (!activeProject || !currentRunId) {
      setDraftError('This report is not linked to a saved analysis run. Open a saved report before generating an inquiry.');
      return;
    }
    setDraftingKey(requirementKey);
    setDraftError('');
    setDraftCopied(false);
    try {
      const payload = await projectRequest(
        `/api/projects/${activeProject.id}/analysis-runs/${currentRunId}/inquiry-draft`,
        activeProject,
        { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ requirement_key: requirementKey, finding_ids: findingIds, subfield: subfieldName }) },
      );
      setDraftModal({
        requirementName: payload.requirement_name || requirementKey,
        subfieldName: payload.subfield_name || subfieldName,
        subject: payload.subject,
        body: payload.body,
        hasValidatedEvidence: payload.has_validated_evidence === true,
        evidenceReferences: payload.evidence_references || [],
      });
    } catch (err) {
      setDraftError(err instanceof Error ? err.message : 'Could not generate the inquiry draft.');
    } finally {
      setDraftingKey(null);
    }
  }

  async function copyInquiryDraft() {
    if (!draftModal) return;
    const text = `Subject: ${draftModal.subject}\n\n${draftModal.body}`;
    try {
      await navigator.clipboard.writeText(text);
      setDraftCopied(true);
    } catch {
      setDraftError('Clipboard access was blocked. Select and copy the draft text manually.');
    }
  }

  const metrics = result ? {
    analyzedSources: result.sources.filter((source) => source.processing_status === 'ready').length,
    fullyReviewedSources: result.sources.filter((source) => source.processing_status === 'ready' && source.review_completeness === 'complete' && source.pages_without_text === 0).length,
    incompleteSources: result.sources.filter((source) => source.processing_status !== 'ready' || source.review_completeness === 'partial' || source.pages_without_text > 0),
    requirementsWithEvidence: result.requirements.filter((item) => item.coverage === 'evidence_found' || item.coverage === 'partially_answered').length,
    requirementsNeedingVerification: result.requirements.filter((item) => item.coverage !== 'evidence_found').length,
    matchedQuotations: result.claims.length,
  } : null;
  const verificationItems = result?.verification_tasks || [];
  const groupedVerificationItems = result ? groupVerificationTasks(verificationItems, result.requirements) : [];
  const groupedFindings = result ? groupIntelligenceFindings(result.findings || [], result.requirements) : [];
  const visibleVerificationGroups = groupedVerificationItems.slice(0, 3);
  const remainingVerificationGroups = groupedVerificationItems.slice(3);
  const findingsClaimCount = groupedFindings.reduce((total, item) => total + item.claimIds.length, 0);

  return (
    <main className="shell">
      <header className="app-header">
        <a className="brand" href="#top" aria-label="GrantProof home" onClick={(event) => { event.preventDefault(); setWorkflow('opportunities'); }}><span className="brand-mark"><Fingerprint size={21} /></span> GrantProof<span className="brand-dot">.</span></a>
        <nav className="workflow-nav" aria-label="Primary workflows">
          <button type="button" aria-current={workflow === 'opportunities' ? 'page' : undefined} className={workflow === 'opportunities' ? 'is-active' : ''} onClick={() => setWorkflow('opportunities')}><FileText size={15} />Opportunities</button>
          <button type="button" aria-current={workflow === 'audit' ? 'page' : undefined} className={workflow === 'audit' ? 'is-active' : ''} onClick={() => setWorkflow('audit')}><ScanSearch size={15} />Audit New</button>
          <button type="button" aria-current={workflow === 'applications' ? 'page' : undefined} className={workflow === 'applications' ? 'is-active' : ''} onClick={() => setWorkflow('applications')}><ClipboardCheck size={15} />Application Tracker</button>
          <button type="button" aria-current={workflow === 'profile' ? 'page' : undefined} className={workflow === 'profile' ? 'is-active' : ''} onClick={() => setWorkflow('profile')}><ShieldCheck size={15} />Profile &amp; Documents</button>
        </nav>
        <div className="nav-right" aria-live="polite">
          <span className="nav-label">
            <span className={`live-dot ${config?.gemini_configured ? '' : 'offline-dot'}`} />
            {configError ? 'API UNAVAILABLE' : config === null ? 'API CONNECTION · CHECKING' : config.gemini_configured ? 'AUDIT READY' : 'AUDIT NOT CONFIGURED'}
          </span>
        </div>
      </header>

      {configError && <div className="error-panel app-config-error" role="alert"><AlertCircle size={18} /><div><strong>Could not load service configuration</strong><p>{configError} Confirm that the API is running, then refresh this page.</p></div></div>}
      {config && !config.gemini_configured && <div className="setup-panel app-config-warning" role="status"><strong>Audits are not configured yet.</strong><p>The account and opportunity workflows remain available. Add the required AI key to the backend configuration to run an audit.</p></div>}

      {workflow !== 'audit' ? <GrantlyWorkspace workflow={workflow} onWorkflowChange={setWorkflow} handoff={auditHandoff} /> : <>
      {view !== 'report' && <section className="hero" id="top">
        <div className="eyebrow"><span className="eyebrow-line" /> AUDIT NEW / SOURCE-BASED SCHOLARSHIP REVIEW</div>
        <h1>Know what the<br /><span>documents actually say.</span></h1>
        <p className="hero-copy">Compare up to three selected sources against an editable scholarship checklist. Every accepted claim is tied to the exact source and page that supports it.</p>
      </section>}

      {view === 'setup' && <section className="workspace">
        {savedProjects.length > 0 && <section className="saved-projects-panel">
          <div className="section-title-row"><div><span className="step-label">SAVED WORKSPACES</span><h2>Continue a research project</h2><p>Projects and completed reports are stored in your configured database. Access tokens are held in this browser.</p></div><button className="secondary-button" type="button" onClick={startNewProject}><Plus size={15} /> New project</button></div>
          <div className="saved-project-list">
            {savedProjects.map((project) => <article className="saved-project-card" key={project.id}>
              <FolderOpen size={17} />
              <div><strong>{project.scholarship_name}</strong><small>{project.updated_at ? new Date(project.updated_at).toLocaleString() : 'Saved project'} · private browser access</small></div>
              <button className="secondary-button" type="button" onClick={() => loadSavedProject(project)} disabled={busy}>Open</button>
              <button className="text-button saved-project-delete" type="button" onClick={() => deleteSavedProject(project)} disabled={busy} aria-label={`Delete ${project.scholarship_name}`}><Trash2 size={14} /> Delete</button>
            </article>)}
          </div>
        </section>}
        <div className="section-heading">
          <div><span className="step-label">01 / SCHOLARSHIP CONTEXT</span><h2>Define the application you are researching</h2></div>
          <div className="secure-label"><ShieldCheck size={15} /> Key stays on your backend</div>
        </div>
        <div className="context-grid">
          <label className="field-label context-wide">Scholarship name <span>Required</span>
            <input value={scholarshipName} onChange={(event) => { setScholarshipName(event.target.value); markInputsChanged(); }} maxLength={200} placeholder="e.g. National Merit Scholarship" />
          </label>
          <label className="field-label">Target application cycle <span>Optional</span>
            <input value={targetCycle} onChange={(event) => { setTargetCycle(event.target.value); markInputsChanged(); }} maxLength={80} placeholder="e.g. 2026–27 or Unknown" />
          </label>
          <label className="field-label">Applicant category <span>Optional</span>
            <input value={applicantCategory} onChange={(event) => { setApplicantCategory(event.target.value); markInputsChanged(); }} maxLength={120} placeholder="e.g. Undergraduate, Karnataka" />
          </label>
        </div>

        <div className="section-heading source-heading">
          <div><span className="step-label">02 / SOURCE REVIEW</span><h2>Add source material</h2></div>
          <span className="muted-label">{sourceCount} / {MAX_SOURCES} sources selected</span>
        </div>
        <div className={`dropzone ${files.length ? 'has-file' : ''}`} onDragOver={(event) => event.preventDefault()} onDrop={onDrop}>
          <input ref={inputRef} type="file" accept="application/pdf,.pdf" multiple hidden onChange={onFileInput} />
          <div className="upload-icon"><UploadCloud size={24} /></div>
          <h3>Drop scholarship PDFs here</h3>
          <p>Text-based PDF · Maximum 10 MB and 30 pages per PDF</p>
          <button className="secondary-button" onClick={() => inputRef.current?.click()} type="button" disabled={sourceCount >= MAX_SOURCES}>Choose PDF files</button>
        </div>
        <div className="url-entry">
          <label className="field-label">Public webpage URL <span>HTTP/HTTPS only · redirects blocked</span>
            <div className="url-input-row"><input value={urlDraft} onChange={(event) => setUrlDraft(event.target.value)} onKeyDown={(event) => { if (event.key === 'Enter') { event.preventDefault(); addUrl(); } }} placeholder="https://official-scholarship-website.gov.in/..." /><button className="secondary-button add-url-button" type="button" onClick={addUrl} disabled={!urlDraft.trim() || sourceCount >= MAX_SOURCES}><Plus size={16} /> Add URL</button></div>
          </label>
        </div>
        {(savedSources.length > 0 || files.length > 0 || urls.length > 0) && (
          <div className="selected-sources">
            {savedSources.map((source) => (
              <div className="selected-source" key={source.id}>
                {source.source_type === 'url' ? <Globe size={15} /> : <FileText size={15} />}
                <span>{source.source_name}<small>{source.processing_status === 'ready' ? `${source.pages_with_text} page(s) with text · saved source` : `Source failed · ${source.error_message || 'Could not be processed'}`}</small></span>
                <button type="button" aria-label={`Remove saved source ${source.source_name}`} onClick={() => removeSavedSource(source.id)}><X size={15} /></button>
              </div>
            ))}
            {files.map((file, index) => (
              <div className="selected-source" key={`${file.name}-${index}`}><FileText size={15} /><span>{file.name}<small>{formatFileSize(file.size)} · PDF</small></span><button type="button" aria-label={`Remove ${file.name}`} onClick={() => { setFiles((current) => current.filter((_, i) => i !== index)); markInputsChanged(); }}><X size={15} /></button></div>
            ))}
            {urls.map((url) => (
              <div className="selected-source" key={url}><Globe size={15} /><span>{url}<small>Public webpage URL</small></span><button type="button" aria-label="Remove URL" onClick={() => { setUrls((current) => current.filter((item) => item !== url)); markInputsChanged(); }}><X size={15} /></button></div>
            ))}
          </div>
        )}
        <p className="privacy-note source-note"><FileText size={15} /> Scanned/image-only PDFs are not supported. Only public HTTP/HTTPS URLs are fetched; private-network addresses and redirects are blocked. PDF binaries are not retained; extracted page text is saved for reruns.</p>
        {activeProject && <p className="privacy-note source-note"><ShieldCheck size={15} /> Editing a saved project changes its version. Its previous report stays available but is marked outdated until a new run completes. Keep this browser's project access token private.</p>}

        <div className="section-heading checklist-heading">
          <div><span className="step-label">03 / EDITABLE CHECKLIST</span><h2>Choose what to verify</h2></div>
          <span className="muted-label">{enabledKeys.length} requirements enabled</span>
        </div>
        <div className="checklist-intro"><ClipboardList size={16} /> Suggested checklist template. Enable requirements and select the subfields relevant to this application before analysis.</div>
        <div className="requirement-editor">
          {(config?.requirements || []).map((item) => {
            const enabled = enabledKeys.includes(item.key);
            return (
              <section className={`requirement-editor-row ${enabled ? 'is-enabled' : ''}`} key={item.key}>
                <label className="requirement-toggle"><input type="checkbox" checked={enabled} onChange={() => toggleRequirement(item.key)} /><span><strong>{item.name}</strong><small>{item.description}</small></span></label>
                {enabled && <div className="subfield-options">{item.subfields.map((subfield) => <label key={subfield}><input type="checkbox" checked={(selectedSubfields[item.key] || []).includes(subfield)} onChange={() => toggleSubfield(item.key, subfield)} />{subfield}</label>)}</div>}
              </section>
            );
          })}
        </div>

        {reportStale && result && (
          <div className="stale-panel"><AlertTriangle size={17} /><div><strong>Inputs changed since the previous report.</strong><p>Existing findings do not reflect your current sources or checklist. Rerun the audit to update them.</p><button type="button" className="text-button" onClick={() => setView('report')}>View previous report (outdated)</button></div></div>
        )}
        {!reportStale && result && <div className="previous-report-note"><span>A previous report is available.</span><button type="button" className="text-button" onClick={() => setView('report')}>Return to report</button></div>}

        <div className="action-row audit-action-row">
          <div className="privacy-note"><ShieldCheck size={15} /> Source text is sent to Gemini for claim extraction.</div>
          <button className="primary-button" disabled={busy || !config?.gemini_configured || !scholarshipName.trim() || sourceCount === 0 || enabledKeys.length === 0} onClick={audit}>
            {busy ? <><LoaderCircle className="spin" size={17} /> Auditing selected sources</> : <>{result ? 'Rerun scholarship audit' : 'Start scholarship audit'} <ArrowRight size={17} /></>}
          </button>
        </div>

        {error && <div className="error-panel"><AlertCircle size={18} /><div><strong>Audit could not be completed</strong><p>{error}</p></div></div>}
      </section>}

      {view === 'analyzing' && <section className="workspace analyzing-state" aria-live="polite">
        <div className="analyzing-icon"><LoaderCircle className="spin" size={30} /></div>
        <span className="step-label">ANALYSIS IN PROGRESS</span>
        <h2>Reviewing your selected sources</h2>
        <p>GrantProof is extracting claims, checking source and page references, and matching supporting quotations. This may take a little while.</p>
        <div className="analysis-steps"><span><CheckCircle2 size={15} /> Source selection received</span><span><LoaderCircle className="spin" size={15} /> Claim extraction and evidence checks</span><span><ClipboardCheck size={15} /> Requirement report preparation</span></div>
      </section>}

      {view === 'report' && result && metrics && <section className="report-layout" aria-live="polite">
        <div className="report-header">
          <div>
            <span className="step-label">04 / AUDIT REPORT</span>
            <h1>{result.scholarship_name}</h1>
            <p>{[result.target_application_cycle, result.applicant_category].filter(Boolean).join(' · ') || 'Application cycle and applicant category not specified'}</p>
          </div>
          <div className="report-header-actions">
            <button className="secondary-button" type="button" onClick={() => setView('setup')}><ArrowLeft size={15} /> Edit inputs</button>
            {auditHandoff?.projectId === activeProject?.id && <button className="secondary-button" type="button" onClick={() => setWorkflow('opportunities')}>View opportunity</button>}
            <button className="secondary-button" type="button" onClick={startNewProject}><Plus size={15} /> New project</button>
            <button className="primary-button" type="button" onClick={audit} disabled={busy}><LoaderCircle className={busy ? 'spin' : ''} size={15} /> Rerun audit</button>
          </div>
        </div>

        {reportStale && <div className="stale-panel report-stale"><AlertTriangle size={17} /><div><strong>Inputs changed since this report was generated.</strong><p>This report is outdated and does not reflect your current sources or checklist. Rerun the audit to refresh it.</p><button type="button" className="text-button" onClick={audit}>Rerun with current inputs</button></div></div>}

        {metrics.incompleteSources.length > 0 || result.rejected_claims.length > 0 ? (
          <div className="review-warning">
            <div className="warning-title"><AlertTriangle size={17} /><strong>Review warnings</strong></div>
            {metrics.incompleteSources.map((source) => (
              <p key={source.source_id}><strong>{source.source_name}:</strong> {source.processing_status !== 'ready' ? (source.error_message || 'The source could not be analyzed.') : `${source.pages_without_text} of ${source.pages_reviewed} page(s) did not yield selectable text. Findings are limited to extracted text.`}</p>
            ))}
            {result.rejected_claims.length > 0 && <p><strong>{result.rejected_claims.length} candidate claim(s) excluded.</strong> Their source, page or quotation did not pass evidence validation. See the rejected-claim details below.</p>}
          </div>
        ) : (
          <div className="review-success"><CheckCircle2 size={16} /><span>All selected sources were successfully analyzed. This does not establish that the sources are authoritative or that the requirements are complete.</span></div>
        )}

        <div className="report-overview">
          <div className="overview-card"><span>Sources successfully analyzed</span><strong>{metrics.analyzedSources} <small>/ {result.sources.length}</small></strong><em>{metrics.fullyReviewedSources} fully reviewed</em></div>
          <div className="overview-card"><span>Quotations matched to source text</span><strong>{metrics.matchedQuotations}</strong><em>Matched on the cited source page</em></div>
          <div className="overview-card"><span>Requirements with some evidence</span><strong>{metrics.requirementsWithEvidence} <small>/ {result.enabled_requirement_keys.length}</small></strong><em>Evidence presence does not establish completeness</em></div>
          <div className="overview-card"><span>Requirements needing verification</span><strong>{metrics.requirementsNeedingVerification}</strong><em>Potential gaps or incomplete assessment</em></div>
        </div>

        <section className="executive-summary" aria-label="Audit summary">
          <div>
            <span className="step-label">DECISION SNAPSHOT</span>
            <h2>What needs attention</h2>
            <p>
              {metrics.requirementsWithEvidence} of {result.enabled_requirement_keys.length} requirements have at least some supporting evidence;
              {' '}{metrics.requirementsNeedingVerification} still need verification. This review covers only the selected material and does not certify eligibility or completeness.
            </p>
          </div>
          <div className="snapshot-tags">
            <span>{groupedFindings.length} distinct {groupedFindings.length === 1 ? 'finding pattern' : 'finding patterns'}</span>
            <span>{groupedVerificationItems.length} {groupedVerificationItems.length === 1 ? 'action group' : 'action groups'}</span>
          </div>
        </section>

        <section className="verification-section priority-actions-section" aria-labelledby="verification-title">
          <div className="section-title-row">
            <div><span className="step-label">NEXT ACTIONS</span><h2 id="verification-title">Verification checklist</h2><p>Repeated checks are grouped together. Every generated task remains represented below.</p></div>
            <span className="muted-label">{verificationItems.length} checks · {groupedVerificationItems.length} groups</span>
          </div>
          {visibleVerificationGroups.length > 0 ? <div className="verification-list">
            {visibleVerificationGroups.map((group) => <VerificationTaskCard key={group.key} group={group} onDraft={generateInquiryDraft} draftingKey={draftingKey} />)}
          </div> : <div className="verification-empty"><CheckCircle2 size={17} /><div><strong>No unresolved review items were produced.</strong><p>This does not certify scholarship completeness, applicant eligibility or source authority. Verify material requirements against official guidance before applying.</p></div></div>}
          {remainingVerificationGroups.length > 0 && (
            <details className="more-actions-disclosure">
              <summary>Show {remainingVerificationGroups.length} more action group(s) ({remainingVerificationGroups.reduce((total, group) => total + group.tasks.length, 0)} checks)</summary>
              <div className="verification-list more-verification-list">
                {remainingVerificationGroups.map((group) => <VerificationTaskCard key={group.key} group={group} onDraft={generateInquiryDraft} draftingKey={draftingKey} />)}
              </div>
            </details>
          )}
        </section>

        <details className="report-disclosure">
          <summary>
            <span><strong>Source review and run history</strong><small>{result.sources.length} selected {result.sources.length === 1 ? 'source' : 'sources'} · {runHistory.length} saved {runHistory.length === 1 ? 'run' : 'runs'}</small></span>
            <ChevronDown size={18} aria-hidden="true" />
          </summary>
          <div className="report-disclosure-content">
            <section className="source-review-section">
              <div className="section-title-row"><div><span className="step-label">SOURCE REVIEW</span><h2>What was analyzed</h2></div><span className={result.review_completeness === 'complete' ? 'status-pill' : 'status-pill partial-pill'}>{result.review_completeness === 'complete' ? 'Complete review' : 'Incomplete review'}</span></div>
              <div className="source-review-list">
                {result.sources.map((source) => {
                  const partial = source.processing_status === 'ready' && (source.review_completeness === 'partial' || source.pages_without_text > 0);
                  return <div className="source-review-item" key={source.source_id}>
                    <div className="source-review-icon">{source.source_type === 'pdf' ? <FileText size={16} /> : <Globe size={16} />}</div>
                    <div className="source-review-content"><strong>{source.source_name}</strong><small>{source.source_type.toUpperCase()} · {source.pages_with_text} page(s) with text / {source.pages_reviewed} reviewed</small>{source.source_url && <a href={source.source_url} target="_blank" rel="noreferrer">Open source</a>}{source.error_message && <em>{source.error_message}</em>}</div>
                    <span className={source.processing_status === 'ready' && !partial ? 'status-pill' : 'status-pill partial-pill'}>{source.processing_status !== 'ready' ? 'Failed' : partial ? 'Partially analyzed' : 'Analyzed'}</span>
                  </div>;
                })}
              </div>
            </section>

            {activeProject && <section className="run-history-section">
              <div className="section-title-row"><div><span className="step-label">PERSISTED ANALYSIS HISTORY</span><h2>Previous audit runs</h2><p>Completed reports remain available even when a newer run fails or project inputs change.</p></div><span className="muted-label">{runHistory.length} run(s)</span></div>
              <div className="run-history-list">
                {runHistory.map((run) => <article className={`run-history-item ${run.id === currentRunId ? 'is-current' : ''}`} key={run.id}>
                  <div><strong>{new Date(run.created_at).toLocaleString()}</strong><small>{run.model_name} · {run.prompt_version} · version {run.input_version}</small></div>
                  <span className={`status-pill ${run.status === 'completed' ? '' : 'partial-pill'}`}>{run.status}</span>
                  {run.status === 'completed' && <button className="text-button" type="button" onClick={() => viewHistoricalReport(run.id)} disabled={busy}>{run.id === currentRunId ? 'Viewing' : 'View report'}</button>}
                  {run.status === 'failed' && run.error_message && <small className="run-error">{run.error_message}</small>}
                </article>)}
              </div>
            </section>}
          </div>
        </details>

        <details className="report-disclosure">
          <summary>
            <span><strong>Side-by-side version comparison</strong><small>{result.sources.length} {result.sources.length === 1 ? 'source' : 'sources'} · {result.claims.length} accepted {result.claims.length === 1 ? 'claim' : 'claims'} · page-linked</small></span>
            <ChevronDown size={18} aria-hidden="true" />
          </summary>
          <div className="report-disclosure-content">
            <VersionComparisonMatrix report={result} />
          </div>
        </details>

        {groupedFindings.length > 0 && <details className="report-disclosure">
          <summary>
            <span><strong>Technical findings and comparison signals</strong><small>{groupedFindings.length} distinct pattern(s) · {findingsClaimCount} linked claim reference(s)</small></span>
            <ChevronDown size={18} aria-hidden="true" />
          </summary>
          <div className="report-disclosure-content">
            <section className="intelligence-findings-section">
              <div className="section-title-row"><div><span className="step-label">RULE-BASED INTELLIGENCE</span><h2>Comparison and cycle signals</h2><p>Repeated findings are grouped by matching type, context and recommended action. Context mismatches are not confirmed contradictions.</p></div><span className="muted-label">{result.findings.length} records</span></div>
              <div className="intelligence-findings-list">
                {groupedFindings.map((finding) => <article className="intelligence-finding" key={finding.key}>
                  <div className="finding-heading"><strong>{finding.title}</strong><div className="finding-group-meta">{finding.findings.length > 1 && <span className="group-count">{finding.findings.length} related records</span>}<span className={`priority-pill priority-${finding.severity}`}>{finding.severity}</span></div></div>
                  <p>{finding.explanation}</p>
                  <small>{finding.recommendedAction}</small>
                  {finding.requirementNames.length > 0 && <div className="finding-requirements"><strong>Affected requirements:</strong> {finding.requirementNames.join(' · ')}</div>}
                  {finding.claimIds.length > 0 && <div className="finding-evidence-links">Related source passages: {finding.claimIds.map((id) => {
                    const claim = result.claims.find((item) => item.claim_id === id);
                    return claim ? <span key={id}>{claim.source_name} · p.{claim.page_number}</span> : null;
                  })}</div>}
                </article>)}
              </div>
            </section>
          </div>
        </details>}

        <details className="report-disclosure">
          <summary>
            <span><strong>Coverage map and requirement breakdown</strong><small>{result.requirements.length} requirements across {result.sources.length} source(s)</small></span>
            <ChevronDown size={18} aria-hidden="true" />
          </summary>
          <div className="report-disclosure-content coverage-disclosure-content">
            <SourceCoverageMapView
              report={result}
              renderEvidence={(claim: VerifiedClaim) => <EvidenceCard key={claim.claim_id} claim={claim} />}
            />

            <section className="requirement-summary-section">
              <div className="section-title-row"><div><span className="step-label">REQUIREMENT SUMMARY</span><h2>Application coverage</h2><p>Coverage reflects the selected subfields; evidence presence is not a completeness certification.</p></div><span className="muted-label">{result.requirements.length} enabled requirements</span></div>
              <div className="summary-table-wrap">
                <table className="requirement-summary-table">
                  <thead><tr><th>Requirement</th><th>Coverage</th><th>Additional signals</th><th>Evidence count</th><th>Inspect</th></tr></thead>
                  <tbody>
                    {result.requirements.map((item) => {
                      const signals = getAdditionalSignals(item, result);
                      return <tr key={item.requirement_key}>
                        <td>{item.requirement_name}</td>
                        <td><span className={`coverage-badge coverage-${item.coverage}`}>{coverageLabel(item.coverage)}</span></td>
                        <td><div className="signal-list">{signals.length ? signals.map((signal) => <span key={signal} className="signal-pill">{signal}</span>) : <span className="table-muted">No additional signal in this run</span>}</div></td>
                        <td className="count-cell">{item.claims.length}</td>
                        <td><button className="inspect-link inspect-button" type="button" onClick={() => {
                          setExpandedKeys((current) => current.includes(item.requirement_key) ? current : [...current, item.requirement_key]);
                          if (evidenceDisclosureRef.current) evidenceDisclosureRef.current.open = true;
                          window.requestAnimationFrame(() => document.getElementById(`evidence-accordion-${item.requirement_key}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' }));
                        }}>Open evidence</button></td>
                      </tr>;
                    })}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        </details>

        <details className="report-disclosure evidence-disclosure" id="evidence-details" ref={evidenceDisclosureRef}>
          <summary>
            <span><strong>Evidence and source quotations</strong><small>{result.claims.length} validated {result.claims.length === 1 ? 'quotation' : 'quotations'} · {result.requirements.length} {result.requirements.length === 1 ? 'requirement' : 'requirements'}</small></span>
            <ChevronDown size={18} aria-hidden="true" />
          </summary>
          <div className="report-disclosure-content">
            <section className="evidence-section">
              <div className="section-title-row evidence-section-heading"><div><span className="step-label">SOURCE-BACKED FINDINGS</span><h2>Inspectable evidence</h2><p>Open a requirement to inspect its quotation, page reference and validation result.</p></div><div className="expand-controls"><button className="text-button" type="button" onClick={() => setExpandedKeys(result.requirements.map((item) => item.requirement_key))}>Expand all</button><button className="text-button" type="button" onClick={() => setExpandedKeys([])}>Collapse all</button></div></div>
              <nav className="requirement-jump-nav" aria-label="Jump to requirement">
                {result.requirements.map((item) => <a key={item.requirement_key} href={`#evidence-accordion-${item.requirement_key}`} onClick={() => setExpandedKeys((current) => current.includes(item.requirement_key) ? current : [...current, item.requirement_key])}>{item.requirement_name}</a>)}
              </nav>
              <div className="coverage-list">
                {result.requirements.map((item) => {
                  const signals = getAdditionalSignals(item, result);
                  const expanded = expandedKeys.includes(item.requirement_key);
                  return <details id={`evidence-accordion-${item.requirement_key}`} className="coverage-row evidence-accordion" key={item.requirement_key} open={expanded} onToggle={(event) => {
                    const isOpen = event.currentTarget.open;
                    setExpandedKeys((current) => isOpen
                      ? (current.includes(item.requirement_key) ? current : [...current, item.requirement_key])
                      : current.filter((key) => key !== item.requirement_key));
                  }}>
                    <summary>
                      <div className="accordion-summary">
                        <div className="accordion-main"><strong>{item.requirement_name}</strong><span className={`coverage-badge coverage-${item.coverage}`}>{coverageLabel(item.coverage)}</span></div>
                        <div className="accordion-signals">{signals.length ? signals.map((signal) => <span key={signal} className="signal-pill">{signal}</span>) : <span className="table-muted">No additional signal</span>}</div>
                        <span className="accordion-count">{item.claims.length} quotation(s)</span>
                      </div>
                      <ChevronDown className="accordion-chevron" size={18} />
                    </summary>
                    <div className="coverage-main">
                      <p>{item.explanation}</p>
                      {item.subfield_assessments?.length > 0 && <div className="subfield-audit-list">
                        {item.subfield_assessments.map((subfield) => <div className="subfield-audit-row" key={subfield.subfield}>
                          <span>{subfield.subfield}</span>
                          <span className={`coverage-badge coverage-${subfield.coverage}`}>{subfield.coverage === 'evidence_found' ? 'Evidence found' : subfield.coverage === 'unable_to_assess' ? 'Unable to assess' : 'No validated evidence identified'}</span>
                          {subfield.coverage !== 'evidence_found' && <button className="micro-draft-button" type="button" disabled={draftingKey !== null}
                            onClick={() => generateInquiryDraft(item.requirement_key, result.findings.filter((finding) => finding.requirement_key === item.requirement_key).map((finding) => finding.finding_id), subfield.subfield)}>
                            <Sparkles size={12} /> {draftingKey === item.requirement_key ? 'Drafting…' : 'Draft inquiry'}
                          </button>}
                        </div>)}
                      </div>}
                      {item.claims.length > 0 ? <div className="claims-stack">{item.claims.map((claim) => <EvidenceCard key={claim.claim_id} claim={claim} />)}</div> : <div className="no-evidence-note"><AlertCircle size={16} /><span>No validated evidence identified for this requirement in the reviewed material. This is not proof that the rule does not exist.</span></div>}
                    </div>
                  </details>;
                })}
              </div>
            </section>

            {result.rejected_claims.length > 0 && <details className="rejected-panel rejected-disclosure">
              <summary><strong>Claims excluded from the report</strong><span>{result.rejected_claims.length} candidate claim(s)</span></summary>
              <p>These candidates did not pass source, page or quotation validation and are not counted as evidence.</p>
              {result.rejected_claims.map((item, index) => <p key={`${item.requirement_key}-${index}`}>{item.requirement_key}{item.subfield ? ` · ${item.subfield}` : ''}{item.source_id ? ` · ${item.source_id}` : ''} · Page {item.page_number}: {item.reason}</p>)}
            </details>}
          </div>
        </details>

        <div className="caution"><strong>Evidence limitation</strong><p>{result.message} A matched quotation verifies text presence on the cited page. It does not prove that the claim is correct, current, official, or applicable to a particular applicant.</p></div>
        {draftError && <div className="error-panel inquiry-error"><AlertCircle size={17} /><div><strong>Inquiry draft unavailable</strong><p>{draftError}</p></div><button className="text-button" type="button" onClick={() => setDraftError('')}>Dismiss</button></div>}
        {draftModal && <div className="draft-modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setDraftModal(null); }}>
          <section className="draft-modal" role="dialog" aria-modal="true" aria-labelledby="draft-modal-title">
            <div className="draft-modal-header"><div><span className="step-label">GEMINI-ASSISTED COMMUNICATION</span><h2 id="draft-modal-title">Official inquiry draft</h2><p>For clarification about: {draftModal.requirementName}{draftModal.subfieldName ? ` · ${draftModal.subfieldName}` : ''}</p></div><button className="icon-close-button" type="button" onClick={() => setDraftModal(null)} aria-label="Close inquiry draft"><X size={18} /></button></div>
            <div className="draft-grounding-note"><ShieldCheck size={15} /><span>{draftModal.hasValidatedEvidence ? 'This draft uses accepted, page-checked claims from this saved report. Review the exact excerpts below before sending.' : 'No validated evidence was identified for this requirement in the selected report. This draft asks the authority to clarify the rule; it does not assert that the rule is absent.'}</span></div>
            {draftModal.evidenceReferences.length > 0 && <div className="draft-evidence-refs"><strong>Verified source excerpts used</strong>{draftModal.evidenceReferences.map((ref, index) => <article className="draft-evidence-ref" key={`${ref.source_name}-${ref.page_number}-${index}`}><span>{ref.source_name} · p. {ref.page_number} · {ref.validation_status === 'exact_match' ? 'exact text match' : 'whitespace-normalized match'}</span><blockquote>“{ref.quotation}”</blockquote></article>)}</div>}
            <label className="draft-field-label">Subject<input readOnly value={draftModal.subject} /></label>
            <label className="draft-field-label">Email body<textarea readOnly value={draftModal.body} rows={12} /></label>
            <p className="draft-disclaimer">Review the draft and replace placeholders before sending. This is a suggested inquiry, not an official appeal or a determination of eligibility.</p>
            <div className="draft-modal-actions"><button className="secondary-button" type="button" onClick={() => setDraftModal(null)}>Close</button><button className="primary-button" type="button" onClick={copyInquiryDraft}>{draftCopied ? <Check size={15} /> : <Copy size={15} />}{draftCopied ? 'Copied' : 'Copy email'}</button></div>
          </section>
        </div>}
      </section>}

      </>}
      <footer><span>GRANTPROOF · SCHOLARSHIP RESEARCH AND APPLICATION SUPPORT</span><span>Evidence before assurance.</span></footer>
    </main>
  );
}
