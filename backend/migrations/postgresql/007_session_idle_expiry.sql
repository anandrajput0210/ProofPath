ALTER TABLE user_sessions
ADD COLUMN last_seen_at TIMESTAMP WITH TIME ZONE;

UPDATE user_sessions
SET last_seen_at = created_at
WHERE last_seen_at IS NULL;
