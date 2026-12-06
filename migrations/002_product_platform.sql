-- Product platform foundation: additive PostgreSQL migration.
-- It preserves all existing rows and does not assign legal effective dates.
ALTER TYPE law_status ADD VALUE IF NOT EXISTS 'غير متحقق';
COMMIT;
BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

ALTER TABLE laws ADD COLUMN IF NOT EXISTS published_on DATE;
ALTER TABLE laws ADD COLUMN IF NOT EXISTS effective_from DATE;
ALTER TABLE laws ADD COLUMN IF NOT EXISTS effective_to DATE;
ALTER TABLE laws ADD COLUMN IF NOT EXISTS source_tier TEXT;
ALTER TABLE laws ADD COLUMN IF NOT EXISTS text_status TEXT NOT NULL DEFAULT 'unverified';
ALTER TABLE laws ADD COLUMN IF NOT EXISTS last_verified_at TIMESTAMPTZ;
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS amended_article_number TEXT;
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS amending_article_number TEXT;
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS change_type TEXT NOT NULL DEFAULT 'amends'
    CHECK (change_type IN ('adds', 'changes', 'repeals', 'suspends', 'amends'));
ALTER TABLE law_versions ADD COLUMN IF NOT EXISTS published_on DATE;
ALTER TABLE law_versions ADD COLUMN IF NOT EXISTS source_tier TEXT;
ALTER TABLE law_versions ADD COLUMN IF NOT EXISTS record_id TEXT;
ALTER TABLE law_versions ADD COLUMN IF NOT EXISTS source_name TEXT;
ALTER TABLE law_versions ADD COLUMN IF NOT EXISTS corroborating_source_url TEXT;
ALTER TABLE law_versions ADD COLUMN IF NOT EXISTS text_status TEXT NOT NULL DEFAULT 'unverified';
ALTER TABLE law_versions ADD COLUMN IF NOT EXISTS currentness_note TEXT;
ALTER TABLE law_versions ADD COLUMN IF NOT EXISTS retrieved_on DATE;
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS record_id TEXT;
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS source_name TEXT;
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS source_tier TEXT;
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS text_status TEXT NOT NULL DEFAULT 'unverified';
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS currentness_note TEXT;
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS published_on DATE;
ALTER TABLE law_amendments ADD COLUMN IF NOT EXISTS is_verified BOOLEAN NOT NULL DEFAULT FALSE;

