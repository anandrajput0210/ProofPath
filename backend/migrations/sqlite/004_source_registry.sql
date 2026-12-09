CREATE TABLE IF NOT EXISTS scholarship_sources (
 id VARCHAR(36) PRIMARY KEY,
 organization VARCHAR(200) NOT NULL,
 official_website VARCHAR(2048) NOT NULL,
 source_type VARCHAR(40) NOT NULL,
 jurisdiction VARCHAR(100) NOT NULL,
 supported_schemes JSON NOT NULL DEFAULT '[]',
 ingestion_method VARCHAR(40) NOT NULL DEFAULT 'manual_review_only',
 verification_status VARCHAR(24) NOT NULL DEFAULT 'unverified',
 last_checked_at DATETIME,
 last_successful_ingestion_at DATETIME,
 reliability_metadata JSON NOT NULL DEFAULT '{}',
 access_notes TEXT NOT NULL DEFAULT '',
 created_at DATETIME NOT NULL,
 updated_at DATETIME NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_scholarship_sources_jurisdiction ON scholarship_sources(jurisdiction);
CREATE INDEX IF NOT EXISTS ix_scholarship_sources_verification_status ON scholarship_sources(verification_status);
CREATE TABLE IF NOT EXISTS source_ingestion_records (
 id VARCHAR(36) PRIMARY KEY,
 source_id VARCHAR(36) NOT NULL,
 requested_url VARCHAR(2048) NOT NULL,
 status VARCHAR(24) NOT NULL,
 content_hash VARCHAR(64),
 extracted_text JSON NOT NULL DEFAULT '[]',
 extracted_title VARCHAR(200),
 publication_date VARCHAR(10),
 error_message TEXT,
 reviewed_by_user_id VARCHAR(36),
 review_status VARCHAR(24) NOT NULL DEFAULT 'needs_review',
 created_at DATETIME NOT NULL,
 FOREIGN KEY(source_id) REFERENCES scholarship_sources(id) ON DELETE CASCADE,
 FOREIGN KEY(reviewed_by_user_id) REFERENCES user_accounts(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_source_ingestion_records_source_id ON source_ingestion_records(source_id);
CREATE INDEX IF NOT EXISTS ix_source_ingestion_records_content_hash ON source_ingestion_records(content_hash);
CREATE TABLE IF NOT EXISTS scholarship_registry_evidence (
 id VARCHAR(36) PRIMARY KEY,
 scholarship_id VARCHAR(36) NOT NULL,
 ingestion_id VARCHAR(36) NOT NULL,
 field_name VARCHAR(80) NOT NULL,
 original_wording TEXT NOT NULL,
 normalized_value JSON,
 quotation TEXT NOT NULL,
 verification_status VARCHAR(24) NOT NULL DEFAULT 'needs_review',
 reviewer_id VARCHAR(36),
 reviewer_reason TEXT,
 reviewed_at DATETIME,
 created_at DATETIME NOT NULL,
 FOREIGN KEY(scholarship_id) REFERENCES scholarship_records(id) ON DELETE CASCADE,
 FOREIGN KEY(ingestion_id) REFERENCES source_ingestion_records(id) ON DELETE CASCADE,
 FOREIGN KEY(reviewer_id) REFERENCES user_accounts(id) ON DELETE SET NULL
);
CREATE INDEX IF NOT EXISTS ix_scholarship_registry_evidence_scholarship_id ON scholarship_registry_evidence(scholarship_id);
CREATE INDEX IF NOT EXISTS ix_scholarship_registry_evidence_ingestion_id ON scholarship_registry_evidence(ingestion_id);
ALTER TABLE scholarship_requirements ADD COLUMN registry_evidence_id VARCHAR(36) REFERENCES scholarship_registry_evidence(id) ON DELETE SET NULL;
ALTER TABLE scholarship_records ADD COLUMN academic_year VARCHAR(20);
ALTER TABLE scholarship_records ADD COLUMN application_start_date VARCHAR(10);
ALTER TABLE scholarship_records ADD COLUMN scheme_status VARCHAR(24) NOT NULL DEFAULT 'unknown';
ALTER TABLE scholarship_records ADD COLUMN eligible_states JSON NOT NULL DEFAULT '[]';
ALTER TABLE scholarship_records ADD COLUMN eligible_courses JSON NOT NULL DEFAULT '[]';
ALTER TABLE scholarship_records ADD COLUMN eligible_institutions JSON NOT NULL DEFAULT '[]';
ALTER TABLE scholarship_records ADD COLUMN academic_requirements JSON NOT NULL DEFAULT '{}';
ALTER TABLE scholarship_records ADD COLUMN family_income_limit NUMERIC(16, 2);
ALTER TABLE scholarship_records ADD COLUMN category_conditions JSON NOT NULL DEFAULT '[]';
ALTER TABLE scholarship_records ADD COLUMN domicile_conditions JSON NOT NULL DEFAULT '[]';
ALTER TABLE scholarship_records ADD COLUMN required_documents JSON NOT NULL DEFAULT '[]';
ALTER TABLE scholarship_records ADD COLUMN application_url VARCHAR(2048);
ALTER TABLE scholarship_records ADD COLUMN application_mode VARCHAR(32) NOT NULL DEFAULT 'unknown';
ALTER TABLE scholarship_records ADD COLUMN source_registry_id VARCHAR(36) REFERENCES scholarship_sources(id) ON DELETE SET NULL;
ALTER TABLE scholarship_records ADD COLUMN source_verification_status VARCHAR(24) NOT NULL DEFAULT 'unverified';
ALTER TABLE scholarship_records ADD COLUMN review_status VARCHAR(24) NOT NULL DEFAULT 'draft';
ALTER TABLE scholarship_records ADD COLUMN last_verified_at DATETIME;
ALTER TABLE scholarship_records ADD COLUMN source_revision_date VARCHAR(10);
ALTER TABLE scholarship_records ADD COLUMN supersedes_scholarship_id VARCHAR(36) REFERENCES scholarship_records(id) ON DELETE SET NULL;
CREATE INDEX IF NOT EXISTS ix_scholarship_records_source_registry_id ON scholarship_records(source_registry_id);
