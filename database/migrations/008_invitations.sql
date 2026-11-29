BEGIN;
ALTER TABLE user_profiles ADD COLUMN invited_at timestamptz;
COMMIT;