-- Immutable snapshots. Unknown legal dates remain NULL and are never inferred
-- from issue_date or retrieval time.
CREATE TABLE IF NOT EXISTS article_embeddings (
    version_id UUID PRIMARY KEY REFERENCES law_versions(version_id) ON DELETE CASCADE,
    embedding vector(1536) NOT NULL,
    model TEXT NOT NULL,
    embedded_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_article_embeddings_hnsw
    ON article_embeddings USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS legal_procedures (
    procedure_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title TEXT NOT NULL,
    topic TEXT NOT NULL,
    jurisdiction TEXT,
    steps JSONB NOT NULL,
    required_documents JSONB NOT NULL DEFAULT '[]'::jsonb,
    responsible_authority TEXT,
    source_url TEXT NOT NULL,
    source_tier TEXT NOT NULL,
    verified_on DATE,
    currentness_note TEXT,
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_legal_procedures_topic ON legal_procedures (topic);

CREATE TABLE IF NOT EXISTS legal_subscriptions (
    subscription_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    subscriber_id UUID NOT NULL,
    law_id UUID REFERENCES laws(law_id) ON DELETE CASCADE,
    topic TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_subscription_scope CHECK (law_id IS NOT NULL OR topic IS NOT NULL),
    CONSTRAINT uq_subscription UNIQUE (subscriber_id, law_id, topic)
);
CREATE TABLE IF NOT EXISTS legal_notifications (
    notification_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    subscription_id UUID NOT NULL REFERENCES legal_subscriptions(subscription_id) ON DELETE CASCADE,
    version_id UUID NOT NULL REFERENCES law_versions(version_id) ON DELETE CASCADE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    read_at TIMESTAMPTZ,
    UNIQUE (subscription_id, version_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_subscription_law_scope
    ON legal_subscriptions(subscriber_id,law_id) WHERE law_id IS NOT NULL AND topic IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_subscription_topic_scope
    ON legal_subscriptions(subscriber_id,lower(topic)) WHERE law_id IS NULL AND topic IS NOT NULL;

CREATE TABLE IF NOT EXISTS data_quality_results (
    quality_id BIGSERIAL PRIMARY KEY,
    run_id TEXT,
    law_id UUID REFERENCES laws(law_id) ON DELETE SET NULL,
    check_name TEXT NOT NULL,
    passed BOOLEAN NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'::jsonb,
    checked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_quality_results_checked_at ON data_quality_results (checked_at DESC);
CREATE UNIQUE INDEX IF NOT EXISTS uq_seed_parse_quality_line
    ON data_quality_results(run_id,check_name,(details->>'line'))
    WHERE run_id LIKE 'seed-import:%';

-- Star-schema dimensions and facts. Operational tables remain authoritative.
CREATE TABLE IF NOT EXISTS dim_date (
    date_key INTEGER PRIMARY KEY,
    date_value DATE NOT NULL UNIQUE,
    year SMALLINT NOT NULL,
    quarter SMALLINT NOT NULL,
    month SMALLINT NOT NULL,
    day SMALLINT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_law (
    law_key BIGSERIAL PRIMARY KEY,
    law_id UUID NOT NULL UNIQUE REFERENCES laws(law_id) ON DELETE CASCADE,
    law_number TEXT NOT NULL,
    year SMALLINT NOT NULL,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_article (
    article_key BIGSERIAL PRIMARY KEY,
    article_id UUID NOT NULL UNIQUE REFERENCES articles(article_id) ON DELETE CASCADE,
    law_id UUID NOT NULL REFERENCES laws(law_id) ON DELETE CASCADE,
    article_number TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_legal_category (
    category_key BIGSERIAL PRIMARY KEY,
    category_name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS dim_status (
    status_key BIGSERIAL PRIMARY KEY,
    status_name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS dim_source (
    source_key BIGSERIAL PRIMARY KEY,
    source_url TEXT NOT NULL UNIQUE,
    source_tier TEXT
);
CREATE TABLE IF NOT EXISTS fact_law_versions (
    version_id UUID PRIMARY KEY REFERENCES law_versions(version_id) ON DELETE CASCADE,
    law_key BIGINT NOT NULL REFERENCES dim_law(law_key),
    article_key BIGINT REFERENCES dim_article(article_key),
    source_key BIGINT NOT NULL REFERENCES dim_source(source_key),
    retrieved_date_key INTEGER REFERENCES dim_date(date_key),
    published_date_key INTEGER REFERENCES dim_date(date_key),
    effective_from_date_key INTEGER REFERENCES dim_date(date_key),
    effective_to_date_key INTEGER REFERENCES dim_date(date_key),
    is_verified BOOLEAN NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_law_amendments (
    amendment_id UUID PRIMARY KEY REFERENCES law_amendments(amendment_id) ON DELETE CASCADE,
    amended_law_key BIGINT NOT NULL REFERENCES dim_law(law_key),
    amending_law_key BIGINT NOT NULL REFERENCES dim_law(law_key),
    source_key BIGINT NOT NULL REFERENCES dim_source(source_key),
    published_date_key INTEGER REFERENCES dim_date(date_key),
    effective_date_key INTEGER REFERENCES dim_date(date_key),
    is_verified BOOLEAN NOT NULL
);
CREATE TABLE IF NOT EXISTS fact_legal_queries (
    query_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    query_hash CHAR(64) NOT NULL,
    requested_date_key INTEGER REFERENCES dim_date(date_key),
    retrieved_count INTEGER NOT NULL,
    answer_status TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS fact_data_quality (
    quality_id BIGINT PRIMARY KEY REFERENCES data_quality_results(quality_id) ON DELETE CASCADE,
    law_key BIGINT REFERENCES dim_law(law_key),
    checked_date_key INTEGER REFERENCES dim_date(date_key),
    check_name TEXT NOT NULL,
    passed BOOLEAN NOT NULL
);

CREATE OR REPLACE FUNCTION mizan_upsert_date(p_date DATE) RETURNS INTEGER
LANGUAGE plpgsql AS $$
DECLARE k INTEGER;
BEGIN
    IF p_date IS NULL THEN RETURN NULL; END IF;
    k := to_char(p_date, 'YYYYMMDD')::INTEGER;
    INSERT INTO dim_date(date_key, date_value, year, quarter, month, day)
    VALUES (k, p_date, extract(year FROM p_date), extract(quarter FROM p_date),
            extract(month FROM p_date), extract(day FROM p_date))
    ON CONFLICT (date_key) DO NOTHING;
    RETURN k;
END;
$$;

CREATE OR REPLACE FUNCTION mizan_sync_law_dimensions(p_law_id UUID) RETURNS BIGINT
LANGUAGE plpgsql AS $$
DECLARE k BIGINT;
BEGIN
    INSERT INTO dim_law(law_id, law_number, year, title, category, status)
    SELECT law_id, law_number, year, title, category::TEXT, status::TEXT
    FROM laws WHERE law_id = p_law_id
    ON CONFLICT (law_id) DO UPDATE SET law_number=EXCLUDED.law_number,
        year=EXCLUDED.year, title=EXCLUDED.title, category=EXCLUDED.category, status=EXCLUDED.status
    RETURNING law_key INTO k;
    INSERT INTO dim_legal_category(category_name) SELECT category::TEXT FROM laws WHERE law_id=p_law_id ON CONFLICT DO NOTHING;
    INSERT INTO dim_status(status_name) SELECT status::TEXT FROM laws WHERE law_id=p_law_id ON CONFLICT DO NOTHING;
    RETURN k;
END;
$$;

CREATE OR REPLACE FUNCTION mizan_sync_version_fact() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
DECLARE lk BIGINT; ak BIGINT; sk BIGINT; rd INTEGER; pd INTEGER; fd INTEGER; td INTEGER;
BEGIN
    lk := mizan_sync_law_dimensions(NEW.law_id);
    IF NEW.article_number IS NOT NULL THEN
        INSERT INTO dim_article(article_id, law_id, article_number)
        SELECT article_id, law_id, article_number FROM articles
        WHERE law_id=NEW.law_id AND article_number=NEW.article_number
        ON CONFLICT (article_id) DO UPDATE SET article_number=EXCLUDED.article_number
        RETURNING article_key INTO ak;
    END IF;
    INSERT INTO dim_source(source_url) VALUES (NEW.source_url)
    ON CONFLICT (source_url) DO UPDATE SET source_url=EXCLUDED.source_url RETURNING source_key INTO sk;
    rd := mizan_upsert_date(COALESCE(NEW.retrieved_on,NEW.retrieved_at::DATE));
    pd := mizan_upsert_date(NEW.published_on);
    fd := mizan_upsert_date(NEW.effective_from);
    td := mizan_upsert_date(NEW.effective_to);
    INSERT INTO fact_law_versions(version_id,law_key,article_key,source_key,retrieved_date_key,
                                  published_date_key,effective_from_date_key,effective_to_date_key,is_verified)
    VALUES (NEW.version_id,lk,ak,sk,rd,pd,fd,td,NEW.is_verified)
    ON CONFLICT (version_id) DO UPDATE SET law_key=EXCLUDED.law_key, article_key=EXCLUDED.article_key,
        source_key=EXCLUDED.source_key, retrieved_date_key=EXCLUDED.retrieved_date_key,
        published_date_key=EXCLUDED.published_date_key,
        effective_from_date_key=EXCLUDED.effective_from_date_key,
        effective_to_date_key=EXCLUDED.effective_to_date_key,is_verified=EXCLUDED.is_verified;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_mizan_version_fact ON law_versions;
CREATE TRIGGER trg_mizan_version_fact AFTER INSERT OR UPDATE ON law_versions
FOR EACH ROW EXECUTE FUNCTION mizan_sync_version_fact();

CREATE OR REPLACE FUNCTION mizan_sync_amendment_fact() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
DECLARE oldk BIGINT; newk BIGINT; sk BIGINT; dk INTEGER; pk INTEGER;
BEGIN
    oldk := mizan_sync_law_dimensions(NEW.amended_law_id);
    newk := mizan_sync_law_dimensions(NEW.amending_law_id);
    INSERT INTO dim_source(source_url) VALUES (NEW.source_url)
    ON CONFLICT (source_url) DO UPDATE SET source_url=EXCLUDED.source_url RETURNING source_key INTO sk;
    dk := mizan_upsert_date(NEW.effective_date);
    pk := mizan_upsert_date(NEW.published_on);
    INSERT INTO fact_law_amendments(amendment_id,amended_law_key,amending_law_key,source_key,
                                    published_date_key,effective_date_key,is_verified)
    VALUES (NEW.amendment_id,oldk,newk,sk,pk,dk,NEW.is_verified)
    ON CONFLICT (amendment_id) DO UPDATE SET amended_law_key=EXCLUDED.amended_law_key,
        amending_law_key=EXCLUDED.amending_law_key,source_key=EXCLUDED.source_key,
        published_date_key=EXCLUDED.published_date_key,effective_date_key=EXCLUDED.effective_date_key,
        is_verified=EXCLUDED.is_verified;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_mizan_amendment_fact ON law_amendments;
CREATE TRIGGER trg_mizan_amendment_fact AFTER INSERT OR UPDATE ON law_amendments
FOR EACH ROW EXECUTE FUNCTION mizan_sync_amendment_fact();

CREATE OR REPLACE FUNCTION mizan_sync_quality_fact() RETURNS TRIGGER
LANGUAGE plpgsql AS $$
DECLARE lk BIGINT; dk INTEGER;
BEGIN
    IF NEW.law_id IS NOT NULL THEN
        lk := mizan_sync_law_dimensions(NEW.law_id);
    END IF;
    dk := mizan_upsert_date(NEW.checked_at::DATE);
    INSERT INTO fact_data_quality(quality_id,law_key,checked_date_key,check_name,passed)
    VALUES (NEW.quality_id,lk,dk,NEW.check_name,NEW.passed)
    ON CONFLICT (quality_id) DO UPDATE SET law_key=EXCLUDED.law_key,
        checked_date_key=EXCLUDED.checked_date_key,check_name=EXCLUDED.check_name,passed=EXCLUDED.passed;
    RETURN NEW;
END;
$$;
DROP TRIGGER IF EXISTS trg_mizan_quality_fact ON data_quality_results;
CREATE TRIGGER trg_mizan_quality_fact AFTER INSERT OR UPDATE ON data_quality_results
FOR EACH ROW EXECUTE FUNCTION mizan_sync_quality_fact();

-- Backfill dimensions/facts from existing operational data without asserting
-- Gazette verification or inventing dates.
INSERT INTO dim_law(law_id,law_number,year,title,category,status)
SELECT law_id,law_number,year,title,category::TEXT,status::TEXT FROM laws
ON CONFLICT (law_id) DO NOTHING;
INSERT INTO dim_article(article_id,law_id,article_number)
SELECT article_id,law_id,article_number FROM articles ON CONFLICT (article_id) DO NOTHING;
INSERT INTO dim_legal_category(category_name) SELECT DISTINCT category::TEXT FROM laws ON CONFLICT DO NOTHING;
INSERT INTO dim_status(status_name) SELECT DISTINCT status::TEXT FROM laws ON CONFLICT DO NOTHING;

-- Historical baseline snapshots have unknown effective dates and are explicitly
-- unverified. Only rows with an identified source are eligible.
INSERT INTO law_versions(law_id,article_number,version_label,source_url,retrieved_at,
                         content,content_sha256,is_verified)
SELECT l.law_id,a.article_number,'baseline:'||encode(digest(a.content,'sha256'),'hex'),
       l.source_url,now(),a.content,encode(digest(a.content,'sha256'),'hex'),FALSE
FROM articles a JOIN laws l USING(law_id)
WHERE l.source_url IS NOT NULL
ON CONFLICT DO NOTHING;

INSERT INTO schema_migrations(version) VALUES ('002_product_platform') ON CONFLICT DO NOTHING;
COMMIT;
