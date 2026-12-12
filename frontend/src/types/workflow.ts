export type AppWorkflow =
  | 'today'
  | 'opportunities'
  | 'audit'
  | 'applications'
  | 'documents'
  | 'profile';

export type ProofPathWorkflow = Exclude<AppWorkflow, 'audit'>;
