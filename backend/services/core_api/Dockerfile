# Build from backend/:  docker build -f services/core_api/Dockerfile -t aegis/core-api .
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --no-create-home aegis && install -d -o aegis /mnt/cctv_storage
WORKDIR /app/services/core_api
COPY services/ai_rag_and_agent /app/services/ai_rag_and_agent
COPY services/core_api/requirements.txt .
RUN --mount=type=cache,target=/root/.cache/pip pip install -q pip==25.3 && pip install --timeout 60 --retries 10 --resume-retries 50 -r requirements.txt
COPY services/core_api .
USER 10001
EXPOSE 8000
# Only the web gateway can reach this port (ClusterIP / Compose network). It sets X-Forwarded-For to the real client,
# which the per-IP sign-in limits need. Never publish this port directly while FORWARDED_ALLOW_IPS is "*".
CMD ["uvicorn", "src.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
