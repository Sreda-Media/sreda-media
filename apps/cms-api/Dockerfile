# syntax=docker/dockerfile:1
FROM python:3.14-slim AS python-base
FROM ghcr.io/astral-sh/uv:0.11.16 AS uv
FROM python-base AS build

COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
WORKDIR /srv
COPY pyproject.toml uv.lock ./
COPY apps/cms-api/pyproject.toml apps/cms-api/README.md apps/cms-api/
RUN uv sync --frozen --no-dev --package cms-api

WORKDIR /srv/apps/cms-api
COPY apps/cms-api/apps apps/
COPY apps/cms-api/config config/
COPY apps/cms-api/templates templates/
COPY apps/cms-api/manage.py ./
RUN --mount=type=bind,source=apps/cms-api/.env.deploy-check,target=/tmp/cms-check.env \
    uv run --no-sync --env-file /tmp/cms-check.env manage.py collectstatic --noinput

FROM python-base
ENV PATH="/srv/.venv/bin:${PATH}" PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv/apps/cms-api
COPY --from=build /srv/.venv /srv/.venv
COPY --from=build /srv/apps/cms-api /srv/apps/cms-api
USER 10001:10001
EXPOSE 8000
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "config.asgi:application"]
