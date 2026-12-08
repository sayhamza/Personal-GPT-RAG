"""
Prometheus metrics middleware and metric definitions.
Exposes request counts, latencies, system metrics, and business metrics.
"""

from __future__ import annotations

import asyncio
import os
import time

import psutil
from prometheus_client import Counter, Histogram, Gauge, Info, generate_latest, CONTENT_TYPE_LATEST
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

# ── Metric Definitions ──────────────────────────────────────────────────────

APP_INFO = Info("app", "Application info")
APP_INFO.info({"name": "personal_gpt", "version": "1.0.0"})

# ── System / Process Metrics ────────────────────────────────────────────────

SYSTEM_CPU_PERCENT = Gauge(
    "system_cpu_usage_percent",
    "System-wide CPU usage percentage",
)

SYSTEM_MEMORY_USAGE = Gauge(
    "system_memory_usage_bytes",
    "System memory usage in bytes",
    ["type"],  # used | available | total
)

SYSTEM_MEMORY_PERCENT = Gauge(
    "system_memory_usage_percent",
    "System memory usage percentage",
)

SYSTEM_DISK_USAGE = Gauge(
    "system_disk_usage_bytes",
    "Disk usage in bytes",
    ["type"],  # used | free | total
)

SYSTEM_DISK_PERCENT = Gauge(
    "system_disk_usage_percent",
    "Disk usage percentage",
)

SYSTEM_NET_IO = Counter(
    "system_network_bytes_total",
    "Network I/O bytes",
    ["direction"],  # sent | received
)

PROCESS_CPU_PERCENT = Gauge(
    "process_cpu_usage_percent",
    "Process CPU usage percentage",
)

PROCESS_MEMORY_RSS = Gauge(
    "process_memory_rss_bytes",
    "Process resident set size in bytes",
)

PROCESS_MEMORY_PERCENT = Gauge(
    "process_memory_usage_percent",
    "Process memory usage percentage",
)

PROCESS_THREADS = Gauge(
    "process_thread_count",
    "Number of threads in the process",
)

PROCESS_OPEN_FDS = Gauge(
    "process_open_file_descriptors",
    "Number of open file descriptors",
)

SYSTEM_UPTIME = Gauge(
    "system_uptime_seconds",
    "System uptime in seconds",
)

# ── HTTP Metrics ────────────────────────────────────────────────────────────

REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "status"],
)

RESPONSE_SIZE = Histogram(
    "http_response_size_bytes",
    "HTTP response size in bytes",
    ["method", "endpoint"],
    buckets=(100, 500, 1000, 5000, 10000, 50000, 100000, 500000, 1000000),
)

REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "HTTP request duration in seconds",
    ["method", "endpoint"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0),
)

ACTIVE_REQUESTS = Gauge(
    "http_active_requests",
    "Number of active HTTP requests",
)

ACTIVE_WEBSOCKETS = Gauge(
    "ws_active_connections",
    "Number of active WebSocket connections",
)

LLM_REQUEST_COUNT = Counter(
    "llm_requests_total",
    "Total LLM API requests",
    ["model", "status"],
)

LLM_REQUEST_DURATION = Histogram(
    "llm_request_duration_seconds",
    "LLM API request duration in seconds",
    ["model"],
    buckets=(0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0, 120.0),
)

LLM_TOKEN_USAGE = Counter(
    "llm_tokens_total",
    "Total LLM tokens used",
    ["model", "type"],  # type: prompt | completion
)

RAG_QUERY_COUNT = Counter(
    "rag_queries_total",
    "Total RAG pipeline queries",
    ["outcome"],  # cache_hit | rag_success | no_results | direct_llm | error
)

RAG_QUERY_DURATION = Histogram(
    "rag_query_duration_seconds",
    "RAG pipeline query duration in seconds",
    buckets=(0.5, 1.0, 2.0, 5.0, 10.0, 30.0, 60.0),
)

CACHE_OPS = Counter(
    "cache_operations_total",
    "Cache operations",
    ["operation", "result"],  # operation: get|set, result: hit|miss|error
)

INGESTION_COUNT = Counter(
    "ingestion_tasks_total",
    "Document ingestion tasks",
    ["status"],  # completed | failed
)

CIRCUIT_BREAKER_STATE = Gauge(
    "circuit_breaker_state",
    "Circuit breaker state (0=closed, 1=open, 2=half-open)",
    ["service"],
)


