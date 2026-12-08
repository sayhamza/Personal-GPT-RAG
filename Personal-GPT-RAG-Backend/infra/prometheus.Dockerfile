FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

ARG PROMETHEUS_VERSION=2.53.4
RUN curl -fsSL https://github.com/prometheus/prometheus/releases/download/v${PROMETHEUS_VERSION}/prometheus-${PROMETHEUS_VERSION}.linux-amd64.tar.gz \
    | tar -xz --strip-components=1 -C /usr/local/bin/ \
    prometheus-${PROMETHEUS_VERSION}.linux-amd64/prometheus \
    prometheus-${PROMETHEUS_VERSION}.linux-amd64/promtool

RUN mkdir -p /etc/prometheus /prometheus
COPY prometheus.yml /etc/prometheus/prometheus.yml
COPY alert_rules.yml /etc/prometheus/alert_rules.yml

EXPOSE 9090
VOLUME /prometheus

ENTRYPOINT ["prometheus"]
CMD ["--config.file=/etc/prometheus/prometheus.yml", "--storage.tsdb.path=/prometheus", "--storage.tsdb.retention.time=15d"]
