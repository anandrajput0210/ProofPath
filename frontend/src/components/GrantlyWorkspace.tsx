import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import { AlertCircle, Bookmark, CheckCircle2, FileText, LogOut, RefreshCw, Search, ShieldCheck } from 'lucide-react';
import { getComparisonHighlights } from '../engine/comparison';
import { formatRequirementStatus, generateNextActions } from '../engine/eligibility';
import type { ScholarshipRecommendation } from '../engine/recommendations';
import type {
  Application,
  Scholarship,
  ScholarshipRegistryEvidence,
  ScholarshipRequirement,
  StudentProfile,
} from '../types/grantly';

type UserInfo = { id: string; email: string; created_at: string };
type AuthResponse = { user: UserInfo; csrf_token: string };
type DocumentInfo = {
  id: string;
  category: string;
  label: string;
  status: 'missing' | 'uploaded' | 'needs_review' | 'user_confirmed' | 'issuer_verified' | 'expired' | 'rejected';
  verificationStatus?: string;
  originalFilename?: string | null;
  detectedMime?: string | null;
  fileSize?: number | null;
  sha256?: string | null;
  expiryDate?: string | null;
  updatedAt: string;
};
type TrackedApplication = Omit<Application, 'id'> & { id: string };
type Recommendation = ScholarshipRecommendation;
type RequirementReviewDraft = { value: string; reason: string };
type SourceReviewQueueItem = {
  id: string;
  title: string;
  provider: string;
  academicYear: string | null;
  deadline: string | null;
  sourceUrl: string;
  evidence: ScholarshipRegistryEvidence[];
  requirements: Array<{ id: string; label: string; evidenceId: string | null; compilationStatus: string }>;
};
export type GrantProofWorkflow = 'opportunities' | 'profile' | 'applications';
export type AuditHandoff = {
  projectId: string;
  projectToken: string;
  scholarshipId: string;
};

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');
const STUDY_LEVELS: NonNullable<StudentProfile['level']>[] = ['school', 'diploma', 'undergraduate', 'postgraduate', 'doctoral', 'other'];
const EMPTY_PROFILE: StudentProfile = {
  name: '',
  email: '',
  level: null,
  gpa: null,
  gpaScale: null,
  familyIncome: null,
  incomePeriod: null,
  incomeCurrency: null,
  category: null,
  state: null,
  age: null,
  ageAsOfDate: null,
  attributes: {},
};

class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  csrfToken = '',
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json');
  if (csrfToken) headers.set('X-CSRF-Token', csrfToken);
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: 'include',
  });
  const body = await response.text();
  if (!response.ok) {
    let message = body || `Request failed (${response.status}).`;
    if (body) {
      try {
        const parsed = JSON.parse(body) as { detail?: unknown };
        if (typeof parsed.detail === 'string') message = parsed.detail;
      } catch (error) {
        if (!(error instanceof SyntaxError)) throw error;
      }
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204 || !body) return undefined as T;
  try {
    return JSON.parse(body) as T;
  } catch (error) {
    if (error instanceof SyntaxError) throw new Error('The server returned an invalid response.');
    throw error;
  }
}

function formatAmount(amount: number | null, currency?: string | null): string {
  if (amount === null) return 'Not stated';
  return new Intl.NumberFormat('en-IN', {
    style: currency ? 'currency' : 'decimal',
    currency: currency || undefined,
    maximumFractionDigits: 0,
  }).format(amount);
}

function statusLabel(status: string): string {
  return status.replaceAll('_', ' ');
}

function formatRequirementValue(value: unknown, currency?: string | null): string {
  if (value === null || value === undefined || value === '') return 'Not available';
  if (Array.isArray(value)) return value.map(String).join(', ');
  const numeric = typeof value === 'number' ? value : Number(value);
  if (currency && Number.isFinite(numeric)) return formatAmount(numeric, currency);
  return String(value);
}

function parseReviewerValue(value: string, currentValue: ScholarshipRequirement['expectedValue']): string | number | boolean | string[] | number[] | boolean[] {
  const trimmed = value.trim();
  if (!trimmed) throw new Error('Enter the reviewer-confirmed value.');
  if (Array.isArray(currentValue)) {
    const values = trimmed.split(',').map((item) => item.trim()).filter(Boolean);
    if (!values.length) throw new Error('Enter at least one reviewer-confirmed value.');
    if (typeof currentValue[0] === 'number') {
      const numbers = values.map(Number);
      if (numbers.some((item) => !Number.isFinite(item))) throw new Error('Enter valid numbers separated by commas.');
      return numbers;
    }
    if (typeof currentValue[0] === 'boolean') {
      if (values.some((item) => !['true', 'false'].includes(item.toLowerCase()))) {
        throw new Error('Enter true or false values separated by commas.');
      }
      return values.map((item) => item.toLowerCase() === 'true');
    }
    return values;
  }
  if (typeof currentValue === 'number') {
    const numeric = Number(trimmed);
    if (!Number.isFinite(numeric)) throw new Error('Enter a valid number.');
    return numeric;
  }
  if (typeof currentValue === 'boolean') {
    if (!['true', 'false'].includes(trimmed.toLowerCase())) throw new Error('Enter true or false.');
    return trimmed.toLowerCase() === 'true';
  }
  return trimmed;
}

