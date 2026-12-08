# Personal-GPT-RAG

Production-oriented multilingual RAG platform with hybrid retrieval, graph-augmented context, async ingestion, and JWT-based user auth.

## What This Project Does

- Serves a React chat UI and FastAPI backend.
- Ingests files from upload and Google Drive.
- Builds dense + sparse vector indexes in Qdrant.
- Maintains document graph relations in Neo4j.
- Persists auth/session/user/chat/metadata in MySQL.
- Uses Redis for cache, rate-limit support, and Celery broker/result backend.
- Supports async ingestion tasks through Celery workers.

## Runtime Architecture

```mermaid
flowchart LR
  UI[React Frontend\nfrontend/RAG-UI] -->|HTTP/WS| API[FastAPI API\nbackend/app/main.py]

  API --> RAG[RAG Graph\nbackend/app/core/rag_graph.py]
  RAG --> VS[Qdrant\nDense + Sparse Retrieval]
  RAG --> GS[Neo4j\nGraph Expansion]
  RAG --> SS[SessionService\nRedis + MySQL]

  API --> DB[(MySQL)]
  API --> REDIS[(Redis)]

  API -->|enqueue| CELERY[Celery Worker\nbackend/app/workers/tasks.py]
  CELERY --> ING[Ingestion Pipeline\nbackend/app/ingestion/*]
  ING --> VS
  ING --> GS
  ING --> DB
```

## Repository Layout

### Root

- `.env`, `.env.production`, `.env.docker`: root environment overlays for local/prod/docker helpers.
- `.gitignore`: excludes secrets, runtime data, generated artifacts.
- `docker-compose.yml`: development stack.
- `docker-compose.prod.yml`: production stack behind nginx.

### Scripts (`scripts/`)

- `scripts/dev-watch.ps1`, `scripts/dev-watch.sh`: docker dev workflow with BuildKit support.
- `scripts/start-all.ps1`: native Windows service launcher (non-docker path).
- `scripts/healthcheck.sh`: runtime health diagnostics.
- `scripts/init_mysql.sql`: bootstrap-only MySQL DB initialization.

### Docs (`docs/`)

- `docs/DEV_SETUP.md`: local Docker dev with hot-reload guide.
- `docs/GPU_SETUP.md`: AMD GPU acceleration setup guide.

### Backend

- `backend/app/main.py`: FastAPI app factory, middleware chain, lifespan startup/shutdown.
- `backend/app/config.py`: typed settings and validation (Pydantic settings).
- `backend/app/database.py`: async SQLAlchemy engine/session and metadata initialization.
- `backend/app/dependencies.py`: singleton service wiring and lifecycle cleanup.
- `backend/app/security.py`: password hashing, JWT/token utilities, API-key hashing.
- `backend/app/auth.py`: authentication dependencies (JWT default, API-key explicit).

### API Layer

- `backend/app/api/v1/router.py`: API v1 composition and dependency policies.
- `backend/app/api/v1/auth.py`: register/login/otp/password reset/google auth/api keys/profile.
- `backend/app/api/v1/users.py`: preferences, stats, audit endpoints.
- `backend/app/api/v1/chat.py`: query endpoint + websocket chat.
- `backend/app/api/v1/ingest.py`: upload/sync/status/knowledge-base management.
- `backend/app/api/v1/conversations.py`: conversations and feedback API.
- `backend/app/api/v1/health.py`: liveness/readiness/health probes.

### RAG Core

- `backend/app/core/rag_graph.py`: graph orchestration for full query lifecycle.
- `backend/app/core/graph_nodes.py`: per-stage node logic.
- `backend/app/core/state.py`: typed state shared across RAG stages.
- `backend/app/core/decomposer.py`: question decomposition/normalization.
- `backend/app/core/retriever.py`: retrieval composition and ranking inputs.
- `backend/app/core/refiner.py`: rerank/filter/compress context.
- `backend/app/core/generator.py`: answer generation + citation formatting.
- `backend/app/core/verifier.py`: answer confidence/verification pass.

### Ingestion

- `backend/app/ingestion/processor.py`: file extraction and parsing.
- `backend/app/ingestion/chunker.py`: chunk generation with metadata.
- `backend/app/ingestion/embedder.py`: dense embedding generation.
- `backend/app/ingestion/language_detector.py`: language detection normalization.
- `backend/app/ingestion/ocr.py`: OCR for scanned sources.
- `backend/app/ingestion/graph_builder.py`: Neo4j graph build from ingested chunks.

### Services

- `backend/app/services/vector_store.py`: Qdrant collection and point operations.
- `backend/app/services/graph_store.py`: Neo4j driver and graph operations.
- `backend/app/services/session_service.py`: conversation persistence + cache strategy.
- `backend/app/services/sparse_encoder.py`: sparse representation support.
- `backend/app/services/reranker.py`: retrieval reranking support.
- `backend/app/services/llm_service.py`: provider abstraction (OpenAI/Azure/Gemini config flow).
- `backend/app/services/ingestion_registry.py`: ingestion dedup tracking.
- `backend/app/services/gdrive_service.py`: Google Drive list/download utilities.
- `backend/app/services/email_service.py`: OTP/email dispatch support.

### Data Model

- `backend/app/models/db_models.py`: SQLAlchemy ORM schema.
- `backend/app/models/schemas.py`: API/data contracts (Pydantic models).

### Workers

- `backend/app/workers/tasks.py`: Celery tasks for ingestion and reingestion pipelines.

### Frontend

