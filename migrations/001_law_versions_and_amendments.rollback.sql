-- Reverses migration 001 only. Export any rows in the new tables before running;
-- this intentionally refuses to preserve version/amendment data after rollback.
BEGIN;
DROP TABLE IF EXISTS law_amendments;
DROP TABLE IF EXISTS law_versions;
DELETE FROM schema_migrations WHERE version = '001_law_versions_and_amendments';
COMMIT;
