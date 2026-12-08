FROM debian:bookworm-slim

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl ca-certificates adduser libfontconfig1 musl \
    && rm -rf /var/lib/apt/lists/*

ARG GRAFANA_VERSION=11.4.0
RUN curl -fsSL https://dl.grafana.com/oss/release/grafana-${GRAFANA_VERSION}.linux-amd64.tar.gz \
    | tar -xz --strip-components=1 -C /usr/local/ \
    && adduser --system --no-create-home --group grafana \
    && mkdir -p /var/lib/grafana /var/log/grafana /etc/grafana \
    && chown -R grafana:grafana /var/lib/grafana /var/log/grafana

ENV GF_PATHS_DATA=/var/lib/grafana \
    GF_PATHS_LOGS=/var/log/grafana \
    GF_PATHS_PLUGINS=/var/lib/grafana/plugins \
    GF_PATHS_PROVISIONING=/etc/grafana/provisioning

RUN mkdir -p /etc/grafana/provisioning/datasources \
    /etc/grafana/provisioning/dashboards \
    /etc/grafana/dashboards \
    && chown -R grafana:grafana /etc/grafana

EXPOSE 3000
VOLUME /var/lib/grafana

USER grafana
ENTRYPOINT ["grafana", "server"]
CMD ["--homepath=/usr/local/", "--config=/usr/local/conf/defaults.ini"]
