# El-Mizan pipeline audit and implementation notes

## Scope and evidence

- Source reviewed: public `Hany-Zamalkawy/mizan-egyptian-laws-pipeline`, default branch `main`, commit `4233a91679ed51e9b01d0749b19c68182cd86b9b` (API metadata), downloaded as a source archive on 2026-12-06. The extracted ZIP has no `.git` metadata.
- The separately referenced `/mnt/data/Qanon-Pulse-full.zip` was not present in the supplied runtime or workspace. No archive-vs-repository identity/version claim can be made.
- The uploaded archive is not part of the extracted project; files in this folder are a separate working copy of the public repository plus the additions described below.
- No uploaded/untrusted scripts were executed during inspection.

## What the source contains

- **Language/runtime:** Python. `requirements.txt` includes `scraper.py`, Airflow, GCS, and PostgreSQL dependencies. `requirements_local.txt` supplies the local Manshurat scraper and Google Drive dependencies.
- **Two ingestion paths:** `dags/egypt_laws_dag.py` orchestrates index checking, scraping, GCS bronze storage, PostgreSQL loading, and run statistics. `main.py` runs a separate local workflow through `local_scraper.py`, writes JSON/CSV/XLSX outputs, optionally syncs Google Drive, and optionally stages/commits files through `git_manager.py`.
- **Sources:** `scraper.py`/`config.py` configure `lawerp.com`; `local_scraper.py` uses Manshurat (`manshurat.org`); `sources_config.py` and `Datasets/legal_sources_catalog.json` describe curated legal sources. The README warns that secondary repositories are not Gazette verification and that curated data is selective.
- **Database:** `schema.sql` is PostgreSQL-specific (UUID, ENUM, TSVECTOR, GIN, PL/pgSQL). It creates `laws`, `articles`, and `scrape_log`, with a unique `(law_number, year)` key and `(law_id, article_number)` key. `db_loader.py` uses psycopg2 and `ON CONFLICT` for article writes. There is no MySQL implementation in this branch. This contradicts the prior request's MySQL assumption; this work preserves the repository's actual PostgreSQL model and does not silently switch engines.
- **Existing reliability:** `local_scraper.py` already uses tenacity retries for HTTP requests and basic quality checks; `config.py` uses environment variables and dotenv. Its local records are exported with run timestamps, so reruns are not idempotent as files. Existing database upserts do not establish immutable statutory version history.
- **Run instructions:** README describes separate local and Airflow/GCP setups. Airflow must be installed with its constraints separately. The local script is `python main.py`; its full local dependency list is `requirements_local.txt`. PostgreSQL schema setup is `psql -f schema.sql` as documented in the README.
- **Operational note:** `main.py` optionally calls `git_manager.py` to stage and commit pipeline files after a local run. Review that behavior before running in a working clone; the delivered copy has not executed it.
- **Tests:** repository root has no tests. A small standard-library unit test suite was added for the new deterministic quality functions.

## Changes in this delivery

1. `law_data_quality.py` performs non-destructive structural checks, stable exact-text SHA-256 hashing, and deterministic deduplication by law number/year. It marks quality issues and keeps unkeyed rows. For duplicate keys, it retains the row with highest quality flag, then most parsed articles, then longest raw text; ties preserve first-seen order.
2. `local_scraper.py` applies those checks before export and includes issue metadata in its dataclass serialization. It does not synthesize, normalize, or otherwise edit law text.
3. `migrations/001_law_versions_and_amendments.sql` is additive and transactional: it adds source-attributed article/law version snapshot tables, amendment relationships, uniqueness constraints, indexes, and a migration ledger. Existing ingestion has not been wired to populate historical versions or amendment links because the source records do not provide verified version events/relationships. The matching rollback drops only new tables; export their contents before rollback if needed.
4. `docker-compose.yml` provides a PostgreSQL 16 local service and initializes `schema.sql` only for a new Docker data volume.
5. `tests/test_law_data_quality.py` covers deduplication, retention, validation, and hashing.
6. The product layer adds FastAPI, a React Arabic RTL client, source-linked seed import, legal verification/temporal metadata, vector and warehouse structures, plus search, RAG, compare, timeline, procedures, amendment graph, updates, and monitoring. `docs/ROADMAP_IMPLEMENTATION.md` maps the supplied roadmap to the code and calls out production dependencies.
7. Existing HTTP retries, PDF text extraction/OCR fallback, environment configuration, and structured logs were retained. New database loads are incremental/idempotent and carry run IDs. Update notifications are produced only for verified versions; the API host port binds to localhost by default.

## Verification limits

Python is not installed/launchable in the execution environment, and the supplied project ZIP was absent. Unit tests, imports, database migrations, source-site behavior, and Docker startup were therefore not run. Compose configuration parses successfully with a temporary password, but Docker Desktop daemon is unavailable, so containers were not built or started. The new SQL is PostgreSQL-specific and has not been applied to any database. No legal-source contents were created or modified.
