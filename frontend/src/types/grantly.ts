export type RequirementStatus =
  | 'matched'
  | 'not_matched'
  | 'needs_verification'
  | 'needs_review'
  | 'document_missing'
  | 'unresolved';

export type RequirementOperator =
  | 'equals'
  | 'not_equals'
  | 'greater_than'
  | 'less_than'
  | 'greater_than_or_equal'
  | 'less_than_or_equal'
  | 'one_of'
  | 'exists';

export type RequirementScalar = string | number | boolean;
export type StudyLevel = 'school' | 'diploma' | 'undergraduate' | 'postgraduate' | 'doctoral' | 'other';
export type ApplicantCategory = 'general' | 'obc' | 'sc' | 'st' | 'ews' | 'other';
export type ScholarshipCategory = 'merit' | 'need_based' | 'diversity' | 'stem' | 'other';
export type ApplicationStage = 'saved' | 'preparing' | 'ready' | 'applied' | 'under_review' | 'completed';
export type RequirementCompilationStatus = 'compiled' | 'needs_review' | 'disabled' | 'superseded';

export type SourceEvidence = {
  projectId?: string;
  sourceId: string | null;
  claimId: string;
  sourceUrl: string | null;
  quotation: string;
  pageNumber: number;
  validationStatus: 'exact_match' | 'normalized_match';
  claimText: string;
  applicationCycle: string | null;
  applicantCategory: string | null;
};

export type ScholarshipRequirement = {
  id: string;
  label: string;
  field: string;
  operator: RequirementOperator;
  expectedValue?: RequirementScalar | RequirementScalar[] | null;
  expectedValueScale?: string | null;
  expectedPeriod?: 'annual' | 'monthly' | null;
  expectedCurrency?: string | null;
  expectedAsOfDate?: string | null;
  requiredDocumentId?: string;
  failureAction?: string;
  enabled?: boolean;
  isDisabled?: boolean;
  isUserOverridden?: boolean;
  compilationStatus?: RequirementCompilationStatus;
  parseMethod?: 'deterministic' | 'gemini';
  originalMachineOperator?: RequirementOperator;
  originalMachineValue?: RequirementScalar | RequirementScalar[] | null;
  normalizedValue?: string | null;
  normalizationDetails?: Record<string, unknown> | null;
  extractedUnit?: string | null;
  verificationNote?: string | null;
  reviewedAt?: string | null;
  reviewReason?: string | null;
  sourceEvidence?: SourceEvidence;
};

export type Scholarship = {
  id: string;
  title: string;
  provider: string;
  amount: number | null;
  currency?: string | null;
  deadline: string | null;
  studyLevel: StudyLevel | 'all';
  category: ScholarshipCategory;
  description: string;
  requirements: ScholarshipRequirement[];
  requirementHistory?: ScholarshipRequirement[];
  factHistory?: ScholarshipFactHistoryEntry[];
  sourceUrl: string | null;
  provenance: 'fictional_demo' | 'verified_import' | 'user_created' | 'proofpath_compiled';
  ownerUserId?: string | null;
  academicYear?: string | null;
  applicationStartDate?: string | null;
  schemeStatus?: 'unknown' | 'open' | 'closed' | 'paused' | 'superseded';
  eligibleStates?: string[];
  eligibleCourses?: string[];
  eligibleInstitutions?: string[];
  requiredDocuments?: string[];
  applicationUrl?: string | null;
  applicationMode?: 'online' | 'offline' | 'both' | 'unknown';
  sourceVerificationStatus?: string;
  reviewStatus?: string;
  sourceRevisionDate?: string | null;
  lastVerifiedAt?: string | null;
  sourceQuality?: Record<string, RequirementScalar | null> | null;
  sourceEvidence?: ScholarshipRegistryEvidence[];
  revisionHistory?: Array<{
    id: string;
    title: string;
    academicYear: string | null;
    deadline: string | null;
    schemeStatus: string;
    sourceRevisionDate: string | null;
    lastVerifiedAt: string | null;
  }>;
};

export type ScholarshipRegistryEvidence = {
  id: string;
  field: string;
  originalWording: string;
  normalizedValue: unknown;
  quotation: string;
  verificationStatus: string;
  reviewReason?: string | null;
  reviewedAt?: string | null;
};

export type ScholarshipFactHistoryEntry = {
  id: string;
  factType: 'award_amount' | 'deadline';
  value: string;
  currency: string | null;
  paymentPeriod: string | null;
  applicationCycle: string | null;
  status: 'superseded' | 'needs_review';
  verificationNote: string | null;
  sourceEvidence: {
    sourceId: string | null;
    claimId: string;
    sourceName: string;
    sourceUrl: string | null;
    quotation: string;
    pageNumber: number;
    validationStatus: string;
  };
};

export type StudentProfile = {
  name: string;
  email: string;
  dateOfBirth?: string | null;
  phone?: string | null;
  district?: string | null;
  institutionName?: string | null;
  universityOrBoard?: string | null;
  course?: string | null;
  specialization?: string | null;
  currentAcademicYear?: string | null;
  academicYear?: string | null;
  currentSemesterOrYear?: string | null;
  admissionYear?: string | null;
  previousExaminationResults?: Record<string, RequirementScalar | null>;
  percentage?: number | null;
  cgpa?: number | null;
  gradingScale?: string | null;
  incomeSource?: string | null;
  incomeCertificateDetails?: Record<string, RequirementScalar | null>;
  domicile?: string | null;
  disabilityStatus?: string | null;
  level: StudyLevel | null;
  gpa: number | null;
  gpaScale: string | null;
  familyIncome: number | null;
  incomePeriod: 'annual' | 'monthly' | null;
  incomeCurrency: string | null;
  category: ApplicantCategory | string | null;
  state: string | null;
  age: number | null;
  ageAsOfDate: string | null;
  attributes: Record<string, RequirementScalar | null>;
};

export type DocumentRecord = {
  id: string;
  category: string;
  label: string;
  status: 'missing' | 'uploaded' | 'verified';
  updatedAt: string;
};

export type RequirementResult = {
  requirementId: string;
  label: string;
  status: RequirementStatus;
  explanation: string;
  nextAction?: string;
  evidence?: SourceEvidence;
};

export type EligibilityAssessment = {
  scholarshipId: string;
  results: RequirementResult[];
  blockers: RequirementResult[];
  canApply: boolean;
  readinessScore: number | null;
  decisionStatus: 'eligible' | 'not_eligible' | 'insufficient_information';
};

export type ChecklistItem = {
  id: string;
  task: string;
  completed: boolean;
};

export type Application = {
  id?: string;
  scholarshipId: string;
  stage: ApplicationStage;
  checklist: ChecklistItem[];
  deadline: string | null;
};

export type ActionItem = {
  id: string;
  priority: 'high' | 'medium' | 'low';
  title: string;
  description: string;
  scholarshipId?: string;
  actionType: 'verify_profile' | 'upload_document' | 'review_deadline' | 'review_requirement';
};

export type AppState = {
  profile: StudentProfile;
  documents: DocumentRecord[];
  applications: Application[];
  savedScholarshipIds: string[];
};
