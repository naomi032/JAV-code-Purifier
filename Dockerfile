FROM python:3.12-slim-bookworm

ARG VERSION=3.3.0

LABEL org.opencontainers.image.title="JAV Code Purifier" \
      org.opencontainers.image.description="Local-first media filename organizer, WebUI, CLI and MDCx .strm sync" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.source="https://github.com/naomi032/JAV-code-Purifier" \
      org.opencontainers.image.licenses="MIT"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    JAVPURIFIER_HOME=/config \
    JAVPURIFIER_HOST=0.0.0.0 \
    JAVPURIFIER_PORT=8798

WORKDIR /app

COPY pyproject.toml README.md ./
COPY src ./src
COPY packaging/docker/entrypoint.py /usr/local/bin/purifier-entrypoint

RUN python -m pip install --no-cache-dir --no-deps . \
    && mkdir -p /config \
    && chmod 0755 /usr/local/bin/purifier-entrypoint

EXPOSE 8798
VOLUME ["/config"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/' % os.environ.get('JAVPURIFIER_PORT', '8798'), timeout=4)"]

# The entrypoint optionally drops root to PUID:PGID before starting the app.
ENTRYPOINT ["python", "/usr/local/bin/purifier-entrypoint"]
CMD ["sh", "-c", "exec javpurifier serve --host \"${JAVPURIFIER_HOST:-0.0.0.0}\" --port \"${JAVPURIFIER_PORT:-8798}\" --no-browser"]
