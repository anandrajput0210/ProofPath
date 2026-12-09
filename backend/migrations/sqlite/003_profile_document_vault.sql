ALTER TABLE student_profiles ADD COLUMN date_of_birth VARCHAR(10);
ALTER TABLE student_profiles ADD COLUMN phone VARCHAR(30);
ALTER TABLE student_profiles ADD COLUMN district VARCHAR(100);
ALTER TABLE student_profiles ADD COLUMN institution_name VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN university_or_board VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN course VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN specialization VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN current_academic_year VARCHAR(30);
ALTER TABLE student_profiles ADD COLUMN current_semester_or_year VARCHAR(30);
ALTER TABLE student_profiles ADD COLUMN admission_year VARCHAR(10);
ALTER TABLE student_profiles ADD COLUMN previous_examination_results JSON;
ALTER TABLE student_profiles ADD COLUMN percentage NUMERIC(8, 4);
ALTER TABLE student_profiles ADD COLUMN cgpa NUMERIC(8, 4);
ALTER TABLE student_profiles ADD COLUMN grading_scale VARCHAR(40);
ALTER TABLE student_profiles ADD COLUMN income_source VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN income_certificate_details JSON;
ALTER TABLE student_profiles ADD COLUMN domicile VARCHAR(100);
ALTER TABLE student_profiles ADD COLUMN disability_status VARCHAR(100);
ALTER TABLE student_documents ADD COLUMN original_filename VARCHAR(255);
ALTER TABLE student_documents ADD COLUMN stored_filename VARCHAR(255);
ALTER TABLE student_documents ADD COLUMN detected_mime VARCHAR(100);
ALTER TABLE student_documents ADD COLUMN file_size INTEGER;
ALTER TABLE student_documents ADD COLUMN sha256_checksum VARCHAR(64);
ALTER TABLE student_documents ADD COLUMN issuing_authority VARCHAR(200);
ALTER TABLE student_documents ADD COLUMN issue_date VARCHAR(10);
ALTER TABLE student_documents ADD COLUMN expiry_date VARCHAR(10);
ALTER TABLE student_documents ADD COLUMN academic_year VARCHAR(30);
ALTER TABLE student_documents ADD COLUMN verification_method VARCHAR(100);
ALTER TABLE student_documents ADD COLUMN verification_status VARCHAR(24) NOT NULL DEFAULT 'uploaded';
ALTER TABLE student_documents ADD COLUMN verified_at DATETIME;
CREATE TABLE IF NOT EXISTS profile_fact_history (
 id VARCHAR(36) PRIMARY KEY,
 profile_id VARCHAR(36) NOT NULL,
 fact_type VARCHAR(80) NOT NULL,
 value_json JSON NOT NULL,
 source_type VARCHAR(32) NOT NULL,
 verification_status VARCHAR(32) NOT NULL,
 supporting_document_id VARCHAR(36),
 valid_from VARCHAR(10),
 valid_until VARCHAR(10),
 created_at DATETIME NOT NULL,
 FOREIGN KEY(profile_id) REFERENCES student_profiles(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS ix_profile_fact_history_profile_id ON profile_fact_history(profile_id);
CREATE INDEX IF NOT EXISTS ix_profile_fact_history_fact_type ON profile_fact_history(fact_type);
