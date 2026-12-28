# Updates run only at image build time. Keep runtime users and entrypoints intact.
FROM nginx:1.30-alpine AS proxy
RUN apk upgrade --no-cache

# Use only the PostgreSQL bootstrap script from the former auto-setup image.
FROM temporalio/auto-setup:1.29.7 AS bootstrap
FROM temporalio/admin-tools:1.30.10 AS tools
FROM temporalio/server:1.30.10 AS temporal
USER root
RUN apk upgrade --no-cache && apk add --no-cache bash
COPY --from=tools /usr/local/bin/temporal /usr/local/bin/temporal-sql-tool /usr/local/bin/
COPY --from=tools /etc/temporal/schema/postgresql /etc/temporal/schema/postgresql
COPY --from=bootstrap /etc/temporal/config/dynamicconfig/ /etc/temporal/config/dynamicconfig/
COPY --from=bootstrap /etc/temporal/auto-setup.sh /etc/temporal/
COPY --chmod=755 temporal.sh /opt/start.sh
ENV TEMPORAL_HOME=/etc/temporal
USER temporal
ENTRYPOINT ["/opt/start.sh"]

FROM quay.io/keycloak/keycloak:26.8.4 AS identity-source
FROM eclipse-temurin:21-jre-alpine AS identity
RUN apk upgrade --no-cache && apk add --no-cache bash coreutils findutils && adduser -D -u 1000 -G root keycloak
COPY --from=identity-source --chown=1000:0 /opt/keycloak /opt/keycloak
USER 1000:0
WORKDIR /opt/keycloak
ENTRYPOINT ["/opt/keycloak/bin/kc.sh"]

FROM axllent/mailpit:v1.35.1 AS mail
RUN apk upgrade --no-cache

# This project uses application OTLP. The opt-in privileged eBPF agent is unused.
FROM grafana/otel-lgtm:0.44.0 AS telemetry-source
FROM registry.access.redhat.com/ubi9/ubi:latest@sha256:2d21cd0f4df65ece0483d3c4469887d09070077ebef20efb9f3da67016718096 AS telemetry-updates
COPY --from=telemetry-source --exclude=otel-lgtm / /runtime/
RUN dnf --installroot=/runtime --releasever=9 --setopt=install_weak_deps=False -y upgrade glibc glibc-common glibc-minimal-langpack shadow-utils && dnf --installroot=/runtime --releasever=9 clean all

FROM telemetry-source AS observability
COPY --from=telemetry-updates /runtime/usr/ /usr/
COPY --from=telemetry-updates /runtime/etc/ /etc/
COPY --from=telemetry-updates /runtime/var/ /var/
RUN rm -f /otel-lgtm/obi/obi
ENV ENABLE_OBI=false

FROM postgres:16-alpine AS database
RUN apk upgrade --no-cache
COPY --chmod=755 database.sh /opt/database.sh
COPY --chmod=755 mark-database.sh /docker-entrypoint-initdb.d/99-clientops-marker.sh
ENTRYPOINT ["/opt/database.sh"]
CMD ["postgres"]

FROM ollama/ollama:0.40.26 AS ollama-source
FROM gcr.io/distroless/cc-debian13:latest@sha256:d3060f1f46d2e4b2e11b5dfc1244df4402ec9f3e3cc2ecca5eae6bd1ee76890a AS inference
COPY --from=ollama-source /usr/bin/ollama /usr/bin/ollama
COPY --from=ollama-source /usr/lib/ollama /usr/lib/ollama
ENV HOME=/root OLLAMA_HOST=0.0.0.0:11434 OLLAMA_NO_CLOUD=1
ENTRYPOINT ["/usr/bin/ollama"]
CMD ["serve"]
