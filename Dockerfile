# One image: the built web app, the generated synthetic data and the API on one origin. The database is Postgres
# (DATABASE_URL); the first start loads it when its schema is empty.
FROM node:22-slim AS web
WORKDIR /web
COPY app-web/package.json app-web/package-lock.json ./
RUN npm ci
COPY app-web/ ./
# Portraits and pictures used only by the offline sample mode are not served.
RUN npm run build && rm -f dist/demo/abdul.webp dist/demo/abdullah.webp dist/demo/ali.webp dist/demo/george.webp \
    dist/demo/support.jpg dist/demo/record.jpg

FROM python:3.12-slim
# ffmpeg turns the phone's recording (Safari mp4/aac, Android webm) into the FLAC that is sent to Google.
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY pyproject.toml uv.lock ./
# mlx-whisper is marked macOS-only, so no local model or its dependencies enter the image.
RUN pip install --no-cache-dir uv && uv export --frozen --no-dev --no-emit-project -o /tmp/requirements.txt \
    && pip install --no-cache-dir -r /tmp/requirements.txt && pip uninstall -y uv
COPY app/ app/
COPY scripts/ scripts/
COPY seed/ seed/
COPY --from=web /web/dist app-web/dist
RUN python scripts/generate_data.py && useradd -r app
USER app
ENV HOSTED=1 PYTHONUNBUFFERED=1 PORT=10000
# No access log: the private link carries the code in its query string.
CMD ["sh", "-c", "python scripts/load_data.py --postgres --if-missing && exec uvicorn app.server:app --host 0.0.0.0 --port ${PORT} --no-access-log"]
