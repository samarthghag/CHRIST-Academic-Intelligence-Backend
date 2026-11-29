BEGIN;
ALTER TABLE user_profiles ADD COLUMN name text CHECK (name IS NULL OR length(trim(name)) BETWEEN 1 AND 200);
COMMIT;
