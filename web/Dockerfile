FROM node:24-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TMPDIR=/tmp
WORKDIR /app
RUN groupadd --system swing \
    && useradd --system --gid swing --create-home --home-dir /home/swing swing
COPY requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY manage.py ./
COPY swing_web ./swing_web
COPY research_browser ./research_browser
COPY fixtures ./fixtures
COPY docker/entrypoint.sh /app/docker/entrypoint.sh
COPY --from=frontend-builder /frontend/dist ./staticfiles
RUN chmod 755 /app/docker/entrypoint.sh && chown -R swing:swing /app
USER swing
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=6 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/login', timeout=3).read()"
ENTRYPOINT ["sh", "/app/docker/entrypoint.sh"]
