# Podcast Generator (ScriptCraft v3) — container/cloud build
# Headless variant: NO DaVinci Resolve, NO local Whisper, NO local-disk
# video/audio saves. Designed for Azure Container Apps. Agents run on the
# hosted Microsoft Agent Framework agents in Foundry, through the app's
# managed identity.

FROM python:3.12-slim

ARG BUILD_VERSION=v3-container
ENV APP_VERSION=${BUILD_VERSION}

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8080 \
    PYTHONPATH=/app

WORKDIR /app

# Minimal system deps (Pillow needs a few libs; curl for healthcheck; ffmpeg to mute Grok B-roll)
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        curl \
        ffmpeg \
        libjpeg62-turbo \
        zlib1g \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

# App source
# explainer_video.py: the explainer pipeline web_gui imports (plan, build and
# preview work here; rendering needs Chrome, which the image does not ship).
# Every explainer_*.py module: explainer_video imports the others (imagery,
# articles, brands, styles, scenes, scenes3d); copying only explainer_video.py
# crashed the 2026-11-29 image at boot.
COPY container_app.py web_gui.py script_media_cloud.py explainer_*.py run_progress.py run_timings_seed.json ./
# Series playlist and best-video ids for the end card and Watch Next links.
COPY channel_series.json ./
COPY templates/ ./templates/
COPY static/ ./static/
COPY console_ui/ ./console_ui/
COPY linedrive_azure/ ./linedrive_azure/
COPY tools/ ./tools/
# The golden reference script that both Pro writers embed.
COPY agent_instructions/ ./agent_instructions/

# Non-root
RUN useradd --create-home --shell /bin/bash scriptcraft \
    && mkdir -p /tmp/scriptcraft_output \
    && chown -R scriptcraft:scriptcraft /app /tmp/scriptcraft_output
USER scriptcraft

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8080/healthz || exit 1

# SINGLE worker (many threads) — progress/SSE job state lives in an in-process
# dict (progress_streams), so all requests for a session MUST hit the same
# process. Multiple workers/replicas caused /progress/<id> to 404 intermittently
# ("connection error" during script processing). Threads give I/O concurrency
# for the agent/API calls without splitting in-memory state. Pair with
# minReplicas=maxReplicas=1 on the Container App.
CMD ["gunicorn", "--bind", "0.0.0.0:8080", \
     "--workers", "1", "--threads", "8", \
     "--timeout", "600", "--graceful-timeout", "30", \
     "--access-logfile", "-", "--error-logfile", "-", \
     "container_app:app"]
