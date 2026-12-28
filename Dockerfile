# CourseFlow backend
FROM python:3.11-slim

WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    NLTK_DATA=/usr/share/nltk_data \
    PORT=8000

# Dependencies first, so code changes do not reinstall them.
# constraints.txt pins the versions the tests ran against.
COPY pyproject.toml constraints.txt ./
RUN mkdir -p src/courseflow && touch src/courseflow/__init__.py \
    && pip install --no-cache-dir -c constraints.txt . \
    && pip uninstall -y courseflow \
    && python -m nltk.downloader -d "$NLTK_DATA" punkt punkt_tab

COPY . .
# See scripts/start.sh
RUN mkdir -p seed && mv data/chroma seed/chroma

EXPOSE ${PORT}

HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://localhost:{os.environ[\"PORT\"]}/api/v1/livez')"

CMD ["bash", "scripts/start.sh"]
