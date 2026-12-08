"""
FastAPI application entry point.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from app.api.v1.router import router as api_v1_router
from app.config import get_settings
from app.middleware import (
    CorrelationMiddleware,
    CSRFMiddleware,
    MetricsMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
)

import structlog

# ── Logging Configuration ───────────────────────────────────────────────────

_settings_for_logging = get_settings()
_log_renderer = (
    structlog.processors.JSONRenderer()
    if _settings_for_logging.log_format == "json"
    else structlog.dev.ConsoleRenderer()
)

structlog.configure(
    processors=[
        structlog.contextvars.merge_contextvars,
        structlog.processors.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        _log_renderer,
    ],
    wrapper_class=structlog.make_filtering_bound_logger(20),
)

logger = structlog.get_logger(__name__)


# ── Application Lifespan ────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: connect services. Shutdown: close connections."""
    logger.info("starting_app", version="1.0.0")

    from app.database import init_db, close_db
    import app.models.db_models  # noqa: F401 – ensure models are registered with Base

    try:
        await init_db()
        logger.info("mysql_connected")
    except Exception as e:
        logger.error("mysql_connection_failed", error=str(e))

    from app.dependencies import get_vector_store, get_graph_store, get_session_service

    try:
        vs = await get_vector_store()
        logger.info("qdrant_status", connected=vs.is_connected)
    except Exception as e:
        logger.error("qdrant_init_failed", error=str(e))

    try:
        gs = await get_graph_store()
        logger.info("neo4j_status", connected=gs.is_connected)
    except Exception as e:
        logger.error("neo4j_init_failed", error=str(e))

    try:
        ss = await get_session_service()
        logger.info("redis_status", connected=ss.is_connected)
    except Exception as e:
        logger.error("redis_init_failed", error=str(e))

    # Start background system metrics collector
    from app.middleware.metrics import collect_system_metrics

    metrics_task = asyncio.create_task(collect_system_metrics())

    yield

    metrics_task.cancel()
    logger.info("shutting_down")
    from app.dependencies import shutdown_services

    await shutdown_services()
    await close_db()


# ── App Factory ─────────────────────────────────────────────────────────────

settings = get_settings()

app = FastAPI(
    title="Personal-GPT",
    description="Multilingual RAG system with hybrid search, graph-augmented retrieval, and real-time ingestion.",
    version="1.0.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── Global Exception Handler ────────────────────────────────────────────────


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    """Catch-all: log unexpected errors, return generic 500 (no stack leak)."""
    logger.error(
        "unhandled_exception",
        path=request.url.path,
        method=request.method,
        error=str(exc),
        exc_info=exc,
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal error occurred. Please try again later."},
    )


# ── Middleware Stack (order matters: last added = outermost) ────────────────

# 0. GZip compression (outermost – compresses all responses > 1KB)
app.add_middleware(GZipMiddleware, minimum_size=1000)

# 1. Correlation ID (every request gets traced)
app.add_middleware(CorrelationMiddleware)

# 2. Metrics (request count, duration, active requests)
app.add_middleware(MetricsMiddleware)

# 3. Security headers
app.add_middleware(SecurityHeadersMiddleware)

# 4. Rate limiting
app.add_middleware(RateLimitMiddleware)

# 5. CSRF protection
app.add_middleware(CSRFMiddleware)

# 6. CORS (innermost middleware, closest to app logic)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*", "X-CSRF-Token", "X-Request-ID"],
    expose_headers=["X-CSRF-Token", "X-Request-ID"],
)

# ── Routes ──────────────────────────────────────────────────────────────────

app.include_router(api_v1_router)

# Prometheus metrics endpoint (not behind /api/v1 prefix)
from app.middleware.metrics import metrics_endpoint

