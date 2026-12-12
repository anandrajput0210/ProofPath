export type AppWorkflow =
  | 'today'
  | 'opportunities'
  | 'audit'
  | 'applications'
  | 'documents'
  | 'profile';

export type GrantProofWorkflow = Exclude<AppWorkflow, 'audit'>;
