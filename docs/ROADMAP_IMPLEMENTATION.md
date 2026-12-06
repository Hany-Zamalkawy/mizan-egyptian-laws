# Roadmap implementation status

This file maps the product roadmap to the delivered code. “Implemented” means a code path or data model exists; it does not mean the corpus is complete, legal records have been verified, or a production cloud deployment has happened.

| Roadmap area | Delivered | Current boundary |
|---|---|---|
| Python ingestion, retries and OCR | Existing HTTP retries, PDF text extraction with Arabic OCR fallback, run IDs, validation, deduplication and incremental PostgreSQL upserts | Scraper source coverage and OCR quality need ongoing review; no broad legal crawl was run |
| Legal temporal database | Additive law/article-version and amendment models, source lineage, separate publication/effective dates, verification flags and timeline API | Existing facts are unverified unless an editor supplies official evidence; unknown dates remain unknown |
| Warehouse and monitoring | PostgreSQL dimensions/facts, quality result logging, ingestion stats, API analytics and source freshness view | PostgreSQL is the actual upstream engine; the supplied repo is not a MySQL project |
| RAG and evaluation | Verified/date-filtered retrieval, keyword/vector hybrid retrieval, grounded optional LLM, citations/abstention behavior, and reviewer-labeled evaluation scorer | Vector/LLM features require provider credentials; no lawyer-reviewed 100–200 question benchmark was supplied or fabricated |
| Comparison and timeline | Law and version comparison endpoints plus temporal history display | Text comparison is not a legal interpretation; cross-law matches do not prove an amendment relationship |
| Procedures guide | Source-attributed procedure records; only records verified by an authorized editor are displayed | Seeded guide entries remain hidden until legal review |
| Graph and update tracker | Verified amendment relationship graph; in-app subscription notifications and read state | Notifications are generated on polling, only for verified versions; no email, push, or background queue |
| Local product | React Arabic RTL UI, FastAPI endpoints, PostgreSQL/pgvector Compose setup, Dockerfiles, health checks, CI workflow | Local Compose configuration was checked; containers could not start because Docker Desktop daemon is unavailable |
| Cloud operation and security | Environment-based secrets, localhost-only API port by default, admin-token-protected editorial endpoints, documented cloud boundaries | No cloud account, managed database, identity provider, TLS or production deployment credentials were available; authentication and rate limiting are still required before public access |

## Legal data policy

The project scope is all Egyptian law domains, but currently supplied records are selective, not a comprehensive legal corpus. This implementation does not create statutory text, amendment effects, procedures, or effective dates. Unreviewed source records stay unverified, and the assistant will not present them as effective law.

## Next operational steps

1. Set up Python 3.12 and Docker Desktop, then run the tests and local Compose stack in the runbook.
2. Apply the migrations to a backed-up development database and inspect the quality dashboard before production.
3. Have a qualified legal editor verify official Gazette sources, version boundaries, amendment relationships, and procedures.
4. Create a reviewer-owned benchmark before evaluating answer quality.
5. Select cloud provider and provision managed PostgreSQL with pgvector, HTTPS, backups, authentication, rate limiting, secret management and monitoring before exposing the service publicly.