- `frontend/RAG-UI/src/App.js`: app shell.
- `frontend/RAG-UI/src/components/*`: chat, sync, knowledge-base, auth, settings UI modules.
- `frontend/RAG-UI/src/services/*`: API and websocket clients.
- `frontend/RAG-UI/src/store/*`: state management.
- `frontend/RAG-UI/src/index.js`, `index.css`: entrypoint and global styles.

### Infra (`infra/`)

- `infra/prometheus.yml`, `infra/alert_rules.yml`: monitoring rules.
- `infra/grafana/*`: provisioning + dashboards.
- `infra/qdrant.yaml`: qdrant runtime config.
- `infra/nginx.conf`, `infra/shared-locations.conf`: prod ingress/reverse-proxy config.
- `infra/*.Dockerfile`: custom images for qdrant, prometheus, grafana.

## Credentials, Properties, and Data Storage Architecture

## 1) Credentials and Secrets

### Allowed secret locations

- runtime env variables (`docker-compose*.yml`, shell, CI secrets)
- local ignored env files (`.env`, `backend/.env`)

### Forbidden

- hardcoded secrets in source files
- committed credential JSON/keys/certs

### Current safeguards

- `.gitignore` excludes `.env*`, `backend/credentials/`, `credentials/`, key/cert formats.
- API keys are stored hashed in `api_keys.key_hash`.
- refresh tokens are stored hashed in `user_sessions.refresh_token_hash`.

## 2) Configuration Properties

### Typed config source

- `backend/app/config.py` contains all runtime properties with validation.

### Validation policy in code

- fails startup if critical config is missing (JWT secret, MySQL password, provider config).
- enforces additional production constraints (`COOKIE_SECURE`, `NEO4J_PASSWORD`).

## 3) Persistent Data Storage

### Primary stores

- MySQL: users, auth/session, chats, feedback, ingestion metadata.
- Qdrant: dense+sparse chunk vectors.
- Neo4j: book/chunk graph links.
- Redis: cache/session acceleration and Celery broker/result.

### Volumes in Docker

- MySQL: `mysql_data`
- Redis: `redis_data`
- Neo4j: `neo4j_data`
- Qdrant: `qdrant_data`
- Uploads: `upload_data`
- Monitoring: `prometheus_data`, `grafana_data`

## Bootstrap-Only SQL Policy

- `scripts/init_mysql.sql` is intentionally bootstrap-only.
- It only creates/selects the database and session defaults.
- Table/schema lifecycle belongs to ORM startup and/or migrations.

## Git and Docker Handling

## Git hygiene

- Keep runtime artifacts and secrets ignored.
- Commit only deterministic source/config templates.
- Keep environment examples versioned (never real secrets).

## Docker architecture

- `docker-compose.yml` is local dev (ports exposed, hot-reload behavior).
- `docker-compose.prod.yml` is production profile (nginx reverse proxy, protected internals, backups).
- MySQL host port in dev is `3307` mapped to container `3306` to avoid local conflicts.

## API Security Architecture

- JWT access token is the default app authentication path.
- API key auth is explicit and separated for machine endpoints.
- Public bootstrap routes (register/login/otp/reset/health) remain unauthenticated by design.

## Database Tables and Intent

- `users`: identity and account state.
- `user_sessions`: refresh-token sessions and revocation state.
- `api_keys`: hashed API keys and lifecycle metadata.
- `audit_logs`: security/audit trail events.
- `user_preferences`: per-user UI/runtime behavior.
- `conversations`: chat thread container.
- `chat_messages`: ordered message history.
- `feedback`: user rating/comments on message responses.
- `email_otps`: verification/reset OTP records.
- `ingestion_records`: document-level ingestion ledger.
- `document_chunks`: MySQL mirror for chunk-level metadata.

## Import and Dependency Map (Major Modules)

This is the practical import architecture for maintainability.

- API modules import:
  - FastAPI primitives (routing, dependencies, HTTP exceptions)
  - service accessors from `backend/app/dependencies.py`
  - auth dependencies from `backend/app/auth.py`
  - contracts from `backend/app/models/schemas.py`
- Core RAG modules import:
  - contracts/schemas
  - service interfaces (LLM, vector, graph, session)
- Worker modules import:
  - ingestion modules, service modules, and ORM models for persistence updates
- Auth/security modules import:
  - token utilities from `backend/app/security.py`
  - ORM/session from `backend/app/database.py` + `backend/app/models/db_models.py`

## API Surface (High-Level)

- Authentication: register/login/otp/reset/google/profile/api-keys.
- Users: preferences/audit/stats.
- Chat: synchronous query + websocket streaming.
- Ingestion: upload/sync/status/knowledge base operations.
- Conversations: list/get/delete.
- Feedback: response quality reporting.
- Health: live/ready/aggregate checks.

## Quick Start (Docker Dev)

1. Ensure Docker Desktop is running.
2. Configure `backend/.env` from `backend/.env.example`.
3. Start stack:

```bash
docker compose up -d --build
```

4. Open:

- Frontend: `http://localhost:3000`
- Backend docs: `http://localhost:8000/docs`
- Qdrant: `http://localhost:6333/dashboard`
- Neo4j browser: `http://localhost:7474`
- Grafana: `http://localhost:9091`

## Health and Diagnostics

Run:

```bash
./scripts/healthcheck.sh
```

Checks:

- running container states (dev/prod layouts)
- backend/frontend/qdrant endpoints
- docker local volume usage summary

## Recommended Next Architecture Step

Add migration-first schema control (Alembic) as the sole schema authority and keep ORM `create_all` optional (dev fallback only). This eliminates schema drift risks across environments.
