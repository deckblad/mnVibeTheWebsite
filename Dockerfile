FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dev images also get the test and lint tools (set by compose.dev.yml).
ARG INSTALL_DEV=false

COPY pyproject.toml README.md ./
COPY mnvibe ./mnvibe
COPY manage.py ./
RUN if [ "$INSTALL_DEV" = "true" ]; then pip install ".[dev]"; else pip install .; fi

RUN useradd --system --uid 1000 app \
    && mkdir -p /data/media /app/staticfiles \
    && chown -R app /data /app/staticfiles
USER app

EXPOSE 8000
CMD ["gunicorn", "mnvibe.wsgi", "--bind", "0.0.0.0:8000", "--workers", "3"]
