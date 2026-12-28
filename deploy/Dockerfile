FROM node:22-alpine AS dashboard
RUN apk upgrade --no-cache && npm install --global --ignore-scripts --no-audit --no-fund npm@12.2.3
ENV NEXT_TELEMETRY_DISABLED=1
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci --no-fund --no-audit
COPY frontend/ ./
COPY docs/evaluation.json /app/docs/
RUN npm run build

FROM python:3.12-alpine AS dependencies
RUN apk upgrade --no-cache && apk add --no-cache git ca-certificates
WORKDIR /app
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt

FROM dependencies AS application
COPY --from=dashboard /app/frontend/out /app/frontend/out
COPY clientops/ clientops/
COPY migrations/ migrations/
COPY alembic.ini .
COPY deploy/probe.py .
ENV HOME=/tmp
USER 10001:10001
CMD ["python","-m","clientops.runtime","--temporal"]


FROM docker:29-cli AS sandbox-cli
FROM application AS remote-sandbox
COPY --from=sandbox-cli /usr/local/bin/docker /usr/local/bin/docker

FROM python:3.12-alpine AS laptop-init
RUN apk upgrade --no-cache && apk add --no-cache openssl
WORKDIR /app
COPY deploy/configure.py deploy/laptop.py deploy/nginx.conf ./
COPY security/clientops-realm.json ./
ENTRYPOINT ["python","laptop.py"]

FROM application AS server
