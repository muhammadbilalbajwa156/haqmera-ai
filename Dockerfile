FROM ghcr.io/astral-sh/uv:0.11.32 AS uv

FROM python:3.12-slim
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    PATH=/app/.venv/bin:$PATH \
    UV_LINK_MODE=copy \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev

RUN groupadd --system haqmera && useradd --system --gid haqmera --no-create-home haqmera
RUN install -d -o haqmera -g haqmera -m 0700 /app/.local_data
COPY backend/haqmera ./backend/haqmera
COPY frontend_reference ./frontend_reference

USER haqmera
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn haqmera.main:app --host 0.0.0.0 --port \"${PORT:-8000}\" --no-access-log --ws-max-size 16384 --ws-max-queue 8"]
