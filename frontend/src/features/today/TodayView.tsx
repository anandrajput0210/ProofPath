import { ArrowRight, CalendarCheck, CheckCircle2, FileText, UserRound } from 'lucide-react';
import { generateNextActions } from '../../engine/eligibility';
import type { ScholarshipRecommendation } from '../../engine/recommendations';
import type { Application, StudentProfile } from '../../types/grantly';
import type { AppWorkflow } from '../../types/workflow';
import type { WorkspaceDocument } from '../documents/DocumentCenter';

type TrackedApplication = Omit<Application, 'id'> & { id: string };

export default function TodayView({
  recommendations,
  applications,
  documents,
  profile,
  onNavigate,
}: {
  recommendations: ScholarshipRecommendation[];
  applications: TrackedApplication[];
  documents: WorkspaceDocument[];
  profile: StudentProfile;
  onNavigate: (workflow: AppWorkflow) => void;
}) {
  const actions = recommendations.flatMap(({ scholarship, assessment }) => {
    if (scholarship.provenance === 'fictional_demo') return [];
    const application = applications.find((item) => item.scholarshipId === scholarship.id);
    return generateNextActions(assessment, scholarship, application).map((action) => ({
      ...action,
      scholarshipName: scholarship.title,
    }));
  }).slice(0, 5);
  const incompleteApplications = applications.filter((application) =>
    application.checklist.some((item) => !item.completed),
  ).length;
  const missingProfile = !profile.level || profile.gpa === null || profile.familyIncome === null ||
    !profile.category || !profile.state;
  const verifiedDocuments = documents.filter((document) =>
    document.status === 'issuer_verified' || document.status === 'user_confirmed',
  ).length;

  return (
    <section className="today-view" aria-labelledby="today-title">
      <h2 className="visually-hidden" id="today-title">Today action center</h2>
      <div className="today-stat-grid" aria-label="Workspace summary">
        <article><span>Opportunities</span><strong>{recommendations.length}</strong><small>Includes clearly labelled fictional examples</small></article>
        <article><span>Applications in progress</span><strong>{applications.length}</strong><small>{incompleteApplications} with checklist tasks remaining</small></article>
        <article><span>Documents verified</span><strong>{verifiedDocuments} / {documents.length}</strong><small>Issuer verification is distinct from upload</small></article>
        <article><span>Profile</span><strong>{missingProfile ? 'In progress' : 'Ready'}</strong><small>{missingProfile ? 'Some eligibility facts are not provided' : 'Core eligibility facts are available'}</small></article>
      </div>

      <div className="today-content-grid">
        <section className="today-panel" aria-labelledby="today-actions-title">
          <div className="grantly-section-heading">
            <div><span className="step-label">PRIORITIZED FROM YOUR WORKSPACE</span><h2 id="today-actions-title">Next actions</h2></div>
            <CalendarCheck size={19} aria-hidden="true" />
          </div>
          {actions.length ? (
            <div className="today-action-list">
              {actions.map((action) => (
                <article className="today-action" key={action.id}>
                  <span className={`priority-pill priority-${action.priority}`}>{action.priority}</span>
                  <div><strong>{action.title}</strong><p>{action.scholarshipName}</p></div>
                  <button className="text-button" type="button" onClick={() => onNavigate('opportunities')}>Review</button>
                </article>
              ))}
            </div>
          ) : (
            <div className="today-empty">
              <CheckCircle2 size={19} aria-hidden="true" />
              <div><strong>No deadline-driven actions right now</strong><p>Review your opportunity list and official source dates before deciding what to apply for.</p></div>
            </div>
          )}
          <button className="today-link" type="button" onClick={() => onNavigate('applications')}>Open application tracker <ArrowRight size={15} /></button>
        </section>

        <section className="today-panel today-quick-links" aria-labelledby="today-setup-title">
          <div className="grantly-section-heading">
            <div><span className="step-label">KEEP THINGS CURRENT</span><h2 id="today-setup-title">Your workspace</h2></div>
          </div>
          <button type="button" onClick={() => onNavigate('opportunities')}><FileText size={17} /><span><strong>Explore opportunities</strong><small>Check evidence, fit, awards, and deadlines</small></span><ArrowRight size={15} /></button>
          <button type="button" onClick={() => onNavigate('profile')}><UserRound size={17} /><span><strong>Student profile</strong><small>Update facts used for matching</small></span><ArrowRight size={15} /></button>
          <button type="button" onClick={() => onNavigate('documents')}><FileText size={17} /><span><strong>Document center</strong><small>Track document status and uploads</small></span><ArrowRight size={15} /></button>
          <button type="button" onClick={() => onNavigate('audit')}><FileText size={17} /><span><strong>Audit a source</strong><small>Inspect requirements with page-linked quotes</small></span><ArrowRight size={15} /></button>
        </section>
      </div>
    </section>
  );
}
