FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml README.md ./
COPY mnvibe ./mnvibe
COPY manage.py ./
RUN pip install .

# Collected static files are shared with Caddy through a volume.
RUN DJANGO_SECRET_KEY=build python manage.py collectstatic --noinput

RUN useradd --system --uid 1000 app && mkdir -p /data/media && chown -R app /data
USER app

EXPOSE 8000
CMD ["gunicorn", "mnvibe.wsgi", "--bind", "0.0.0.0:8000", "--workers", "3"]