# ── Prometheus Metrics Endpoint ─────────────────────────────────────────────


async def metrics_endpoint(request: Request) -> Response:
    """Expose Prometheus metrics at /metrics."""
    return Response(
        content=generate_latest(),
        media_type=CONTENT_TYPE_LATEST,
    )


# ── System Metrics Collector (background task) ──────────────────────────────

_PROCESS = psutil.Process(os.getpid())
_BOOT_TIME = psutil.boot_time()
_PREV_NET_IO = psutil.net_io_counters()


async def collect_system_metrics():
    """Background task that updates system/process gauges every 10 seconds."""
    global _PREV_NET_IO
    while True:
        try:
            # System CPU (non-blocking, 1s interval averaged)
            cpu_percent = psutil.cpu_percent(interval=None)
            SYSTEM_CPU_PERCENT.set(cpu_percent)

            # System memory
            mem = psutil.virtual_memory()
            SYSTEM_MEMORY_USAGE.labels(type="used").set(mem.used)
            SYSTEM_MEMORY_USAGE.labels(type="available").set(mem.available)
            SYSTEM_MEMORY_USAGE.labels(type="total").set(mem.total)
            SYSTEM_MEMORY_PERCENT.set(mem.percent)

            # Disk usage (root)
            disk = psutil.disk_usage("/")
            SYSTEM_DISK_USAGE.labels(type="used").set(disk.used)
            SYSTEM_DISK_USAGE.labels(type="free").set(disk.free)
            SYSTEM_DISK_USAGE.labels(type="total").set(disk.total)
            SYSTEM_DISK_PERCENT.set(disk.percent)

            # Network I/O (cumulative counters)
            net = psutil.net_io_counters()
            SYSTEM_NET_IO.labels(direction="sent")._value.set(net.bytes_sent)
            SYSTEM_NET_IO.labels(direction="received")._value.set(net.bytes_recv)

            # Process metrics
            PROCESS_CPU_PERCENT.set(_PROCESS.cpu_percent(interval=None))
            mem_info = _PROCESS.memory_info()
            PROCESS_MEMORY_RSS.set(mem_info.rss)
            PROCESS_MEMORY_PERCENT.set(_PROCESS.memory_percent())
            PROCESS_THREADS.set(_PROCESS.num_threads())
            try:
                PROCESS_OPEN_FDS.set(_PROCESS.num_fds())
            except AttributeError:
                # num_fds not available on Windows
                pass

            # Uptime
            SYSTEM_UPTIME.set(time.time() - _BOOT_TIME)

        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass

        await asyncio.sleep(10)


# ── Request Duration Middleware ─────────────────────────────────────────────


class MetricsMiddleware(BaseHTTPMiddleware):
    """Track request count, duration, and active request gauge."""

    SKIP_PATHS = frozenset(("/metrics", "/", "/docs", "/openapi.json", "/redoc"))

    async def dispatch(self, request: Request, call_next):
        if request.url.path in self.SKIP_PATHS:
            return await call_next(request)

        method = request.method
        # Normalize path to avoid high-cardinality (strip IDs)
        path = self._normalize_path(request.url.path)

        ACTIVE_REQUESTS.inc()
        start = time.perf_counter()

        try:
            response = await call_next(request)
            status = str(response.status_code)
        except Exception:
            status = "500"
            raise
        finally:
            duration = time.perf_counter() - start
            ACTIVE_REQUESTS.dec()
            REQUEST_COUNT.labels(method=method, endpoint=path, status=status).inc()
            REQUEST_DURATION.labels(method=method, endpoint=path).observe(duration)

        # Track response size if Content-Length header is present
        content_length = response.headers.get("content-length")
        if content_length:
            RESPONSE_SIZE.labels(method=method, endpoint=path).observe(int(content_length))

        return response

    @staticmethod
    def _normalize_path(path: str) -> str:
        """Replace dynamic path segments with placeholders to limit cardinality."""
        parts = path.split("/")
        normalized = []
        for i, part in enumerate(parts):
            # UUID-like or numeric IDs
            if len(part) > 20 or (part and part.replace("-", "").isalnum() and any(c.isdigit() for c in part) and len(part) > 8):
                normalized.append(":id")
            else:
                normalized.append(part)
        return "/".join(normalized)
