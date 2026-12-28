# Build from backend/:  docker build -f services/video_ingestion/Dockerfile .
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --no-create-home aegis && install -d -o aegis /mnt/cctv_storage
WORKDIR /app
COPY services/video_ingestion/requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip pip install --timeout 120 --retries 10 -r requirements.txt
COPY services/video_ingestion .
USER 10001
CMD ["python", "-m", "src.main"]
