# lecture — the transcription service, containerised.
#
# BUILD CONTEXT IS THIS DIRECTORY, not the repository root:
#
#     docker build -t avatarengine-lecture:dev lecture/
#
# That is deliberate. The service is self-contained by design — no imports from
# backend/ or frontend/ — so the context is exactly what ships, and the
# .dockerignore beside this file is the one Docker reads. A root context would
# hand the daemon the 15 MB avatar, the .vrma library and 149 MB of outputs
# before it did anything at all.
#
# RUN (development-compatible, matching the laptop defaults):
#     docker run --rm -p 8002:8002 \
#       -v "$PWD/.docker-models:/models" \
#       avatarengine-lecture:dev
#
# RUN (production):
#     docker run --rm -p 8002:8002 \
#       -e LECTURE_ENV=production \
#       -e LECTURE_API_KEY="$LECTURE_API_KEY" \
#       -v lecture-models:/models -v lecture-data:/data \
#       avatarengine-lecture:dev
#
# The key is passed at runtime and never built in. There is no ARG for it and
# no default: a secret baked into a layer is in the image forever, readable by
# anyone who can pull it.

FROM python:3.11-slim-bookworm

# opencv-python links against libGL and glib at import time. These are system
# libraries, not Python packages, so pip cannot supply them and the import
# fails with "libGL.so.1: cannot open shared object file" without them.
#
# (opencv-python-headless would need neither and is the usual server choice,
# but requirements.txt pins opencv-python and changing it is out of scope.)
RUN apt-get update \
    && apt-get install --no-install-recommends -y \
        libgl1 \
        libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Whisper weights live here rather than in the image.
#
# faster-whisper pulls `base` from HuggingFace on first use. Baking it in would
# make the image a third larger and pin a copy of the weights into every layer
# history; mounting /models instead keeps one copy on the host, shared across
# rebuilds and containers, and leaves the model itself untouched. The first run
# against an empty volume downloads ~145 MB.
ENV HF_HOME=/models \
    XDG_CACHE_HOME=/models

# Writable paths, read by lecture/config.py (Phase 1). Both are overridable at
# runtime with LECTURE_OUTPUT_DIR / LECTURE_TMP_DIR; these point at /data so the
# application image itself stays read-only in normal operation.
ENV LECTURE_OUTPUT_DIR=/data/outputs \
    LECTURE_TMP_DIR=/data/tmp

WORKDIR /app

# Dependencies before source, so editing a .py file does not re-resolve and
# re-download ~1 GB of wheels on every rebuild.
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Copied as a package under /app so `lecture.app:app` resolves and the
# `from . import config` relative import in app.py works unchanged — the same
# import path the laptop uses, rather than a container-only variant.
COPY . /app/lecture/

# Non-root. The service writes only to /data and /models, both of which are
# mount points, so nothing in the application tree needs to be writable.
RUN useradd --system --create-home --uid 10001 lecture \
    && mkdir -p /data/outputs /data/tmp /models \
    && chown -R lecture:lecture /data /models /app
USER lecture

EXPOSE 8002

# python rather than curl: the slim image has no curl, and adding one just to
# answer a health probe is a package of attack surface for a one-line check.
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8002/health', timeout=4).status == 200 else 1)"

# One worker, deliberately.
#
# Phase 1 caps concurrent transcriptions at one per process because two Whisper
# models decoding at once is how a small box runs out of memory. A second worker
# would be a second process with its own semaphore and its own loaded model,
# quietly doubling both. Scale by adding containers, not workers.
#
# No --reload: it watches the filesystem and forks a reloader, neither of which
# belongs in an image.
CMD ["python", "-m", "uvicorn", "lecture.app:app", \
     "--host", "0.0.0.0", "--port", "8002", "--workers", "1"]
