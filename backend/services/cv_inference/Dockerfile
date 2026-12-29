# One worker per camera. CPU image by default, from backend/:
#   docker build -f services/cv_inference/Dockerfile -t aegis/cv-inference .
# GPU image (needs the NVIDIA container toolkit on the host):
#   docker build -f services/cv_inference/Dockerfile --build-arg REQUIREMENTS=requirements.txt \
#     --build-arg BASE=<a CUDA 12 image with Python 3.12> -t aegis/cv-inference:gpu .
# Model weights are not in the image or in git: mount them at /app/weights.
ARG BASE=python:3.12-slim
FROM ${BASE}
ARG REQUIREMENTS=requirements-cpu.txt
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN useradd --uid 10001 --no-create-home aegis && install -d -o aegis /mnt/cctv_storage
WORKDIR /app
COPY services/cv_inference/requirements*.txt ./
RUN --mount=type=cache,target=/root/.cache/pip pip install -q pip==25.3 && pip install --timeout 60 --retries 10 --resume-retries 50 -r ${REQUIREMENTS}
COPY services/cv_inference .
USER 10001
ENTRYPOINT ["python", "-m", "src.main"]
