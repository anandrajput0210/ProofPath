ALTER TABLE scholarship_requirements
ADD COLUMN parse_method VARCHAR(24) NOT NULL DEFAULT 'deterministic';
