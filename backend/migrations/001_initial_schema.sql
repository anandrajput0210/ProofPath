-- ProofPath Phase 5 initial PostgreSQL schema.
-- FastAPI also creates missing tables automatically via SQLAlchemy metadata.
-- Apply this once only when doing a manual Supabase/PostgreSQL setup.

CREATE TABLE research_projects (
	id VARCHAR(36) NOT NULL, 
	access_token_hash VARCHAR(64) NOT NULL, 
	scholarship_name VARCHAR(200) NOT NULL, 
	target_application_cycle VARCHAR(80), 
	applicant_category VARCHAR(120), 
	input_version INTEGER NOT NULL, 
	latest_completed_run_id VARCHAR(36), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id)
);

CREATE TABLE analysis_runs (
	id VARCHAR(36) NOT NULL, 
	project_id VARCHAR(36) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	input_version INTEGER NOT NULL, 
	input_snapshot JSON NOT NULL, 
	model_name VARCHAR(120) NOT NULL, 
	prompt_version VARCHAR(80) NOT NULL, 
	report_json JSON, 
	error_message TEXT, 
	started_at TIMESTAMP WITH TIME ZONE, 
	completed_at TIMESTAMP WITH TIME ZONE, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE CASCADE
);

CREATE TABLE project_requirements (
	id VARCHAR(36) NOT NULL, 
	project_id VARCHAR(36) NOT NULL, 
	requirement_key VARCHAR(60) NOT NULL, 
	requirement_name VARCHAR(160) NOT NULL, 
	description VARCHAR(500) NOT NULL, 
	enabled BOOLEAN NOT NULL, 
	selected_subfields JSON NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_project_requirement_key UNIQUE (project_id, requirement_key), 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE CASCADE
);

CREATE TABLE project_sources (
	id VARCHAR(36) NOT NULL, 
	project_id VARCHAR(36) NOT NULL, 
	source_type VARCHAR(12) NOT NULL, 
	source_name VARCHAR(180) NOT NULL, 
	source_url VARCHAR(2048), 
	source_hash VARCHAR(64) NOT NULL, 
	pages_reviewed INTEGER NOT NULL, 
	pages_with_text INTEGER NOT NULL, 
	pages_without_text INTEGER NOT NULL, 
	review_completeness VARCHAR(16) NOT NULL, 
	processing_status VARCHAR(16) NOT NULL, 
	error_message TEXT, 
	page_texts JSON NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_project_source_hash UNIQUE (project_id, source_hash), 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE CASCADE
);

CREATE TABLE run_claims (
	id VARCHAR(36) NOT NULL, 
	run_id VARCHAR(36) NOT NULL, 
	project_id VARCHAR(36) NOT NULL, 
	source_id VARCHAR(36) NOT NULL, 
	requirement_key VARCHAR(60) NOT NULL, 
	page_number INTEGER NOT NULL, 
	validation_status VARCHAR(32) NOT NULL, 
	payload JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(run_id) REFERENCES analysis_runs (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE CASCADE, 
	FOREIGN KEY(source_id) REFERENCES project_sources (id) ON DELETE CASCADE
);

CREATE TABLE run_findings (
	id VARCHAR(36) NOT NULL, 
	run_id VARCHAR(36) NOT NULL, 
	project_id VARCHAR(36) NOT NULL, 
	requirement_key VARCHAR(60) NOT NULL, 
	finding_type VARCHAR(60) NOT NULL, 
	severity VARCHAR(16) NOT NULL, 
	payload JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(run_id) REFERENCES analysis_runs (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE CASCADE
);

CREATE TABLE run_verification_tasks (
	id VARCHAR(36) NOT NULL, 
	run_id VARCHAR(36) NOT NULL, 
	project_id VARCHAR(36) NOT NULL, 
	requirement_key VARCHAR(60), 
	priority VARCHAR(16) NOT NULL, 
	payload JSON NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(run_id) REFERENCES analysis_runs (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE CASCADE
);

CREATE TABLE finding_claims (
	id VARCHAR(36) NOT NULL, 
	finding_id VARCHAR(36) NOT NULL, 
	claim_id VARCHAR(36) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_finding_claim UNIQUE (finding_id, claim_id), 
	FOREIGN KEY(finding_id) REFERENCES run_findings (id) ON DELETE CASCADE, 
	FOREIGN KEY(claim_id) REFERENCES run_claims (id) ON DELETE CASCADE
);

CREATE UNIQUE INDEX ix_research_projects_access_token_hash ON research_projects (access_token_hash);

CREATE INDEX ix_analysis_runs_project_id ON analysis_runs (project_id);

CREATE INDEX ix_analysis_runs_status ON analysis_runs (status);

CREATE UNIQUE INDEX uq_active_analysis_run_per_project ON analysis_runs (project_id) WHERE status IN ('queued', 'running');

CREATE INDEX ix_project_requirements_project_id ON project_requirements (project_id);

CREATE INDEX ix_project_sources_project_id ON project_sources (project_id);

CREATE INDEX ix_run_claims_project_id ON run_claims (project_id);

CREATE INDEX ix_run_claims_requirement_key ON run_claims (requirement_key);

CREATE INDEX ix_run_claims_run_id ON run_claims (run_id);

CREATE INDEX ix_run_claims_source_id ON run_claims (source_id);

CREATE INDEX ix_run_findings_project_id ON run_findings (project_id);

CREATE INDEX ix_run_findings_requirement_key ON run_findings (requirement_key);

CREATE INDEX ix_run_findings_run_id ON run_findings (run_id);

CREATE INDEX ix_run_verification_tasks_project_id ON run_verification_tasks (project_id);

CREATE INDEX ix_run_verification_tasks_requirement_key ON run_verification_tasks (requirement_key);

CREATE INDEX ix_run_verification_tasks_run_id ON run_verification_tasks (run_id);

CREATE INDEX ix_finding_claims_claim_id ON finding_claims (claim_id);

CREATE INDEX ix_finding_claims_finding_id ON finding_claims (finding_id);
