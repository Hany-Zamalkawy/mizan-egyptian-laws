# Deployment and Product Upgrade Plan

This plan adapts the recent product recommendations to the existing El-Mizan repository. It records the current implementation boundaries and a staged path for Hugging Face deployment and a dedicated chat interface. It does not claim that a cloud deployment has already happened.

## Current baseline

The repository already includes several of the suggested capabilities:

- A CI workflow and dependency-light Python unit tests.
- Source-attributed legal records, version dates, verification flags, citations, and assistant abstention when verified evidence is insufficient.
- PostgreSQL quality metrics, pipeline outcomes, and source-freshness analytics.
- An Arabic React interface with search, timelines, comparison, procedures, amendment graph, and monitoring.
- Environment-based secrets and a local Compose stack for PostgreSQL/pgvector, FastAPI, and the frontend.

The key boundary remains legal verification: records are selective, and seeded records stay unverified until an authorized editor checks official sources and dates. See [Platform Guide](PLATFORM.md) and [Roadmap Implementation](ROADMAP_IMPLEMENTATION.md).

## Hugging Face options

### Hugging Face Spaces

Spaces can host Docker applications and public demos. The current product is a three-service Compose stack, while a Docker Space runs a single application container. Do not expect the current \`docker-compose.yml\` to run unchanged as a Space.

**Recommended first deployment: host the frontend in a Docker Space and keep the API and PostgreSQL in a separately managed, HTTPS-protected environment.**

The current frontend image uses Nginx and proxies \`/api/\` to the Compose hostname \`api:8000\`. To use it from a Space:

1. Make the Nginx API upstream configurable at container startup, with the remote API URL supplied as a non-secret Space variable.
2. Allow the Space's exact origin in the API's \`CORS_ORIGINS\` setting.
3. Set the Space Docker metadata \`app_port\` to the port Nginx listens on, or change the container to the documented Space port.
4. Keep the API and database private where possible. If the API must be reachable by the Space, expose only HTTPS endpoints and protect costly or sensitive routes with authentication and rate limits.
5. Store credentials as Space Secrets. Never put \`PG_PASSWORD\`, \`ADMIN_TOKEN\`, or provider API keys in frontend code, Docker build arguments, or public files.
6. Publish only records and text that are permitted for public redistribution. A public Space makes the displayed application available to its visitors.

An alternative is one custom Space container that runs both the frontend and API and connects to an external managed PostgreSQL/pgvector database. That requires a process supervisor, runtime configuration, health checks, backups, authentication, and a deployment-specific Dockerfile. It is a larger change than the frontend-only demo.

**Suggested rollout**

- Start with a public read-only demo backed by a small, reviewed dataset.
- Use the API's verified retrieval path for legal answers; preserve source links, effective-date status, and abstention behavior.
- Keep editorial/admin endpoints private and require \`ADMIN_TOKEN\` only on the server side.
- Add rate limits and request monitoring before exposing model-backed generation.
- Document that public hosting may involve provider processing and does not meet a local-only privacy expectation.

## HuggingChat and Hugging Face Chat UI

These names describe different integration choices:

- **HuggingChat** is Hugging Face's hosted chat application. Uploading Mizan data to a Space does not make that data available to HuggingChat, and the hosted application should not be treated as a private Mizan deployment.
- **Hugging Face Chat UI** is the open-source codebase that powers HuggingChat and can be self-hosted. It can be considered as a separate chat frontend for Mizan.

The current Mizan assistant is a REST endpoint at \`POST /api/assistant\`. It accepts a query and optional \`as_of\` date, then returns an answer, status, retrieval mode, cited sources, and disclaimer. It is not currently an OpenAI-compatible \`/v1/chat/completions\` endpoint.

To connect a self-hosted Chat UI:

1. Choose either a small adapter that exposes an OpenAI-compatible chat endpoint and calls \`/api/assistant\`, or build a Mizan-specific chat frontend that calls \`/api/assistant\` directly.
2. Preserve Mizan's verified-only retrieval and source citations in every response. Do not let the UI bypass the API and query the database directly.
3. Map the conversation's selected date to \`as_of\`; if the interface cannot supply a date, state that the answer uses the API's default date behavior.
4. Keep provider credentials and any adapter-to-API token on the server. Add authentication, rate limits, timeouts, and request-size limits before allowing public use.
5. Test behavior for no verified sources, unavailable model providers, and unknown effective dates. The UI must retain the API's abstention and currentness warnings.

Connecting to the hosted HuggingChat service would require a supported, secure integration mechanism and must not expose private Mizan endpoints or credentials. The recommended project path is self-hosted Chat UI or a custom Mizan frontend.

## Remaining professionalization work

| Area | Existing baseline | Next useful improvement |
|---|---|---|
| CI and tests | CI workflow and unit tests are present. | Add integration tests for migrations, API/database behavior, and the deployed frontend/API contract. |
| Legal provenance | Records carry sources, verification state, dates, citations, and caveats. | Build a reviewer-owned answer benchmark and audit source links and effective-date boundaries. |
| Monitoring | Pipeline, quality, and source-freshness metrics are exposed. | Add alerting for repeated pipeline failures, stale sources, and quality regressions. |
| User experience | Arabic product flows cover search, timelines, comparison, procedures, graph, and analytics. | Add accessible loading/error/empty states and explain why unverified records are excluded. |
| Security | Secrets are environment-based; local API binding is restricted by default. | Add authentication and rate limits before public deployment; keep editorial routes private and configure backups/TLS. |
| Deployment | Local Docker Compose is documented; no cloud deployment is claimed. | Deploy a small read-only Space demo first, then decide whether to operate a separate secured API or a combined service. |

## Suggested implementation order

1. Parameterize the frontend Nginx upstream and add a Docker Space build profile.
2. Deploy a small demo with reviewed public data and verify the API origin, health behavior, and source links.
3. Add public API authentication/rate limits and deployment monitoring before enabling model-backed responses.
4. Prototype a Chat UI adapter in a separate branch; verify citations, date handling, and abstention before replacing the existing assistant UI.
5. Record deployment costs, data handling, and known limitations in the project runbook.

## References

- [Hugging Face Spaces overview](https://huggingface.co/docs/hub/en/spaces-overview)
- [Docker Spaces guide](https://huggingface.co/docs/hub/spaces-sdks-docker)
- [Hugging Face Chat UI source](https://github.com/huggingface/chat-ui)
