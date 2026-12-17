# Base image pinned by tag and digest, same as mfp-mcp.
FROM python:3.12.15-slim-trixie@sha256:05cda9777409a9c3ffddd94a4c476b79f0769a0b4857f0c7ed9226b6800b0d6f

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONPATH=/app/src DATA_DIR=/data PORT=8000

WORKDIR /app
COPY pyproject.toml README.md ./
RUN pip install . && useradd --system --uid 1000 --home-dir /app strong

COPY LICENSE ./
COPY src ./src
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh

EXPOSE 8000
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["python", "-m", "strong_mcp.server"]
