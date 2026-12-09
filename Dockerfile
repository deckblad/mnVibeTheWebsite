FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# audiowaveform (BBC, GPL-3.0) draws the waveforms shown in the audio player.
# Its Debian 13 package, checked against the published file's SHA-256.
# To upgrade: change the version and both checksums (sha256sum the new .debs).
# postgresql-client (pg_dump, version 17 like the db service) makes the
# nightly off-site backup.
ARG TARGETARCH
ARG AUDIOWAVEFORM_VERSION=1.10.2
ADD https://github.com/bbc/audiowaveform/releases/download/${AUDIOWAVEFORM_VERSION}/audiowaveform_${AUDIOWAVEFORM_VERSION}-1-13_${TARGETARCH}.deb /tmp/audiowaveform.deb
RUN case "$TARGETARCH" in       amd64) sum=4208706c6ae5ffb5761dddf8294eaf648c7ba9fb4d6fc6ec9f021d1bb109ea6e ;;       arm64) sum=9c7ef10c97ef86422192583ac108d66d1a7ee6f29f049b28a3bb7f88b67ec0d1 ;;       *) echo "No audiowaveform package for $TARGETARCH" >&2; exit 1 ;;     esac     && echo "$sum  /tmp/audiowaveform.deb" | sha256sum -c -     && apt-get update     && apt-get install -y --no-install-recommends /tmp/audiowaveform.deb postgresql-client     && rm -rf /var/lib/apt/lists/* /tmp/audiowaveform.deb     && audiowaveform --version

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
# --timeout 120: audio uploads arrive in 8 MB pieces, which can take a
# minute each on a slow connection (the default is 30 seconds).
CMD ["gunicorn", "mnvibe.wsgi", "--bind", "0.0.0.0:8000", "--workers", "3", "--timeout", "120"]
