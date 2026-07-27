# COS engine image. Based on Playwright's official Python image, which ships
# Chromium and all its system libraries — exactly what the scraper needs and
# what plain Python hosts (shared hosting) can't provide.
FROM mcr.microsoft.com/playwright/python:v1.49.0-noble

WORKDIR /app

COPY requirements.txt .
# Install Python deps, then fetch the Chromium build matching this Playwright
# version (the base image bundles the system deps; this pins the browser).
RUN pip install --no-cache-dir -r requirements.txt \
    && python -m playwright install chromium

COPY . .

# Database lives on a mounted disk in hosted setups (see render.yaml).
ENV COS_DATA_DIR=/data
EXPOSE 8321

# run_cos.py binds 0.0.0.0 and reads $PORT automatically when hosted.
CMD ["python", "run_cos.py"]
