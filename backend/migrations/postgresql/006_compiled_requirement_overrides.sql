ALTER TABLE scholarship_requirements
ADD COLUMN original_machine_operator VARCHAR(40);

UPDATE scholarship_requirements
SET original_machine_operator = operator
WHERE original_machine_operator IS NULL;

ALTER TABLE scholarship_requirements
ADD COLUMN is_disabled BOOLEAN NOT NULL DEFAULT FALSE;

ALTER TABLE scholarship_requirements
ADD COLUMN is_user_overridden BOOLEAN NOT NULL DEFAULT FALSE;

CREATE TABLE IF NOT EXISTS requirement_override_audits (
	id VARCHAR(36) NOT NULL,
	requirement_id VARCHAR(36) NOT NULL,
	actor_user_id VARCHAR(36),
	actor_type VARCHAR(24) NOT NULL,
	actor_token_hash VARCHAR(64),
	old_value JSON NOT NULL,
	new_value JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(requirement_id) REFERENCES scholarship_requirements (id) ON DELETE CASCADE,
	FOREIGN KEY(actor_user_id) REFERENCES user_accounts (id) ON DELETE SET NULL
);

CREATE INDEX IF NOT EXISTS ix_requirement_override_audits_requirement_id
ON requirement_override_audits (requirement_id);

CREATE INDEX IF NOT EXISTS ix_requirement_override_audits_actor_user_id
ON requirement_override_audits (actor_user_id);
