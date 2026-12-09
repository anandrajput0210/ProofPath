CREATE TABLE IF NOT EXISTS user_accounts (
	id VARCHAR(36) NOT NULL, 
	email VARCHAR(320) NOT NULL, 
	normalized_email VARCHAR(320) NOT NULL, 
	password_hash VARCHAR(255) NOT NULL, 
	is_active BOOLEAN NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_user_account_normalized_email UNIQUE (normalized_email)
);

CREATE TABLE IF NOT EXISTS student_documents (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	category VARCHAR(80) NOT NULL, 
	label VARCHAR(200) NOT NULL, 
	status VARCHAR(24) NOT NULL, 
	metadata_json JSON NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_student_documents_user_id ON student_documents (user_id);

CREATE TABLE IF NOT EXISTS student_profiles (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	name VARCHAR(200), 
	email VARCHAR(320), 
	study_level VARCHAR(40), 
	academic_score NUMERIC(12, 4), 
	gpa_scale VARCHAR(40), 
	family_income NUMERIC(16, 2), 
	income_period VARCHAR(16), 
	income_currency VARCHAR(8), 
	applicant_category VARCHAR(80), 
	state_or_territory VARCHAR(100), 
	age INTEGER, 
	age_as_of_date VARCHAR(10), 
	attributes JSON NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_student_profiles_user_id UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS user_sessions (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	session_token_hash VARCHAR(64) NOT NULL, 
	csrf_token_hash VARCHAR(64) NOT NULL, 
	expires_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	revoked_at TIMESTAMP WITH TIME ZONE, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_user_sessions_expires_at ON user_sessions (expires_at);

CREATE UNIQUE INDEX IF NOT EXISTS ix_user_sessions_session_token_hash ON user_sessions (session_token_hash);

CREATE INDEX IF NOT EXISTS ix_user_sessions_user_id ON user_sessions (user_id);

CREATE TABLE IF NOT EXISTS scholarship_records (
	id VARCHAR(36) NOT NULL, 
	owner_user_id VARCHAR(36), 
	project_id VARCHAR(36), 
	title VARCHAR(200) NOT NULL, 
	provider VARCHAR(200), 
	amount NUMERIC(16, 2), 
	currency VARCHAR(8), 
	deadline VARCHAR(10), 
	study_level VARCHAR(40), 
	category VARCHAR(40) NOT NULL, 
	description TEXT NOT NULL, 
	source_url VARCHAR(2048), 
	provenance VARCHAR(32) NOT NULL, 
	is_demo BOOLEAN NOT NULL, 
	application_cycle VARCHAR(80), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(owner_user_id) REFERENCES user_accounts (id) ON DELETE SET NULL, 
	UNIQUE (project_id), 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_scholarship_records_owner_user_id ON scholarship_records (owner_user_id);

CREATE INDEX IF NOT EXISTS ix_scholarship_records_provenance ON scholarship_records (provenance);

CREATE TABLE IF NOT EXISTS compiled_scholarship_facts (
	id VARCHAR(36) NOT NULL, 
	scholarship_id VARCHAR(36) NOT NULL, 
	project_id VARCHAR(36), 
	source_id VARCHAR(36), 
	claim_id VARCHAR(80) NOT NULL, 
	fingerprint VARCHAR(64) NOT NULL, 
	fact_type VARCHAR(32) NOT NULL, 
	value VARCHAR(120) NOT NULL, 
	currency VARCHAR(8), 
	payment_period VARCHAR(40), 
	source_url VARCHAR(2048), 
	source_name VARCHAR(180) NOT NULL, 
	quotation TEXT NOT NULL, 
	page_number INTEGER NOT NULL, 
	validation_status VARCHAR(32) NOT NULL, 
	original_claim_text TEXT NOT NULL, 
	application_cycle VARCHAR(80), 
	applicant_category VARCHAR(120), 
	compiler_version VARCHAR(24) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_compiled_scholarship_facts_fingerprint UNIQUE (fingerprint), 
	FOREIGN KEY(scholarship_id) REFERENCES scholarship_records (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE CASCADE, 
	FOREIGN KEY(source_id) REFERENCES project_sources (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_compiled_scholarship_facts_scholarship_id ON compiled_scholarship_facts (scholarship_id);

CREATE INDEX IF NOT EXISTS ix_compiled_scholarship_facts_source_id ON compiled_scholarship_facts (source_id);

CREATE TABLE IF NOT EXISTS saved_scholarships (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	scholarship_id VARCHAR(36) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_saved_scholarship_user_record UNIQUE (user_id, scholarship_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(scholarship_id) REFERENCES scholarship_records (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_saved_scholarships_scholarship_id ON saved_scholarships (scholarship_id);

CREATE INDEX IF NOT EXISTS ix_saved_scholarships_user_id ON saved_scholarships (user_id);

CREATE TABLE IF NOT EXISTS scholarship_requirements (
	id VARCHAR(36) NOT NULL, 
	scholarship_id VARCHAR(36) NOT NULL, 
	project_id VARCHAR(36), 
	source_id VARCHAR(36), 
	claim_id VARCHAR(80) NOT NULL, 
	fingerprint VARCHAR(64) NOT NULL, 
	requirement_key VARCHAR(60) NOT NULL, 
	label VARCHAR(500) NOT NULL, 
	field VARCHAR(80), 
	operator VARCHAR(40), 
	expected_value JSON, 
	original_claim_text TEXT NOT NULL, 
	required_document_id VARCHAR(120), 
	failure_action TEXT, 
	validation_status VARCHAR(32) NOT NULL, 
	compilation_status VARCHAR(24) NOT NULL, 
	source_url VARCHAR(2048), 
	source_name VARCHAR(180), 
	quotation TEXT NOT NULL, 
	page_number INTEGER NOT NULL, 
	application_cycle VARCHAR(80), 
	applicant_category VARCHAR(120), 
	normalized_value TEXT, 
	normalization_details JSON NOT NULL, 
	expected_value_scale VARCHAR(40), 
	expected_period VARCHAR(16), 
	expected_currency VARCHAR(8), 
	expected_as_of_date VARCHAR(10), 
	original_machine_value JSON, 
	reviewer_override JSON, 
	reviewed_by_user_id VARCHAR(36), 
	reviewed_at TIMESTAMP WITH TIME ZONE, 
	review_reason TEXT, 
	compiler_version VARCHAR(24) NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_scholarship_requirements_fingerprint UNIQUE (fingerprint), 
	FOREIGN KEY(scholarship_id) REFERENCES scholarship_records (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE CASCADE, 
	FOREIGN KEY(source_id) REFERENCES project_sources (id) ON DELETE CASCADE, 
	FOREIGN KEY(reviewed_by_user_id) REFERENCES user_accounts (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_scholarship_requirements_project_id ON scholarship_requirements (project_id);

CREATE INDEX IF NOT EXISTS ix_scholarship_requirements_scholarship_id ON scholarship_requirements (scholarship_id);

CREATE INDEX IF NOT EXISTS ix_scholarship_requirements_source_id ON scholarship_requirements (source_id);

CREATE TABLE IF NOT EXISTS student_applications (
	id VARCHAR(36) NOT NULL, 
	user_id VARCHAR(36) NOT NULL, 
	scholarship_id VARCHAR(36) NOT NULL, 
	stage VARCHAR(24) NOT NULL, 
	deadline_snapshot VARCHAR(10), 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	updated_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_student_application_user_scholarship UNIQUE (user_id, scholarship_id), 
	FOREIGN KEY(user_id) REFERENCES user_accounts (id) ON DELETE CASCADE, 
	FOREIGN KEY(scholarship_id) REFERENCES scholarship_records (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_student_applications_stage ON student_applications (stage);

CREATE INDEX IF NOT EXISTS ix_student_applications_user_id ON student_applications (user_id);

CREATE TABLE IF NOT EXISTS unresolved_scholarship_claims (
	id VARCHAR(36) NOT NULL, 
	scholarship_id VARCHAR(36) NOT NULL, 
	project_id VARCHAR(36) NOT NULL, 
	run_id VARCHAR(36) NOT NULL, 
	claim_id VARCHAR(80), 
	source_id VARCHAR(36), 
	claim_text TEXT, 
	quotation TEXT, 
	reason TEXT NOT NULL, 
	created_at TIMESTAMP WITH TIME ZONE NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(scholarship_id) REFERENCES scholarship_records (id) ON DELETE CASCADE, 
	FOREIGN KEY(project_id) REFERENCES research_projects (id) ON DELETE CASCADE, 
	FOREIGN KEY(run_id) REFERENCES analysis_runs (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_unresolved_scholarship_claims_project_id ON unresolved_scholarship_claims (project_id);

CREATE INDEX IF NOT EXISTS ix_unresolved_scholarship_claims_run_id ON unresolved_scholarship_claims (run_id);

CREATE TABLE IF NOT EXISTS application_checklist_items (
	id VARCHAR(36) NOT NULL, 
	application_id VARCHAR(36) NOT NULL, 
	item_id VARCHAR(120) NOT NULL, 
	task VARCHAR(500) NOT NULL, 
	completed BOOLEAN NOT NULL, 
	sort_order INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_application_checklist_item UNIQUE (application_id, item_id), 
	FOREIGN KEY(application_id) REFERENCES student_applications (id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS ix_application_checklist_items_application_id ON application_checklist_items (application_id);

ALTER TABLE research_projects ADD COLUMN owner_user_id VARCHAR(36) REFERENCES user_accounts (id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS ix_research_projects_owner_user_id ON research_projects (owner_user_id);
