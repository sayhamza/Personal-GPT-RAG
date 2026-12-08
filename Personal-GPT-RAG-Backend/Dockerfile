# ── Stage 1: Dependencies ────────────────────────────────────────────────────
FROM python:3.11-slim AS deps

WORKDIR /app

# Copy requirements and GPU detection script first (separate layer for better caching)
COPY requirements.txt scripts/install_torch.py ./

# 1) Auto-detect GPU (CUDA/ROCm) and install the right PyTorch build.
#    Falls back to CPU-only when no GPU is found (default for dev/CI).
# 2) Install all remaining dependencies.
RUN --mount=type=cache,target=/root/.cache/pip \
    python install_torch.py --prefix /install && \
    pip install --prefix=/install -r requirements.txt


# ── Stage 2: Runtime ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

# System deps for OCR + PDF processing
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-urd \
    tesseract-ocr-hin \
    tesseract-ocr-eng \
    libgl1 \
    libglib2.0-0 \
    poppler-utils \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy installed Python packages from deps stage
COPY --from=deps /install /usr/local

# Create non-root user
RUN groupadd -r appuser && useradd -r -g appuser -d /app -s /sbin/nologin appuser

WORKDIR /app

COPY --chown=appuser:appuser . .

# Ensure upload directory exists
RUN mkdir -p /app/uploads && chown appuser:appuser /app/uploads

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=15m --timeout=5s --start-period=20s --retries=3 \
    CMD curl -f http://localhost:8000/api/v1/readyz || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "2"]