app.add_route("/metrics", metrics_endpoint, methods=["GET"], include_in_schema=False)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
async def root():
    """API index – shows all available routes and dashboards."""
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Personal-GPT API</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;background:#0f172a;color:#e2e8f0;min-height:100vh;padding:2rem}
.container{max-width:900px;margin:0 auto}
h1{font-size:2rem;color:#10b981;margin-bottom:.5rem}
.subtitle{color:#94a3b8;margin-bottom:2rem}
.section{background:#1e293b;border:1px solid #334155;border-radius:12px;padding:1.5rem;margin-bottom:1.5rem}
.section h2{color:#f1f5f9;font-size:1.1rem;margin-bottom:1rem;display:flex;align-items:center;gap:.5rem}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(250px,1fr));gap:1rem}
a.card{display:block;padding:1rem;background:#0f172a;border:1px solid #334155;border-radius:8px;text-decoration:none;transition:all .2s}
a.card:hover{border-color:#10b981;transform:translateY(-2px)}
.card-title{color:#10b981;font-weight:600;font-size:.95rem}
.card-desc{color:#94a3b8;font-size:.8rem;margin-top:.25rem}
.badge{display:inline-block;padding:2px 8px;border-radius:4px;font-size:.7rem;font-weight:600;margin-left:.5rem}
.badge-get{background:#064e3b;color:#6ee7b7}
.badge-post{background:#1e3a5f;color:#7dd3fc}
.badge-ext{background:#3b0764;color:#d8b4fe}
table{width:100%;border-collapse:collapse;font-size:.85rem}
td,th{padding:.5rem .75rem;text-align:left;border-bottom:1px solid #334155}
th{color:#94a3b8;font-weight:500}
td:first-child{font-family:monospace;color:#67e8f9}
.status{color:#10b981}
</style>
</head>
<body>
<div class="container">
<h1>&#9889; Personal-GPT API</h1>
<p class="subtitle">v1.0.0 &mdash; Multilingual RAG with Hybrid Search</p>

<div class="section">
<h2>&#128203; API Documentation</h2>
<div class="grid">
<a class="card" href="/docs"><span class="card-title">Swagger UI</span><span class="badge badge-ext">Interactive</span><p class="card-desc">Try API endpoints interactively</p></a>
<a class="card" href="/redoc"><span class="card-title">ReDoc</span><span class="badge badge-ext">Reference</span><p class="card-desc">Clean API reference documentation</p></a>
<a class="card" href="/openapi.json"><span class="card-title">OpenAPI Schema</span><span class="badge badge-get">JSON</span><p class="card-desc">Raw OpenAPI 3.0 spec</p></a>
</div>
</div>

<div class="section">
<h2>&#128293; API Routes (v1)</h2>
<table>
<tr><th>Endpoint</th><th>Method</th><th>Description</th></tr>
<tr><td>/api/v1/health</td><td><span class="badge badge-get">GET</span></td><td>Health check – all services</td></tr>
<tr><td>/api/v1/auth/register</td><td><span class="badge badge-post">POST</span></td><td>Register new account</td></tr>
<tr><td>/api/v1/auth/login</td><td><span class="badge badge-post">POST</span></td><td>Login (email/username + password)</td></tr>
<tr><td>/api/v1/auth/google</td><td><span class="badge badge-post">POST</span></td><td>Google OAuth login</td></tr>
<tr><td>/api/v1/auth/verify-otp</td><td><span class="badge badge-post">POST</span></td><td>Verify email OTP</td></tr>
<tr><td>/api/v1/auth/refresh</td><td><span class="badge badge-post">POST</span></td><td>Refresh access token</td></tr>
<tr><td>/api/v1/auth/logout</td><td><span class="badge badge-post">POST</span></td><td>Logout (revoke session)</td></tr>
<tr><td>/api/v1/auth/me</td><td><span class="badge badge-get">GET</span></td><td>Current user profile</td></tr>
<tr><td>/api/v1/query</td><td><span class="badge badge-post">POST</span></td><td>RAG query (non-streaming)</td></tr>
<tr><td>/api/v1/ws/chat</td><td><span class="badge badge-ext">WS</span></td><td>Streaming RAG chat (WebSocket)</td></tr>
<tr><td>/api/v1/upload</td><td><span class="badge badge-post">POST</span></td><td>Upload document for ingestion</td></tr>
<tr><td>/api/v1/conversations</td><td><span class="badge badge-get">GET</span></td><td>List conversations</td></tr>
</table>
</div>

<div class="section">
<h2>&#128736; Service Dashboards</h2>
<div class="grid">
<a class="card" href="http://localhost:6333/dashboard" target="_blank"><span class="card-title">Qdrant Dashboard</span><span class="badge badge-ext">:6333</span><p class="card-desc">Vector DB – collections, points, search</p></a>
<a class="card" href="http://localhost:7474" target="_blank"><span class="card-title">Neo4j Browser</span><span class="badge badge-ext">:7474</span><p class="card-desc">Graph DB – Cypher queries, visualization</p></a>
<a class="card" href="http://localhost:5555" target="_blank"><span class="card-title">Celery Flower</span><span class="badge badge-ext">:5555</span><p class="card-desc">Task queue monitoring (run flower first)</p></a>
<a class="card" href="http://localhost:3000" target="_blank"><span class="card-title">Frontend UI</span><span class="badge badge-ext">:3000</span><p class="card-desc">React app – chat interface</p></a>
</div>
</div>

<div class="section">
<h2>&#9989; Quick Health</h2>
<p style="font-size:.85rem;color:#94a3b8">GET <a href="/api/v1/health" style="color:#67e8f9">/api/v1/health</a> – returns status of MySQL, Qdrant, Neo4j, Redis</p>
</div>
</div>
</body>
</html>"""
