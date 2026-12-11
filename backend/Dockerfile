# ARTEX API image. The evidence key is never an image argument: it is read from
# the process environment at run time (see infra/docker-compose.yml).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY alembic.ini ./
COPY migrations ./migrations
COPY artex ./artex
COPY scripts ./scripts

# Run as an unprivileged user. Nothing in the image is writable by it except
# /tmp, so a compromised process can not edit the application.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin artex \
    && chown -R artex:artex /app
USER artex

EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=6 \
  CMD ["python", "-c", "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

# ARTEX_RUN_MIGRATIONS=1 makes startup apply the Alembic chain before serving.
CMD ["uvicorn", "artex.main:app", "--host", "0.0.0.0", "--port", "8000"]
