import type { FormEvent } from 'react';
import { ShieldCheck } from 'lucide-react';
import type { StudentProfile } from '../../types/grantly';

const studyLevels: NonNullable<StudentProfile['level']>[] = [
  'school',
  'diploma',
  'undergraduate',
  'postgraduate',
  'doctoral',
  'other',
];

type ProfileChange = <Key extends keyof StudentProfile>(
  key: Key,
  value: StudentProfile[Key],
) => void;

export default function ProfileForm({
  profile,
  busy,
  onChange,
  onSave,
}: {
  profile: StudentProfile;
  busy: boolean;
  onChange: ProfileChange;
  onSave: (event: FormEvent<HTMLFormElement>) => void;
}) {
  return (
    <form className="grantly-panel" onSubmit={onSave}>
      <div className="grantly-section-heading"><div><span className="step-label">YOUR INFORMATION</span><h2>Student profile</h2><p>Missing or incomparable data stays unresolved; no score or currency conversion is assumed.</p></div></div>
      <div className="grantly-form-grid">
        <label className="field-label">Full name<input value={profile.name} onChange={(event) => onChange('name', event.target.value)} maxLength={200} /></label>
        <label className="field-label">Account email<input value={profile.email} readOnly /></label>
        <label className="field-label">Date of birth<input type="date" value={profile.dateOfBirth || ''} onChange={(event) => onChange('dateOfBirth', event.target.value || null)} /></label>
        <label className="field-label">Phone number<input type="tel" value={profile.phone || ''} onChange={(event) => onChange('phone', event.target.value || null)} maxLength={30} /></label>
        <label className="field-label">District<input value={profile.district || ''} onChange={(event) => onChange('district', event.target.value || null)} maxLength={100} /></label>
        <label className="field-label">Institution name<input value={profile.institutionName || ''} onChange={(event) => onChange('institutionName', event.target.value || null)} maxLength={200} /></label>
        <label className="field-label">University or board<input value={profile.universityOrBoard || ''} onChange={(event) => onChange('universityOrBoard', event.target.value || null)} maxLength={200} /></label>
        <label className="field-label">Course<input value={profile.course || ''} onChange={(event) => onChange('course', event.target.value || null)} maxLength={200} /></label>
        <label className="field-label">Specialization<input value={profile.specialization || ''} onChange={(event) => onChange('specialization', event.target.value || null)} maxLength={200} /></label>
        <label className="field-label">Current academic year<input value={profile.currentAcademicYear || ''} onChange={(event) => onChange('currentAcademicYear', event.target.value || null)} maxLength={30} /></label>
        <label className="field-label">Current semester/year<input value={profile.currentSemesterOrYear || ''} onChange={(event) => onChange('currentSemesterOrYear', event.target.value || null)} maxLength={30} /></label>
        <label className="field-label">Admission year<input type="number" min="1950" max="2100" value={profile.admissionYear || ''} onChange={(event) => onChange('admissionYear', event.target.value || null)} /></label>
        <label className="field-label">Study level<select value={profile.level || ''} onChange={(event) => onChange('level', studyLevels.find((value) => value === event.target.value) ?? null)}><option value="">Not provided</option>{studyLevels.map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}</select></label>
        <label className="field-label">Academic score (preserve original value)<input type="number" min="0" max="100" step="any" value={profile.gpa ?? ''} onChange={(event) => onChange('gpa', event.target.value === '' ? null : Number(event.target.value))} /></label>
        <label className="field-label">Score scale (CGPA or percentage)<input value={profile.gpaScale || profile.gradingScale || ''} onChange={(event) => onChange('gpaScale', event.target.value || null)} placeholder="e.g. 10, 4, or percentage" maxLength={40} /></label>
        <label className="field-label">Percentage, if applicable<input type="number" min="0" max="100" step="any" value={profile.percentage ?? ''} onChange={(event) => onChange('percentage', event.target.value === '' ? null : Number(event.target.value))} /></label>
        <label className="field-label">CGPA, if applicable<input type="number" min="0" max="100" step="any" value={profile.cgpa ?? ''} onChange={(event) => onChange('cgpa', event.target.value === '' ? null : Number(event.target.value))} /></label>
        <label className="field-label">Family income<input type="number" min="0" step="any" value={profile.familyIncome ?? ''} onChange={(event) => onChange('familyIncome', event.target.value === '' ? null : Number(event.target.value))} /></label>
        <label className="field-label">Income period<select value={profile.incomePeriod || ''} onChange={(event) => onChange('incomePeriod', event.target.value === 'annual' || event.target.value === 'monthly' ? event.target.value : null)}><option value="">Not provided</option><option value="annual">Annual</option><option value="monthly">Monthly</option></select></label>
        <label className="field-label">Income currency<input value={profile.incomeCurrency || ''} onChange={(event) => onChange('incomeCurrency', event.target.value.toUpperCase() || null)} placeholder="e.g. INR" maxLength={8} /></label>
        <label className="field-label">Income source<input value={profile.incomeSource || ''} onChange={(event) => onChange('incomeSource', event.target.value || null)} maxLength={200} /></label>
        <label className="field-label">Applicant category<input value={profile.category || ''} onChange={(event) => onChange('category', event.target.value || null)} maxLength={80} /></label>
        <label className="field-label">Domicile<input value={profile.domicile || ''} onChange={(event) => onChange('domicile', event.target.value || null)} maxLength={100} /></label>
        <label className="field-label">Disability status, if relevant<input value={profile.disabilityStatus || ''} onChange={(event) => onChange('disabilityStatus', event.target.value || null)} maxLength={100} /></label>
        <label className="field-label">State / territory<input value={profile.state || ''} onChange={(event) => onChange('state', event.target.value || null)} maxLength={100} /></label>
        <label className="field-label">Age<input type="number" min="0" max="120" value={profile.age ?? ''} onChange={(event) => onChange('age', event.target.value === '' ? null : Number(event.target.value))} /></label>
        <label className="field-label">Age as-of date<input type="date" value={profile.ageAsOfDate || ''} onChange={(event) => onChange('ageAsOfDate', event.target.value || null)} /></label>
      </div>
      <div className="grantly-card-actions"><span className="grantly-muted"><ShieldCheck size={14} /> Private to your account</span><button className="primary-button" type="submit" disabled={busy}>Save profile</button></div>
    </form>
  );
}