export default function GrantlyWorkspace({
  workflow,
  onWorkflowChange,
  handoff,
}: {
  workflow: GrantProofWorkflow;
  onWorkflowChange: (workflow: GrantProofWorkflow) => void;
  handoff: AuditHandoff | null;
}) {
  const [user, setUser] = useState<UserInfo | null>(null);
  const [csrfToken, setCsrfToken] = useState('');
  const [authMode, setAuthMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [claimedHandoffProjectId, setClaimedHandoffProjectId] = useState<string | null>(null);
  const [profile, setProfile] = useState<StudentProfile>(EMPTY_PROFILE);
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const [documents, setDocuments] = useState<DocumentInfo[]>([]);
  const [applications, setApplications] = useState<TrackedApplication[]>([]);
  const [savedIds, setSavedIds] = useState<string[]>([]);
  const [comparisonIds, setComparisonIds] = useState<string[]>([]);
  const [showComparison, setShowComparison] = useState(false);
  const [reviewDrafts, setReviewDrafts] = useState<Record<string, RequirementReviewDraft>>({});
  const [documentLabel, setDocumentLabel] = useState('');
  const [documentCategory, setDocumentCategory] = useState('Academic');
  const [documentUploadId, setDocumentUploadId] = useState<string | null>(null);
  const [discoverySearch, setDiscoverySearch] = useState('');
  const [stateFilter, setStateFilter] = useState('');
  const [courseFilter, setCourseFilter] = useState('');
  const [academicYearFilter, setAcademicYearFilter] = useState('');
  const [deadlineFilter, setDeadlineFilter] = useState<'all' | 'upcoming' | 'closed' | 'unknown'>('all');
  const [reviewerAccess, setReviewerAccess] = useState(false);
  const [sourceReviewQueue, setSourceReviewQueue] = useState<SourceReviewQueueItem[]>([]);
  const [sourceReviewReasons, setSourceReviewReasons] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  async function claimAuditHandoff(nextCsrfToken: string): Promise<string | null> {
    if (!handoff || claimedHandoffProjectId === handoff.projectId) return null;
    const response = await requestJson<{ scholarship_id: string }>(
      `/api/projects/${encodeURIComponent(handoff.projectId)}/claim`,
      {
        method: 'POST',
        headers: { 'X-Project-Token': handoff.projectToken },
      },
      nextCsrfToken,
    );
    if (response.scholarship_id !== handoff.scholarshipId) {
      throw new Error('The saved audit no longer matches this opportunity link. Open the latest completed audit and try again.');
    }
    setClaimedHandoffProjectId(handoff.projectId);
    return response.scholarship_id;
  }

  async function loadWorkspace(nextCsrfToken: string) {
    setLoading(true);
    setError('');
    try {
      const [profileResponse, recommendationResponse, documentsResponse, applicationsResponse, savedResponse, reviewerResponse] = await Promise.all([
        requestJson<StudentProfile>('/api/grantly/profile'),
        requestJson<{ recommendations: Recommendation[] }>('/api/grantly/recommendations'),
        requestJson<{ documents: DocumentInfo[] }>('/api/grantly/documents'),
        requestJson<{ applications: TrackedApplication[] }>('/api/grantly/applications'),
        requestJson<{ scholarships: Scholarship[] }>('/api/grantly/saved-scholarships'),
        requestJson<{ canReviewSources: boolean }>('/api/grantly/sources/reviewer/status'),
      ]);
      setProfile(profileResponse);
      setRecommendations(recommendationResponse.recommendations);
      setDocuments(documentsResponse.documents);
      setApplications(applicationsResponse.applications);
      setSavedIds(savedResponse.scholarships.map((item) => item.id));
      setReviewerAccess(reviewerResponse.canReviewSources);
      if (reviewerResponse.canReviewSources) {
        const queue = await requestJson<{ scholarships: SourceReviewQueueItem[] }>('/api/grantly/sources/review-queue');
        setSourceReviewQueue(queue.scholarships);
      } else {
        setSourceReviewQueue([]);
      }
      setCsrfToken(nextCsrfToken);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not load account data.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    let active = true;
    requestJson<AuthResponse>('/api/auth/me')
      .then(async (response) => {
        if (!active) return;
        setUser(response.user);
        setCsrfToken(response.csrf_token);
        let handoffError = '';
        if (handoff) {
          try {
            await claimAuditHandoff(response.csrf_token);
          } catch (requestError) {
            handoffError = requestError instanceof Error ? requestError.message : 'Could not add the audited opportunity.';
          }
        }
        await loadWorkspace(response.csrf_token);
        if (handoffError) setError(`Your account is ready, but the audited opportunity could not be added: ${handoffError}`);
      })
      .catch((requestError: unknown) => {
        if (!active) return;
        if (!(requestError instanceof ApiError) || requestError.status !== 401) {
          setError(requestError instanceof Error ? requestError.message : 'Could not connect to the GrantProof API.');
        }
        setLoading(false);
      });
    return () => { active = false; };
  }, []);

  async function submitAuth(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const response = await requestJson<AuthResponse>(`/api/auth/${authMode}`, {
        method: 'POST',
        body: JSON.stringify({ email, password }),
      });
      setUser(response.user);
      setNotice('');
      setPassword('');
      let handoffError = '';
      if (handoff) {
        try {
          await claimAuditHandoff(response.csrf_token);
        } catch (requestError) {
          handoffError = requestError instanceof Error ? requestError.message : 'Could not add the audited opportunity.';
        }
      }
      await loadWorkspace(response.csrf_token);
      if (handoffError) setError(`Your account is ready, but the audited opportunity could not be added: ${handoffError}`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Authentication failed.');
    } finally {
      setBusy(false);
    }
  }

  async function signOut() {
    setBusy(true);
    setError('');
    try {
      await requestJson<void>('/api/auth/logout', { method: 'POST' }, csrfToken);
      setUser(null);
      setReviewerAccess(false);
      setSourceReviewQueue([]);
      setCsrfToken('');
      setRecommendations([]);
      setDocuments([]);
      setApplications([]);
      setSavedIds([]);
      setProfile(EMPTY_PROFILE);
      setClaimedHandoffProjectId(null);
      setNotice('You have signed out.');
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not sign out.');
    } finally {
      setBusy(false);
    }
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const updated = await requestJson<StudentProfile>(
        '/api/grantly/profile',
        {
          method: 'PATCH',
          body: JSON.stringify({
            name: profile.name,
            dateOfBirth: profile.dateOfBirth,
            phone: profile.phone,
            district: profile.district,
            institutionName: profile.institutionName,
            universityOrBoard: profile.universityOrBoard,
            course: profile.course,
            specialization: profile.specialization,
            currentAcademicYear: profile.currentAcademicYear,
            currentSemesterOrYear: profile.currentSemesterOrYear,
            admissionYear: profile.admissionYear,
            previousExaminationResults: profile.previousExaminationResults,
            percentage: profile.percentage,
            cgpa: profile.cgpa,
            gradingScale: profile.gradingScale,
            level: profile.level,
            gpa: profile.gpa,
            gpaScale: profile.gpaScale,
            familyIncome: profile.familyIncome,
            incomePeriod: profile.incomePeriod,
            incomeCurrency: profile.incomeCurrency,
            incomeSource: profile.incomeSource,
            incomeCertificateDetails: profile.incomeCertificateDetails,
            category: profile.category,
            domicile: profile.domicile,
            disabilityStatus: profile.disabilityStatus,
            state: profile.state,
            age: profile.age,
            ageAsOfDate: profile.ageAsOfDate,
            attributes: profile.attributes,
          }),
        },
        csrfToken,
      );
      setProfile(updated);
      setNotice('Profile saved. Eligibility results refreshed.');
      await loadWorkspace(csrfToken);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not save your profile.');
    } finally {
      setBusy(false);
    }
  }

  async function toggleSaved(scholarshipId: string) {
    setBusy(true);
    setError('');
    try {
      if (savedIds.includes(scholarshipId)) {
        await requestJson<void>(`/api/grantly/saved-scholarships/${encodeURIComponent(scholarshipId)}`, { method: 'DELETE' }, csrfToken);
        setSavedIds((current) => current.filter((id) => id !== scholarshipId));
      } else {
        await requestJson('/api/grantly/saved-scholarships', {
          method: 'POST',
          body: JSON.stringify({ scholarship_id: scholarshipId }),
        }, csrfToken);
        setSavedIds((current) => [...current, scholarshipId]);
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not update saved scholarships.');
    } finally {
      setBusy(false);
    }
  }

  async function startApplication(scholarshipId: string) {
    setBusy(true);
    setError('');
    try {
      await requestJson<Application>('/api/grantly/applications', {
        method: 'POST',
        body: JSON.stringify({ scholarship_id: scholarshipId }),
      }, csrfToken);
      await loadWorkspace(csrfToken);
      onWorkflowChange('applications');
      setNotice('Application preparation added to your tracker.');
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not create an application tracker.');
    } finally {
      setBusy(false);
    }
  }

  async function evaluateEligibility(scholarshipId: string) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await requestJson(`/api/grantly/scholarships/${encodeURIComponent(scholarshipId)}/eligibility`);
      const refreshed = await requestJson<{ recommendations: Recommendation[] }>('/api/grantly/recommendations');
      setRecommendations(refreshed.recommendations);
      setNotice('Eligibility was re-evaluated using your current profile, available documents, and reviewed requirements.');
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not evaluate eligibility.');
    } finally {
      setBusy(false);
    }
  }

  async function approveRequirement(
    event: FormEvent<HTMLFormElement>,
    scholarship: Scholarship,
    requirement: ScholarshipRequirement,
  ) {
    event.preventDefault();
    const draft = reviewDrafts[requirement.id] ?? { value: '', reason: '' };
    if (draft.reason.trim().length < 8) {
      setError('Provide a review reason with at least eight non-space characters.');
      return;
    }
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await requestJson(
        `/api/grantly/scholarships/${encodeURIComponent(scholarship.id)}/requirements/${encodeURIComponent(requirement.id)}/review`,
        {
          method: 'PATCH',
          body: JSON.stringify({
            expected_value: parseReviewerValue(draft.value, requirement.expectedValue),
            reason: draft.reason.trim(),
          }),
        },
        csrfToken,
      );
      setReviewDrafts((current) => ({ ...current, [requirement.id]: { value: '', reason: '' } }));
      setNotice('Reviewer-confirmed value saved. Eligibility results refreshed.');
      await loadWorkspace(csrfToken);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not save the reviewer decision.');
    } finally {
      setBusy(false);
    }
  }

  async function reviewRegistryEvidence(
    evidenceId: string,
    verificationStatus: 'verified' | 'rejected',
    reason: string,
  ) {
    if (reason.trim().length < 8) {
      setError('Provide a source review reason with at least eight non-space characters.');
      return;
    }
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await requestJson(
        `/api/grantly/sources/evidence/${encodeURIComponent(evidenceId)}/review`,
        {
          method: 'PATCH',
          body: JSON.stringify({
            verification_status: verificationStatus,
            reason: reason.trim(),
          }),
        },
        csrfToken,
      );
      await loadWorkspace(csrfToken);
      setSourceReviewReasons((current) => ({ ...current, [evidenceId]: '' }));
      setNotice(verificationStatus === 'verified' ? 'Source evidence verified.' : 'Source evidence rejected.');
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not review source evidence.');
    } finally {
      setBusy(false);
    }
  }

  async function publishRegistryScholarship(scholarshipId: string) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await requestJson(
        `/api/grantly/sources/scholarships/${encodeURIComponent(scholarshipId)}/publish`,
        { method: 'POST' },
        csrfToken,
      );
      await loadWorkspace(csrfToken);
      setNotice('Reviewed scholarship published to the student opportunity discovery workflow.');
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not publish the reviewed scholarship.');
    } finally {
      setBusy(false);
    }
  }

  async function updateChecklist(application: TrackedApplication, itemId: string, completed: boolean) {
    setBusy(true);
    setError('');
    try {
      const updated = await requestJson<TrackedApplication>(`/api/grantly/applications/${encodeURIComponent(application.id)}`, {
        method: 'PATCH',
        body: JSON.stringify({ checklist: [{ item_id: itemId, completed }] }),
      }, csrfToken);
      setApplications((current) => current.map((item) => item.id === updated.id ? updated : item));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not update the checklist.');
    } finally {
      setBusy(false);
    }
  }

  async function updateApplicationStage(application: TrackedApplication, stage: string) {
    setBusy(true);
    setError('');
    try {
      const updated = await requestJson<TrackedApplication>(`/api/grantly/applications/${encodeURIComponent(application.id)}`, {
        method: 'PATCH',
        body: JSON.stringify({ stage }),
      }, csrfToken);
      setApplications((current) => current.map((item) => item.id === updated.id ? updated : item));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not update application stage.');
    } finally {
      setBusy(false);
    }
  }

  async function addDocument(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const created = await requestJson<DocumentInfo>('/api/grantly/documents', {
        method: 'POST',
        body: JSON.stringify({
          label: documentLabel,
          category: documentCategory,
          status: 'uploaded',
        }),
      }, csrfToken);
      setDocuments((current) => [...current, created]);
      setDocumentLabel('');
      setNotice('Document metadata saved. No file was uploaded or verified.');
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not add document metadata.');
    } finally {
      setBusy(false);
    }
  }

  async function uploadDocument(document: DocumentInfo, file: File) {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const form = new FormData();
      form.append('file', file);
      const updated = await requestJson<DocumentInfo>(
        `/api/grantly/documents/${encodeURIComponent(document.id)}/upload`,
        { method: 'POST', body: form },
        csrfToken,
      );
      setDocuments((current) => current.map((item) => item.id === updated.id ? updated : item));
      setNotice('Document uploaded privately. Review is required; upload does not verify the issuer.');
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not upload the document.');
    } finally {
      setBusy(false);
    }
  }

  async function changeDocumentStatus(document: DocumentInfo, status: 'missing' | 'uploaded') {
    setBusy(true);
    setError('');
    try {
      const updated = await requestJson<DocumentInfo>(`/api/grantly/documents/${encodeURIComponent(document.id)}`, {
        method: 'PATCH',
        body: JSON.stringify({ status }),
      }, csrfToken);
      setDocuments((current) => current.map((item) => item.id === updated.id ? updated : item));
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'Could not update document status.');
    } finally {
      setBusy(false);
    }
  }

  function toggleComparison(scholarshipId: string) {
    if (comparisonIds.includes(scholarshipId)) {
      setComparisonIds((current) => current.filter((id) => id !== scholarshipId));
    } else if (comparisonIds.length >= 3) {
      setError('Compare up to three opportunities at a time.');
      return;
    } else {
      setComparisonIds((current) => [...current, scholarshipId]);
    }
    setShowComparison(false);
  }

  function profileField<Key extends keyof StudentProfile>(key: Key, value: StudentProfile[Key]) {
    setProfile((current) => ({ ...current, [key]: value }));
  }

  const comparisonItems = recommendations.filter((item) => comparisonIds.includes(item.scholarship.id));
  const comparisonHighlights = getComparisonHighlights(comparisonItems);
  const availableStates = [...new Set(recommendations.flatMap(({ scholarship }) => scholarship.eligibleStates ?? []))].sort();
  const availableCourses = [...new Set(recommendations.flatMap(({ scholarship }) => scholarship.eligibleCourses ?? []))].sort();
  const availableAcademicYears = [...new Set(recommendations.map(({ scholarship }) => scholarship.academicYear).filter((year): year is string => Boolean(year)))].sort();
  const filteredRecommendations = recommendations.filter(({ scholarship, deadline }) => {
    const query = discoverySearch.trim().toLocaleLowerCase();
    const matchesText = !query || `${scholarship.title} ${scholarship.provider} ${scholarship.description}`.toLocaleLowerCase().includes(query);
    const matchesState = !stateFilter || scholarship.eligibleStates?.includes(stateFilter);
    const matchesCourse = !courseFilter || scholarship.eligibleCourses?.includes(courseFilter);
    const matchesYear = !academicYearFilter || scholarship.academicYear === academicYearFilter;
    const matchesDeadline = deadlineFilter === 'all' ||
      (deadlineFilter === 'upcoming' && deadline.daysUntilDeadline !== null && deadline.daysUntilDeadline >= 0) ||
      (deadlineFilter === 'closed' && deadline.urgency === 'closed') ||
      (deadlineFilter === 'unknown' && deadline.daysUntilDeadline === null);
    return matchesText && matchesState && matchesCourse && matchesYear && matchesDeadline;
  });
  const savedUntracked = recommendations.filter((item) =>
    savedIds.includes(item.scholarship.id) &&
    !applications.some((application) => application.scholarshipId === item.scholarship.id),
  );

  useEffect(() => {
    if (!user || workflow !== 'opportunities' || !handoff) return;
    const opportunity = document.getElementById(`opportunity-${CSS.escape(handoff.scholarshipId)}`);
    opportunity?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [workflow, user, handoff, recommendations]);

  return (
    <section className="grantly-workspace">
      <header className="grantly-header">
        <div>
          <span className="step-label">{workflow === 'opportunities' ? 'OPPORTUNITY DISCOVERY' : workflow === 'applications' ? 'APPLICATION TRACKER' : 'PROFILE & DOCUMENTS'}</span>
          <h1>{workflow === 'opportunities' ? 'Find your next step.' : workflow === 'applications' ? 'Keep every application moving.' : 'Your profile and documents.'}</h1>
          <p>Source-linked opportunities, clear eligibility status, and practical next steps in one private workspace.</p>
        </div>
        {user && <div className="grantly-user"><span>{user.email}</span><button className="secondary-button" type="button" onClick={signOut} disabled={busy}><LogOut size={14} /> Sign out</button></div>}
      </header>

      {error && <div className="error-panel grantly-message" role="alert"><AlertCircle size={17} /><div><strong>Request failed</strong><p>{error}</p></div><button className="text-button" type="button" onClick={() => setError('')}>Dismiss</button></div>}
      {notice && <div className="grantly-notice" role="status"><CheckCircle2 size={16} />{notice}<button className="text-button" type="button" onClick={() => setNotice('')}>Dismiss</button></div>}

      {!user && !loading && <div className="grantly-auth-card">
        <div className="grantly-auth-copy"><ShieldCheck size={20} /><div><h2>{authMode === 'login' ? 'Sign in to GrantProof' : 'Create your private account'}</h2><p>Your profile, saved opportunities, and application checklist are stored securely with your account.</p></div></div>
        <form className="grantly-form" onSubmit={submitAuth}>
          <label className="field-label">Email address<input type="email" autoComplete="email" required maxLength={320} value={email} onChange={(event) => setEmail(event.target.value)} /></label>
          <label className="field-label">Password<input type="password" autoComplete={authMode === 'login' ? 'current-password' : 'new-password'} required minLength={12} maxLength={128} value={password} onChange={(event) => setPassword(event.target.value)} /><small>Use at least 12 characters.</small></label>
          <button className="primary-button" type="submit" disabled={busy}>{busy ? 'Please wait…' : authMode === 'login' ? 'Sign in' : 'Create account'}</button>
        </form>
        <button className="text-button grantly-auth-switch" type="button" onClick={() => { setAuthMode(authMode === 'login' ? 'register' : 'login'); setError(''); }}>
          {authMode === 'login' ? 'New to GrantProof? Create an account' : 'Already registered? Sign in'}
        </button>
        <p className="grantly-privacy-note">Sessions use HttpOnly cookies and CSRF protection. Passwords are stored as Argon2id hashes.</p>
      </div>}

      {user && <>
        <div className="grantly-toolbar">
          <button className="secondary-button" type="button" onClick={() => loadWorkspace(csrfToken)} disabled={loading || busy}><RefreshCw size={14} /> Refresh</button>
        </div>

        {handoff && claimedHandoffProjectId !== handoff.projectId && <div className="grantly-notice" role="status"><AlertCircle size={16} />The audited opportunity needs to be linked to your account.<button className="secondary-button" type="button" disabled={busy} onClick={async () => {
          setBusy(true);
          setError('');
          try {
            await claimAuditHandoff(csrfToken);
            await loadWorkspace(csrfToken);
            setNotice('Audited opportunity added to your opportunities.');
          } catch (requestError) {
            setError(requestError instanceof Error ? requestError.message : 'Could not add the audited opportunity.');
          } finally {
            setBusy(false);
          }
        }}>Add opportunity</button></div>}

        {loading ? <div className="grantly-empty"><RefreshCw className="spin" size={18} /> Loading your GrantProof workspace…</div> : <>
          {workflow === 'opportunities' && <section className="grantly-section">
            <div className="grantly-section-heading"><div><span className="step-label">MATCHES & NEXT ACTIONS</span><h2>Scholarship opportunities</h2><p>Recommendations are rule-based. A strong fit is not a prediction of award success.</p></div><span className="grantly-count">{recommendations.length} opportunities</span></div>
            <div className="grantly-discovery-filters" role="search" aria-label="Filter scholarship opportunities">
              <label className="field-label"><span><Search size={13} /> Search opportunities</span><input value={discoverySearch} onChange={(event) => setDiscoverySearch(event.target.value)} placeholder="Scholarship or provider" /></label>
              <label className="field-label">Eligible state<select value={stateFilter} onChange={(event) => setStateFilter(event.target.value)}><option value="">All states / unknown</option>{availableStates.map((state) => <option key={state}>{state}</option>)}</select></label>
              <label className="field-label">Eligible course<select value={courseFilter} onChange={(event) => setCourseFilter(event.target.value)}><option value="">All courses / unknown</option>{availableCourses.map((course) => <option key={course}>{course}</option>)}</select></label>
              <label className="field-label">Academic year<select value={academicYearFilter} onChange={(event) => setAcademicYearFilter(event.target.value)}><option value="">All years / unknown</option>{availableAcademicYears.map((year) => <option key={year}>{year}</option>)}</select></label>
              <label className="field-label">Deadline<select value={deadlineFilter} onChange={(event) => setDeadlineFilter(event.target.value as typeof deadlineFilter)}><option value="all">Any deadline</option><option value="upcoming">Upcoming / due today</option><option value="closed">Closed / paused</option><option value="unknown">Unknown date</option></select></label>
            </div>
            {reviewerAccess && <section className="grantly-source-review" aria-label="Reviewer source queue">
              <div className="grantly-section-heading"><div><span className="step-label">REVIEWER ONLY</span><h3>Source registry review queue</h3><p>Draft source records are private until every value and requirement is evidence-reviewed.</p></div><span className="grantly-count">{sourceReviewQueue.length} drafts</span></div>
              {!sourceReviewQueue.length ? <p className="grantly-muted">No source records need review.</p> : sourceReviewQueue.map((item) => <article key={item.id}>
                <h4>{item.title} · {item.provider}</h4>
                <p>{item.academicYear || 'Academic year unknown'} · Deadline: {item.deadline || 'not stated'} · <a href={item.sourceUrl} target="_blank" rel="noreferrer">Open source</a></p>
                {item.evidence.map((evidence) => <div className="grantly-source-review-evidence" key={evidence.id}>
                  <div><strong>{evidence.field}</strong><span>Proposed: {formatRequirementValue(evidence.normalizedValue)}</span><p>{evidence.originalWording}</p><blockquote>“{evidence.quotation}”</blockquote></div>
                  {evidence.verificationStatus === 'verified' ? <span className="grantly-verified"><ShieldCheck size={13} /> Reviewed · {evidence.reviewReason}</span> : <div className="grantly-card-actions">
                    <label className="field-label">Review reason<textarea required minLength={8} maxLength={1000} value={sourceReviewReasons[evidence.id] ?? ''} onChange={(event) => setSourceReviewReasons((current) => ({ ...current, [evidence.id]: event.target.value }))} placeholder="Explain how you checked this quotation and value." /></label>
                    <button className="secondary-button" type="button" disabled={busy || (sourceReviewReasons[evidence.id] ?? '').trim().length < 8} onClick={() => void reviewRegistryEvidence(evidence.id, 'rejected', sourceReviewReasons[evidence.id] ?? '')}>Reject</button>
                    <button className="primary-button" type="button" disabled={busy || (sourceReviewReasons[evidence.id] ?? '').trim().length < 8} onClick={() => void reviewRegistryEvidence(evidence.id, 'verified', sourceReviewReasons[evidence.id] ?? '')}>Verify evidence</button>
                  </div>}
                </div>)}
                <button className="primary-button" type="button" disabled={busy || item.evidence.length === 0 || item.evidence.some((evidence) => !['verified', 'rejected'].includes(evidence.verificationStatus))} onClick={() => void publishRegistryScholarship(item.id)}>Publish verified record</button>
              </article>)}
            </section>}
            <div className="grantly-compare-toolbar">
              <span>{comparisonIds.length}/3 selected for comparison · Choose two or three to compare fit, awards, deadlines, and attention.</span>
              <div>
                <button className="secondary-button" type="button" disabled={comparisonIds.length < 2} onClick={() => setShowComparison((current) => !current)}>{showComparison ? 'Hide comparison' : 'Compare selected'}</button>
                {comparisonIds.length > 0 && <button className="text-button" type="button" onClick={() => { setComparisonIds([]); setShowComparison(false); }}>Clear</button>}
              </div>
            </div>
            {showComparison && comparisonItems.length >= 2 && <section className="grantly-comparison" aria-label="Scholarship comparison">
              <h3>Side-by-side comparison</h3>
              <div className="grantly-comparison-grid">
                {comparisonHighlights.map((item) => <article key={item.id}>
                  <span>{item.label}</span><strong>{item.value}</strong><p>{item.detail}</p>
                </article>)}
              </div>
              <p className="grantly-muted">Highlights are independent; no single overall winner is declared.</p>
            </section>}
            {!loading && handoff && !recommendations.some((item) => item.scholarship.id === handoff.scholarshipId) && <div className="grantly-empty"><FileText size={20} /><div><strong>Audited opportunity not listed yet</strong><p>Refresh your opportunities after linking the audit to your account. The source report remains available in Audit New.</p></div></div>}
            {!filteredRecommendations.length ? <div className="grantly-empty"><FileText size={20} /><div><strong>{recommendations.length ? 'No opportunities match these filters' : 'No opportunities yet'}</strong><p>{recommendations.length ? 'Adjust or clear the search and filters to see more results.' : 'Audit an official scholarship source to add source-linked requirements here. Curated examples are clearly identified.'}</p></div></div> : <div className="grantly-opportunity-grid">
              {filteredRecommendations.map(({ scholarship, assessment, fitLabel, fitScore, deadline, reasons, reviewCount, reviewWarnings }) => {
                const isDemo = scholarship.provenance === 'fictional_demo';
                const isAudited = scholarship.provenance === 'proofpath_compiled';
                const isRegistry = scholarship.provenance === 'verified_import';
                const application = applications.find((item) => item.scholarshipId === scholarship.id);
                const alreadyApplied = Boolean(application);
                const nextActions = generateNextActions(assessment, scholarship, application);
                const missingDocuments = assessment.results.filter((item) => item.status === 'document_missing').map((item) => item.label);
                const scoredResults = assessment.results.filter((result) => {
                  const requirement = scholarship.requirements.find((item) => item.id === result.requirementId);
                  return result.status !== 'needs_review' &&
                    requirement?.enabled !== false &&
                    !['needs_review', 'disabled', 'superseded'].includes(requirement?.compilationStatus ?? '');
                });
                return <article className={`grantly-opportunity ${handoff?.scholarshipId === scholarship.id ? 'is-handoff-target' : ''}`} id={`opportunity-${scholarship.id}`} key={scholarship.id}>
                  <div className="grantly-card-top"><div><span className={`grantly-badge ${isDemo ? 'demo' : isAudited || isRegistry ? 'audited' : ''}`}>{isDemo ? 'FICTIONAL EXAMPLE · NOT REAL' : isAudited ? 'AUDITED · SOURCE-LINKED' : isRegistry ? 'OFFICIAL SOURCE · REVIEWED' : 'CURATED LISTING'}</span><h3>{scholarship.title}</h3><p className="grantly-provider">{scholarship.provider}</p></div><span className="grantly-fit">{fitLabel}{fitScore !== null ? ` · ${fitScore}%` : ''}</span></div>
                  <p className="grantly-description">{scholarship.description}</p>
                  {scholarship.sourceUrl && <a className="grantly-source-link" href={scholarship.sourceUrl} target="_blank" rel="noreferrer">Open source listing</a>}
                  {scholarship.applicationUrl && <a className="grantly-source-link" href={scholarship.applicationUrl} target="_blank" rel="noreferrer">Go to official application page</a>}
                  <div className="grantly-facts"><span><strong>Award</strong>{formatAmount(scholarship.amount, scholarship.currency)}</span><span><strong>Deadline</strong>{deadline.label}</span><span><strong>Academic year</strong>{scholarship.academicYear || 'Not stated'}</span><span><strong>Source status</strong>{isRegistry ? `Verified · quality ${scholarship.sourceQuality?.status ?? 'not rated'}` : isAudited ? 'Evidence audited' : isDemo ? 'Fictional demo' : 'Unverified listing'}</span><span><strong>Requirements</strong>{scoredResults.length ? `${scoredResults.filter((item) => item.status === 'matched').length}/${scoredResults.length} active compiled matched` : 'No active compiled requirements'}{reviewCount > 0 ? ` · ${reviewCount} needs review` : ''}</span></div>
                  <p className={`grantly-decision decision-${assessment.decisionStatus}`}>Eligibility: {statusLabel(assessment.decisionStatus)}{fitScore === null ? ' · No fit score' : ''}</p>
                  {scholarship.schemeStatus && <p className="grantly-muted">Scheme status: {statusLabel(scholarship.schemeStatus)}{scholarship.lastVerifiedAt ? ` · Last verified ${new Date(scholarship.lastVerifiedAt).toLocaleDateString('en-IN')}` : ''}</p>}
                  {missingDocuments.length > 0 && <div className="grantly-review-warnings"><strong>Missing documents</strong><p>{missingDocuments.join(' · ')}</p></div>}
                  <ul className="grantly-reasons">{reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
                  {reviewWarnings.length > 0 && <div className="grantly-review-warnings"><strong>{reviewCount} item{reviewCount === 1 ? '' : 's'} need review</strong>{reviewWarnings.map((warning, index) => <p key={`${index}-${warning}`}>{warning}</p>)}</div>}
                  {!!scholarship.sourceEvidence?.length && <details className="grantly-requirements">
                    <summary>Verified source field evidence</summary>
                    <div className="grantly-requirement-list">{scholarship.sourceEvidence.map((item) => <div className="grantly-requirement" key={item.id}>
                      <strong>{item.field} · {formatRequirementValue(item.normalizedValue)}</strong>
                      <p>{item.originalWording}</p>
                      <blockquote>“{item.quotation}”</blockquote>
                    </div>)}</div>
                  </details>}
                  {!!scholarship.revisionHistory?.length && <details className="grantly-requirements">
                    <summary>Previous official scheme revisions</summary>
                    <div className="grantly-requirement-list">{scholarship.revisionHistory.map((revision) => <div className="grantly-requirement" key={revision.id}>
                      <strong>{revision.title} · {revision.academicYear || 'Academic year not stated'}</strong>
                      <p>Superseded · Prior deadline: {revision.deadline || 'not stated'}{revision.sourceRevisionDate ? ` · Revised ${revision.sourceRevisionDate}` : ''}</p>
                    </div>)}</div>
                  </details>}
                  {nextActions.length > 0 && <div className="grantly-next-actions"><strong>Suggested next steps</strong>{nextActions.slice(0, 3).map((action) => <div key={action.id}><span className={`priority-${action.priority}`}>{action.priority}</span><span>{action.title}</span></div>)}</div>}
                  {(scholarship.requirements.length > 0 || scholarship.requirementHistory?.length || scholarship.factHistory?.length) && <details className="grantly-requirements">
                    <summary>Review evidence and audit history</summary>
                    <div className="grantly-requirement-list">
                      {assessment.results.map((result) => {
                        const requirement = scholarship.requirements.find((item) => item.id === result.requirementId);
                        const evidence = result.evidence ?? requirement?.sourceEvidence;
                        return <div className="grantly-requirement" key={result.requirementId}>
                          <div><strong>{result.label}</strong><span className={`grantly-result-status status-${result.status}`}>{formatRequirementStatus(result.status)}</span></div>
                          {requirement?.compilationStatus === 'compiled' && <span className={`grantly-result-status ${requirement.reviewedAt ? 'status-reviewed' : 'status-compiled'}`}>{requirement.reviewedAt ? 'Reviewed · active' : formatRequirementStatus('compiled')}</span>}
                          {result.status === 'needs_review' ? <>
                            <p className="grantly-review-notice">Not used for eligibility, fit scoring, award, or ranking until reviewed and approved.</p>
                            <dl className="grantly-review-details">
                              <div><dt>Original extracted value</dt><dd>{formatRequirementValue(requirement?.originalMachineValue)}{requirement?.extractedUnit ? ` ${requirement.extractedUnit}` : ''}</dd></div>
                              <div><dt>Normalized candidate · not applied</dt><dd>{formatRequirementValue(requirement?.normalizedValue ?? requirement?.expectedValue, requirement?.expectedCurrency)}</dd></div>
                              <div><dt>Why it needs review</dt><dd>{requirement?.verificationNote ?? result.explanation}</dd></div>
                            </dl>
                          </> : <p>{result.explanation}</p>}
                          {evidence && <blockquote><span>{evidence.sourceId} · claim {evidence.claimId} · page {evidence.pageNumber} · {evidence.validationStatus}</span>“{evidence.quotation}”{evidence.sourceUrl && <a href={evidence.sourceUrl} target="_blank" rel="noreferrer">Open cited source</a>}</blockquote>}
                          {result.status === 'needs_review' && requirement && <form className="grantly-review-form" onSubmit={(event) => { void approveRequirement(event, scholarship, requirement); }}>
                            <strong>Confirm the source value before approval</strong>
                            <p>This does not approve the displayed machine extraction. Enter the value you verified from the cited source.</p>
                            <label className="field-label">Reviewer-confirmed value
                              <small>
                                {requirement.expectedCurrency ? `Currency: ${requirement.expectedCurrency}` : ''}
                                {requirement.expectedPeriod ? ` · Period: ${requirement.expectedPeriod}` : ''}
                                {requirement.expectedValueScale ? ` · Scale: ${requirement.expectedValueScale}` : ''}
                                {!requirement.expectedCurrency && !requirement.expectedPeriod && !requirement.expectedValueScale
                                  ? 'Enter the value in the units shown by the source quotation.'
                                  : ' · Enter the value confirmed from the source quotation.'}
                              </small>
                              <input
                                required
                                value={reviewDrafts[requirement.id]?.value ?? ''}
                                onChange={(event) => setReviewDrafts((current) => ({
                                  ...current,
                                  [requirement.id]: { value: event.target.value, reason: current[requirement.id]?.reason ?? '' },
                                }))}
                                placeholder="Enter a value confirmed from the quotation"
                              />
                            </label>
                            <label className="field-label">Review reason
                              <textarea
                                required
                                minLength={8}
                                maxLength={1000}
                                value={reviewDrafts[requirement.id]?.reason ?? ''}
                                onChange={(event) => setReviewDrafts((current) => ({
                                  ...current,
                                  [requirement.id]: { value: current[requirement.id]?.value ?? '', reason: event.target.value },
                                }))}
                                placeholder="Explain how you confirmed the value"
                              />
                            </label>
                            <button className="primary-button" type="submit" disabled={busy}>Approve reviewer-confirmed value</button>
                          </form>}
                        </div>;
                      })}
                    </div>
                    {!!scholarship.requirementHistory?.length && <div className="grantly-requirement-history">
                      <h4>Historical requirements · not evaluated</h4>
                      <div className="grantly-requirement-list">
                        {scholarship.requirementHistory.map((requirement) => <div className="grantly-requirement" key={requirement.id}>
                          <div><strong>{requirement.label}</strong><span className={`grantly-result-status status-${requirement.compilationStatus ?? 'superseded'}`}>{formatRequirementStatus(requirement.compilationStatus ?? 'superseded')}</span></div>
                          {requirement.sourceEvidence && <blockquote><span>{requirement.sourceEvidence.sourceId} · claim {requirement.sourceEvidence.claimId} · page {requirement.sourceEvidence.pageNumber}</span>“{requirement.sourceEvidence.quotation}”</blockquote>}
                        </div>)}
                      </div>
                    </div>}
                    {!!scholarship.factHistory?.length && <div className="grantly-requirement-history">
                      <h4>Historical award and deadline facts · not current</h4>
                      <p className="grantly-review-notice">These records are retained for audit history and are not used as current values, eligibility inputs, or recommendation factors.</p>
                      <div className="grantly-requirement-list">
                        {scholarship.factHistory.map((fact) => <div className="grantly-requirement" key={fact.id}>
                          <div>
                            <strong>{fact.factType === 'award_amount' ? 'Historical award amount' : 'Historical deadline'}</strong>
                            <span className={`grantly-result-status status-${fact.status}`}>{fact.status === 'needs_review' ? 'Needs review' : 'Superseded'}</span>
                          </div>
                          <p>{fact.factType === 'award_amount' ? formatAmount(Number(fact.value), fact.currency) : fact.value}{fact.applicationCycle ? ` · ${fact.applicationCycle}` : ''}{fact.paymentPeriod ? ` · ${statusLabel(fact.paymentPeriod)}` : ''}</p>
                          {fact.verificationNote && <p>{fact.verificationNote}</p>}
                          <blockquote>
                            <span>{fact.sourceEvidence.sourceName} · claim {fact.sourceEvidence.claimId} · page {fact.sourceEvidence.pageNumber}</span>
                            “{fact.sourceEvidence.quotation}”
                            {fact.sourceEvidence.sourceUrl && <a href={fact.sourceEvidence.sourceUrl} target="_blank" rel="noreferrer">Open cited source</a>}
                          </blockquote>
                        </div>)}
                      </div>
                    </div>}
                  </details>}
                  {isDemo && <p className="grantly-demo-note">Fictional example only. This is not a real scholarship or verified funding offer and must not be used to make an application decision.</p>}
                  <div className="grantly-card-actions">
                    <button className="secondary-button" type="button" onClick={() => toggleSaved(scholarship.id)} disabled={busy}><Bookmark size={14} />{savedIds.includes(scholarship.id) ? 'Saved' : 'Save'}</button>
                    <button className="secondary-button" type="button" onClick={() => toggleComparison(scholarship.id)}>{comparisonIds.includes(scholarship.id) ? 'Selected' : 'Compare'}</button>
                    <button className="secondary-button" type="button" onClick={() => void evaluateEligibility(scholarship.id)} disabled={busy}>Evaluate eligibility</button>
                    <button className="primary-button" type="button" onClick={() => startApplication(scholarship.id)} disabled={busy || alreadyApplied}>{alreadyApplied ? 'In application tracker' : 'Track application'}</button>
                  </div>
                </article>;
              })}
            </div>}
          </section>}

          {workflow === 'profile' && <section className="grantly-section grantly-profile-grid">
            <form className="grantly-panel" onSubmit={saveProfile}>
              <div className="grantly-section-heading"><div><span className="step-label">YOUR INFORMATION</span><h2>Student profile</h2><p>Missing or incomparable data stays unresolved; no score or currency conversion is assumed.</p></div></div>
              <div className="grantly-form-grid">
                <label className="field-label">Full name<input value={profile.name} onChange={(event) => profileField('name', event.target.value)} maxLength={200} /></label>
                <label className="field-label">Account email<input value={profile.email} readOnly /></label>
                <label className="field-label">Date of birth<input type="date" value={profile.dateOfBirth || ''} onChange={(event) => profileField('dateOfBirth', event.target.value || null)} /></label>
                <label className="field-label">Phone number<input type="tel" value={profile.phone || ''} onChange={(event) => profileField('phone', event.target.value || null)} maxLength={30} /></label>
                <label className="field-label">District<input value={profile.district || ''} onChange={(event) => profileField('district', event.target.value || null)} maxLength={100} /></label>
                <label className="field-label">Institution name<input value={profile.institutionName || ''} onChange={(event) => profileField('institutionName', event.target.value || null)} maxLength={200} /></label>
                <label className="field-label">University or board<input value={profile.universityOrBoard || ''} onChange={(event) => profileField('universityOrBoard', event.target.value || null)} maxLength={200} /></label>
                <label className="field-label">Course<input value={profile.course || ''} onChange={(event) => profileField('course', event.target.value || null)} maxLength={200} /></label>
                <label className="field-label">Specialization<input value={profile.specialization || ''} onChange={(event) => profileField('specialization', event.target.value || null)} maxLength={200} /></label>
                <label className="field-label">Current academic year<input value={profile.currentAcademicYear || ''} onChange={(event) => profileField('currentAcademicYear', event.target.value || null)} maxLength={30} /></label>
                <label className="field-label">Current semester/year<input value={profile.currentSemesterOrYear || ''} onChange={(event) => profileField('currentSemesterOrYear', event.target.value || null)} maxLength={30} /></label>
                <label className="field-label">Admission year<input type="number" min="1950" max="2100" value={profile.admissionYear || ''} onChange={(event) => profileField('admissionYear', event.target.value || null)} /></label>
                <label className="field-label">Study level<select value={profile.level || ''} onChange={(event) => profileField('level', STUDY_LEVELS.find((value) => value === event.target.value) ?? null)}><option value="">Not provided</option>{STUDY_LEVELS.map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select></label>
                <label className="field-label">Academic score (preserve original value)<input type="number" min="0" max="100" step="any" value={profile.gpa ?? ''} onChange={(event) => profileField('gpa', event.target.value === '' ? null : Number(event.target.value))} /></label>
                <label className="field-label">Score scale (CGPA or percentage)<input value={profile.gpaScale || profile.gradingScale || ''} onChange={(event) => profileField('gpaScale', event.target.value || null)} placeholder="e.g. 10, 4, or percentage" maxLength={40} /></label>
                <label className="field-label">Percentage, if applicable<input type="number" min="0" max="100" step="any" value={profile.percentage ?? ''} onChange={(event) => profileField('percentage', event.target.value === '' ? null : Number(event.target.value))} /></label>
                <label className="field-label">CGPA, if applicable<input type="number" min="0" max="100" step="any" value={profile.cgpa ?? ''} onChange={(event) => profileField('cgpa', event.target.value === '' ? null : Number(event.target.value))} /></label>
                <label className="field-label">Family income<input type="number" min="0" step="any" value={profile.familyIncome ?? ''} onChange={(event) => profileField('familyIncome', event.target.value === '' ? null : Number(event.target.value))} /></label>
                <label className="field-label">Income period<select value={profile.incomePeriod || ''} onChange={(event) => profileField('incomePeriod', event.target.value === 'annual' || event.target.value === 'monthly' ? event.target.value : null)}><option value="">Not provided</option><option value="annual">Annual</option><option value="monthly">Monthly</option></select></label>
                <label className="field-label">Income currency<input value={profile.incomeCurrency || ''} onChange={(event) => profileField('incomeCurrency', event.target.value.toUpperCase() || null)} placeholder="e.g. INR" maxLength={8} /></label>
                <label className="field-label">Income source<input value={profile.incomeSource || ''} onChange={(event) => profileField('incomeSource', event.target.value || null)} maxLength={200} /></label>
                <label className="field-label">Applicant category<input value={profile.category || ''} onChange={(event) => profileField('category', event.target.value || null)} maxLength={80} /></label>
                <label className="field-label">Domicile<input value={profile.domicile || ''} onChange={(event) => profileField('domicile', event.target.value || null)} maxLength={100} /></label>
                <label className="field-label">Disability status, if relevant<input value={profile.disabilityStatus || ''} onChange={(event) => profileField('disabilityStatus', event.target.value || null)} maxLength={100} /></label>
                <label className="field-label">State / territory<input value={profile.state || ''} onChange={(event) => profileField('state', event.target.value || null)} maxLength={100} /></label>
                <label className="field-label">Age<input type="number" min="0" max="120" value={profile.age ?? ''} onChange={(event) => profileField('age', event.target.value === '' ? null : Number(event.target.value))} /></label>
                <label className="field-label">Age as-of date<input type="date" value={profile.ageAsOfDate || ''} onChange={(event) => profileField('ageAsOfDate', event.target.value || null)} /></label>
              </div>
              <div className="grantly-card-actions"><span className="grantly-muted"><ShieldCheck size={14} /> Private to your account</span><button className="primary-button" type="submit" disabled={busy}>Save profile</button></div>
            </form>

            <div className="grantly-panel">
              <div className="grantly-section-heading"><div><span className="step-label">DOCUMENT CHECKLIST</span><h2>Document records</h2><p>Only names and statuses are stored here. This does not upload a file or verify a document.</p></div></div>
              <form className="grantly-document-form" onSubmit={addDocument}>
                <label className="field-label">Document name<input required value={documentLabel} onChange={(event) => setDocumentLabel(event.target.value)} maxLength={200} placeholder="Academic transcript" /></label>
                <label className="field-label">Category<select value={documentCategory} onChange={(event) => setDocumentCategory(event.target.value)}><option>Academic</option><option>Financial</option><option>Identity</option><option>Other</option></select></label>
                <button className="secondary-button" type="submit" disabled={busy || !documentLabel.trim()}>Mark as uploaded</button>
              </form>
              {!documents.length ? <p className="grantly-empty-copy">No document records yet.</p> : <div className="grantly-document-list">{documents.map((document) => <article key={document.id}>
                <div><strong>{document.label}</strong><span>{document.category} · {statusLabel(document.status)}</span></div>
                <div className="grantly-document-actions">
                  {document.status !== 'issuer_verified' && <select aria-label={`Set ${document.label} status`} value={document.status} disabled={busy} onChange={(event) => changeDocumentStatus(document, event.target.value === 'uploaded' ? 'uploaded' : 'missing')}><option value="missing">Missing</option><option value="uploaded">Uploaded, unverified</option></select>}
                  <label className="secondary-button grantly-upload-button">Upload private file
                    <input type="file" accept=".pdf,.jpg,.jpeg,.png,application/pdf,image/jpeg,image/png" disabled={busy} onChange={(event) => { const file = event.target.files?.[0]; if (file) void uploadDocument(document, file); event.target.value = ''; }} />
                  </label>
                  {document.originalFilename && <a className="secondary-button" href={`${API_BASE}/api/grantly/documents/${encodeURIComponent(document.id)}/download`} target="_blank" rel="noreferrer">Preview</a>}
                  {document.status === 'issuer_verified' && <span className="grantly-verified"><ShieldCheck size={13} /> Issuer verified</span>}
                  {document.status === 'user_confirmed' && <span className="grantly-muted">User confirmed</span>}
                  {document.status === 'expired' && <span className="grantly-muted">Expired</span>}
                </div>
              </article>)}</div>}
            </div>
          </section>}

          {workflow === 'applications' && <section className="grantly-section">
            <div className="grantly-section-heading"><div><span className="step-label">APPLICATION LIFECYCLE</span><h2>Preparation tracker</h2><p>Ready and submitted states require current eligibility, an open deadline, and a complete checklist.</p></div><span className="grantly-count">{applications.length} tracked</span></div>
            {!applications.length && !savedUntracked.length ? <div className="grantly-empty"><Bookmark size={20} /><div><strong>No applications tracked</strong><p>Track a saved or source-linked opportunity to start a checklist.</p></div></div> : <div className="grantly-application-list">
              {savedUntracked.map(({ scholarship }) => <article className="grantly-panel grantly-application" key={`saved-${scholarship.id}`}>
                <div className="grantly-section-heading"><div><span className="step-label">SAVED OPPORTUNITY</span><h3>{scholarship.title}</h3></div><button className="primary-button" type="button" onClick={() => startApplication(scholarship.id)} disabled={busy}>Start tracking</button></div>
                <p className="grantly-muted">This saved opportunity is not yet in your application tracker.</p>
              </article>)}
              {applications.map((application) => {
              const recommendation = recommendations.find((item) => item.scholarship.id === application.scholarshipId);
              return <article className="grantly-panel grantly-application" key={application.id}>
                <div className="grantly-section-heading"><div><span className="step-label">{recommendation?.scholarship.title || application.scholarshipId}</span><h3>{application.stage.replaceAll('_', ' ')}</h3></div>
                  <label className="grantly-stage-label">Stage<select value={application.stage} disabled={busy} onChange={(event) => updateApplicationStage(application, event.target.value)}>{['saved', 'preparing', 'ready', 'applied', 'under_review', 'completed'].map((stage) => <option key={stage} value={stage}>{stage.replaceAll('_', ' ')}</option>)}</select></label>
                </div>
                <div className="grantly-checklist">{application.checklist.map((item) => <label key={item.id}><input type="checkbox" checked={item.completed} disabled={busy || ['applied', 'under_review', 'completed'].includes(application.stage)} onChange={(event) => updateChecklist(application, item.id, event.target.checked)} /><span>{item.task}</span></label>)}</div>
                <p className="grantly-muted">Deadline snapshot: {application.deadline || 'Unavailable'} · Checklist progress {application.checklist.filter((item) => item.completed).length}/{application.checklist.length}</p>
              </article>;
            })}</div>}
          </section>}
        </>}
      </>}

      {user && workflow === 'profile' && <p className="grantly-footer"><span>Profile facts and document statuses are user-provided unless marked verified.</span></p>}
    </section>
  );
}
