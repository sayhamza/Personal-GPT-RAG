FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Download Qdrant binary from GitHub releases
ARG QDRANT_VERSION=1.12.1
RUN curl -fsSL "https://github.com/qdrant/qdrant/releases/download/v${QDRANT_VERSION}/qdrant-x86_64-unknown-linux-musl.tar.gz" \
    | tar -xz -C /usr/local/bin/

RUN mkdir -p /qdrant/storage /qdrant/snapshots

EXPOSE 6333 6334

CMD ["qdrant"]
