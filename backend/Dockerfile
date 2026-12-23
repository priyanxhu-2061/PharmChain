# A network that inspects HTTPS needs its own certificate to reach PyPI. compose.yaml can
# pass one in as the secret "build_ca"; without it, nothing changes. It is not kept in the image.

# Build stage: installs the packages with uv, and is thrown away.
FROM python:3.12.16-slim-bookworm AS build
RUN --mount=type=secret,id=build_ca \
    if [ -s /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir uv==0.11.32
# Use the image's Python, and compile now, because the container cannot write later.
ENV UV_PYTHON=/usr/local/bin/python3 UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1
WORKDIR /app
# Only these two, so that the packages are installed again only when they change.
COPY pyproject.toml uv.lock ./
# --locked: exactly what uv.lock says, or an error. --no-dev: no test or lint packages.
RUN --mount=type=secret,id=build_ca \
    if [ -s /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca; fi; \
    uv sync --locked --no-dev --no-cache

# Final stage: the packages and the application. No uv, no tests.
FROM python:3.12.16-slim-bookworm
ENV PATH=/app/.venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=build /app/.venv .venv
COPY alembic.ini ./
COPY alembic alembic
COPY app app
# The modes are set here: the files copied keep those of the checkout, which may be readable
# by their owner only, and then the container's user could not read them.
RUN chmod -R u=rwX,go=rX alembic.ini alembic app && python -m compileall -q app alembic
# compose.yaml chooses the user; this is for anyone who runs the image without it.
USER nobody
# One process: failed logins are counted in its memory. --no-proxy-headers: without it, a
# caller could choose the address that the count goes by, with X-Forwarded-For.
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000", \
     "--workers", "1", "--no-proxy-headers"]
