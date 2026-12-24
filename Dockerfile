# Exact versions, so that the same code always gives the same image.
FROM node:24-slim@sha256:57701ab7c5e907b8a28c043c4ae5dad66156fc2016bc05602f07d688cf2c0202 AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS python
COPY --from=ghcr.io/astral-sh/uv:0.13.1@sha256:4a1f3666816dafadd20ceb71eac9a7d56d7ef30279f7d64048519ab901ada336 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /src/app
COPY verifier /src/verifier
COPY app/pyproject.toml app/uv.lock app/README.md ./
RUN uv sync --locked --no-dev --extra hosted --no-install-project --no-editable
COPY app/src ./src
RUN uv sync --locked --no-dev --extra hosted --no-editable

FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76
# Git copies the students' public projects. Nothing in them is ever run.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app
COPY --from=python /src/app/.venv /src/app/.venv
COPY --from=web /web/out /srv/site
COPY LICENSE /srv/LICENSE
# Without the last one, every thread reserves memory that it never uses, and the limits that we
# put on reading a project count it.
ENV PATH=/src/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 HOME=/tmp MALLOC_ARENA_MAX=2
# The Postgres driver brings its own OpenSSL, which does not know where the certificates are.
ENV PGSSLROOTCERT=/etc/ssl/certs/ca-certificates.crt
USER 10001
WORKDIR /tmp
EXPOSE 8000
ENTRYPOINT ["proofapply"]
CMD ["host", "--help"]
