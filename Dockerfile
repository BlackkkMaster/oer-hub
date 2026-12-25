FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_PROJECT_ENVIRONMENT="/usr/local"

COPY --from=ghcr.io/astral-sh/uv:0.12.19 /uv /bin/uv

ARG INSTALL_OCR=0
RUN if [ "$INSTALL_OCR" = "1" ]; then \
        apt-get update && apt-get install -y --no-install-recommends \
        tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng poppler-utils \
        && rm -rf /var/lib/apt/lists/*; \
    fi

WORKDIR /app

COPY pyproject.toml uv.lock ./

FROM base AS dev
RUN uv sync --locked --all-groups --no-install-project
COPY oer_hub /app/oer_hub
WORKDIR /app/oer_hub
EXPOSE 8000
CMD python manage.py migrate \
 && python manage.py init_superuser \
 && python manage.py runserver 0.0.0.0:8000

FROM base AS prod
RUN uv sync --locked --no-dev --no-install-project
COPY oer_hub /app/oer_hub
WORKDIR /app/oer_hub
EXPOSE 8000
RUN mkdir -p media static && chown 10001:10001 media static
USER 10001:10001
CMD python manage.py migrate --noinput \
 && python manage.py collectstatic --noinput \
 && exec gunicorn oer_hub.wsgi:application --bind 0.0.0.0:8000 --workers 4 --timeout 120
