-- Additive PostgreSQL migration. Existing laws/articles and their IDs remain intact.
-- Apply inside a transaction with psql -v ON_ERROR_STOP=1 -f this_file.
BEGIN;

CREATE TABLE IF NOT EXISTS law_versions (
    version_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    law_id UUID NOT NULL REFERENCES laws(law_id) ON DELETE RESTRICT,
    article_number TEXT,
    version_label TEXT NOT NULL,
    effective_from DATE,
    effective_to DATE,
    source_url TEXT NOT NULL,
    retrieved_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    content TEXT NOT NULL,
    content_sha256 CHAR(64) NOT NULL,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_law_version_dates CHECK (
        effective_to IS NULL OR effective_from IS NULL OR effective_to >= effective_from
    ),
    CONSTRAINT ck_law_version_sha256 CHECK (content_sha256 ~ '^[0-9a-f]{64}$')
);
CREATE INDEX IF NOT EXISTS idx_law_versions_lookup
    ON law_versions (law_id, article_number, effective_from);
CREATE UNIQUE INDEX IF NOT EXISTS uq_law_version_source_content
    ON law_versions (law_id, COALESCE(article_number, ''), version_label, content_sha256);

CREATE TABLE IF NOT EXISTS law_amendments (
    amendment_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    amended_law_id UUID NOT NULL REFERENCES laws(law_id) ON DELETE RESTRICT,
    amending_law_id UUID NOT NULL REFERENCES laws(law_id) ON DELETE RESTRICT,
    effective_date DATE,
    relationship TEXT NOT NULL DEFAULT 'amends',
    source_url TEXT NOT NULL,
    evidence_note TEXT,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_law_amendment_not_self CHECK (amended_law_id <> amending_law_id),
    CONSTRAINT uq_law_amendment UNIQUE (amended_law_id, amending_law_id, relationship)
);
CREATE INDEX IF NOT EXISTS idx_law_amendments_amended ON law_amendments (amended_law_id);
CREATE INDEX IF NOT EXISTS idx_law_amendments_amending ON law_amendments (amending_law_id);

CREATE TABLE IF NOT EXISTS schema_migrations (
    version TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
INSERT INTO schema_migrations(version) VALUES ('001_law_versions_and_amendments')
ON CONFLICT (version) DO NOTHING;
COMMIT;
