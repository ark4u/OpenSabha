# The read API, and the loader run in the same image: `python -m doge.loader`.
FROM python:3.14-slim

# The base image has no bytecode for the standard library, and the doge user cannot write it at run time.
# site-packages holds only pip, which the app never runs.
RUN python -m compileall -q -x /site-packages/ /usr/local/lib/python3.*

COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never PYTHONUNBUFFERED=1

WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv uv sync --locked --no-dev --no-install-project
COPY doge ./doge
COPY migrations ./migrations
# UV_COMPILE_BYTECODE covers only .venv, and the doge user cannot write .pyc files here at run time.
RUN python -m compileall -q doge migrations
ENV PATH="/app/.venv/bin:$PATH"

RUN useradd --system --no-create-home doge
USER doge

EXPOSE 8000
CMD ["sh", "-c", "python -m doge.migrate && uvicorn doge.main:app --host 0.0.0.0 --port 8000"]
