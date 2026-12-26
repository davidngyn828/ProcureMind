# Build from the repository root: the fake model reads data/synthetic.
FROM python:3.12-slim
RUN pip install --no-cache-dir uv==0.9.28
WORKDIR /srv/backend
ENV UV_HTTP_TIMEOUT=600 PATH=/srv/backend/.venv/bin:$PATH
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-cache
COPY backend/alembic.ini ./
COPY backend/migrations migrations
COPY backend/app app
COPY data/synthetic /srv/data/synthetic
RUN useradd --system app && mkdir /storage && chown app /storage
USER app
EXPOSE 8010
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.asgi:app --host 0.0.0.0 --port 8010"]
