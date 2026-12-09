ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS date_of_birth VARCHAR(10);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS phone VARCHAR(30);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS district VARCHAR(100);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS institution_name VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS university_or_board VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS course VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS specialization VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS current_academic_year VARCHAR(30);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS current_semester_or_year VARCHAR(30);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS admission_year VARCHAR(10);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS previous_examination_results JSON;
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS percentage NUMERIC(8, 4);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS cgpa NUMERIC(8, 4);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS grading_scale VARCHAR(40);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS income_source VARCHAR(200);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS income_certificate_details JSON;
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS domicile VARCHAR(100);
ALTER TABLE student_profiles ADD COLUMN IF NOT EXISTS disability_status VARCHAR(100);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS original_filename VARCHAR(255);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS stored_filename VARCHAR(255);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS detected_mime VARCHAR(100);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS file_size INTEGER;
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS sha256_checksum VARCHAR(64);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS issuing_authority VARCHAR(200);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS issue_date VARCHAR(10);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS expiry_date VARCHAR(10);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS academic_year VARCHAR(30);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS verification_method VARCHAR(100);
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS verification_status VARCHAR(24) NOT NULL DEFAULT 'uploaded';
ALTER TABLE student_documents ADD COLUMN IF NOT EXISTS verified_at TIMESTAMP WITH TIME ZONE;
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
 created_at TIMESTAMP WITH TIME ZONE NOT NULL,
 FOREIGN KEY(profile_id) REFERENCES student_profiles(id) ON DELETE CASCADE
);
