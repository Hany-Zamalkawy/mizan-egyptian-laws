# El-Mizan Product Platform

## Product capabilities

- **Legal assistant/RAG:** hybrid lexical and pgvector retrieval. An optional OpenAI-compatible provider generates answers only from verified, date-effective versions; citations and abstention are required. With no provider configured, the API returns retrieved source passages without inventing an answer.
- **Comparison and legal timeline:** article-level textual diffs, version history, separate publication/effective dates, and unknown/unverified status. A textual diff is not legal interpretation.
- **Procedures guide:** displays only source-attributed procedures that an authorized editor verifies. Existing seed pathways import as unverified.
- **Amendment graph and tracker:** law-to-law amendment links appear only after review. Browser-local subscriber IDs receive in-app notifications when new versions enter the database; no email is sent.
- **Analytics and quality monitoring:** laws/articles/version counts, source freshness, pipeline outcomes, validation findings, and anonymized query metrics. Raw query text is not stored.
- **Data warehouse:** operational PostgreSQL remains authoritative; additive star-schema dimensions/facts support analytics and lineage.

The configured product scope includes all law domains, but currently available source-linked records are selective; the seed is not a complete corpus of Egyptian legislation. The wider scope does not imply complete coverage.

## Local container launch (PowerShell)

1. `Copy-Item .env.example .env`
2. Edit `.env`: set a private `PG_PASSWORD` and a long random `ADMIN_TOKEN`. Keep `.env` out of Git.
3. Optional AI: set `OPENAI_API_KEY` and `LLM_MODEL`. This enables requests to `OPENAI_BASE_URL` for embeddings and grounded generation. Do not set these values if queries/source text must stay local.
4. `docker compose up --build -d`
5. Open `http://localhost:8080`; API documentation is at `http://localhost:8000/docs`. The API port is bound to localhost by default; the frontend reaches it over the private Compose network.
6. Check readiness with `docker compose ps` and `Invoke-RestMethod http://localhost:8000/api/health`.

On first start the API applies `001`/`002` additive migrations and idempotently imports source-linked records from `Datasets/egypt_citizen_law_seed.jsonl`. It quarantines malformed lines in data-quality metrics and leaves the original file unchanged. Seeded articles, amendment links, and service guidance remain unverified until an authorized legal editor reviews their source and dates. Migrations never infer legal effective dates from issue/retrieval dates.

For a directly run Python API: install `requirements_api.txt`, set `.env`, run `python -m api.migrate`, then `python -m api.import_seed`, then `uvicorn api.main:app --reload`. For frontend development, run `npm install && npm run dev` in `frontend/`.

## Editor operations

Set `ADMIN_TOKEN` and send it in `X-Admin-Token`. Use the OpenAPI page to review and mark article versions, procedures, and amendment links only after checking official sources. Version verification requires an official/Government source tier and an explicit effective-from date. Effective dates remain blank when not confirmed. Procedure steps are not shown to users until verified.

## Deployment boundaries

The containers can run on a cloud VM or container platform, but this repository does not provision a cloud account, TLS certificate, managed database, identity provider, or production secrets manager. The Compose default binds the API to localhost; for a cloud VM, keep it behind the frontend reverse proxy and HTTPS, use a managed/private PostgreSQL service with pgvector, set restrictive network rules, rotate `ADMIN_TOKEN`, configure backups, and enable user authentication and rate limits before public production. No cloud deployment was run from this environment.

The existing pipeline is PostgreSQL-specific (`schema.sql`, `db_loader.py`), not MySQL. No MySQL migration was attempted. dbt and Great Expectations remain optional future choices; current checks are implemented in Python and SQL.
