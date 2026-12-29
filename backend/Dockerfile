FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml uv.lock ./
# uv is only mounted for this step, so it is not in the image. Bytecode is compiled here because
# the root filesystem is read-only in the cluster.
RUN --mount=from=ghcr.io/astral-sh/uv:0.14.0,source=/uv,target=/bin/uv \
    UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 uv sync --locked --no-dev --no-cache
ENV PATH="/app/.venv/bin:$PATH"
COPY . .
RUN useradd --create-home app && mkdir -p /data/uploads && chown -R app /data
USER app
EXPOSE 8000
# The client address comes from X-Forwarded-For, read from the right and only past proxies on
# private networks (Caddy, ingress-nginx). Trusting every address let clients choose their own,
# which defeats the login lockout.
ENV UVICORN_FORWARDED_ALLOW_IPS="127.0.0.0/8,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7,::1"
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
