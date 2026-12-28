FROM node:22-alpine AS node
RUN apk upgrade --no-cache && npm install --global --ignore-scripts --no-audit --no-fund npm@12.2.3
# npm 12 still bundles tar 7. Install the patched tar with its own dependencies.
RUN npm install --prefix /opt/tar-fix --no-audit --no-fund --ignore-scripts tar@8.2.3 \
    && rm -rf /usr/local/lib/node_modules/npm/node_modules/tar \
    && ln -s /opt/tar-fix/node_modules/tar /usr/local/lib/node_modules/npm/node_modules/tar
FROM eclipse-temurin:17-jdk-alpine AS java
RUN apk upgrade --no-cache
FROM python:3.12-alpine
RUN apk upgrade --no-cache
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /opt/npm
COPY --from=node /opt/tar-fix /opt/tar-fix
RUN apk add --no-cache libstdc++ freetype fontconfig libgcc
COPY --from=java /opt/java/openjdk /opt/jdk
COPY runner.py qa_probe.py /opt/
ENV HOME=/tmp/home PATH=/opt/jdk/bin:$PATH PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
WORKDIR /tmp
ENTRYPOINT ["python","-I","-B","/opt/runner.py"]
