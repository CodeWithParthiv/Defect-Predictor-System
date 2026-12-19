FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    HOST=0.0.0.0 \
    PORT=5000

# git: needed for "analyze a Git URL" (2.31+ for GIT_CONFIG_* token passing; bookworm ships 2.39)
RUN apt-get update \
 && apt-get install -y --no-install-recommends git \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt gunicorn==23.0.0

COPY . .
RUN useradd --create-home sdp && mkdir -p instance logs && chown -R sdp:sdp instance logs models
USER sdp

EXPOSE 5000
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s \
  CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/health', timeout=4)"

# SECRET_KEY must be provided at runtime. SEED_DEMO_DATA=1 creates the demo accounts
# (known passwords: demo only, never in production).
# One worker process: analysis jobs run in a thread pool inside it, and a restart marks
# unfinished jobs as failed. Scale with ANALYSIS_WORKERS and --threads, not --workers.
CMD ["sh", "-c", "if [ \"$SEED_DEMO_DATA\" = \"1\" ]; then python scripts/seed.py; fi && exec gunicorn 'run:app' --bind 0.0.0.0:${PORT} --workers 1 --threads 8 --timeout 120"]
