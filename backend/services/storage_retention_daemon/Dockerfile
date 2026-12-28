# Build from backend/:  docker build -f services/storage_retention_daemon/Dockerfile .
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --uid 10001 --no-create-home aegis && install -d -o aegis /mnt/cctv_storage
WORKDIR /app
COPY services/storage_retention_daemon/requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 120 --retries 10 -r requirements.txt
COPY services/storage_retention_daemon .
USER 10001
CMD ["python", "-m", "src.main"]
