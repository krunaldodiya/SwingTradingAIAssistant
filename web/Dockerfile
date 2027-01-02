FROM node:24-alpine AS frontend-builder
WORKDIR /frontend
COPY web/frontend/package.json web/frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY web/frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    TMPDIR=/tmp \
    SWING_WEB_LOCAL_BACKTEST_ENGINE_ROOT=/app/engine
WORKDIR /app
RUN groupadd --system swing \
    && useradd --system --gid swing --create-home --home-dir /home/swing swing
COPY web/requirements.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
COPY web/manage.py ./
COPY web/swing_web ./swing_web
COPY web/research_browser ./research_browser
COPY web/fixtures ./fixtures
COPY web/docker/entrypoint.sh /app/docker/entrypoint.sh
COPY --from=frontend-builder /frontend/dist ./staticfiles
COPY src/swing_trading_ai_assistant /app/engine/src/swing_trading_ai_assistant
COPY research/rotation_challenger/*.py /app/engine/research/rotation_challenger/
COPY scripts/replay_shared.py /app/engine/scripts/replay_shared.py
COPY research/comparisons.jsonl /app/engine/research/comparisons.jsonl
COPY research/rotation_challenger/historical_membership_notices.csv /app/engine/research/rotation_challenger/historical_membership_notices.csv
COPY research/rotation_challenger/nifty500_legacy_timestamp_calendar_audit.json /app/engine/research/rotation_challenger/nifty500_legacy_timestamp_calendar_audit.json
COPY research/rotation_challenger/universe_sources.json /app/engine/research/rotation_challenger/universe_sources.json
COPY research/rotation_challenger/historical_quote_announced_exit.json /app/engine/research/rotation_challenger/historical_quote_announced_exit.json
COPY research/rotation_challenger/historical_quote_recovery.json /app/engine/research/rotation_challenger/historical_quote_recovery.json
COPY research/rotation_challenger/membership_quote_coverage.csv /app/engine/research/rotation_challenger/membership_quote_coverage.csv
COPY research/rotation_challenger/membership_sensitivity.json /app/engine/research/rotation_challenger/membership_sensitivity.json
COPY research/rotation_challenger/nifty500_buffered_cost_audit.json /app/engine/research/rotation_challenger/nifty500_buffered_cost_audit.json
COPY research/rotation_challenger/nifty500_retained_roster_bar_recovery.json /app/engine/research/rotation_challenger/nifty500_retained_roster_bar_recovery.json
COPY research/rotation_challenger/nifty500_membership_successor_replay.json /app/engine/research/rotation_challenger/nifty500_membership_successor_replay.json
COPY research/rotation_challenger/delivery_abbreviated_actions_v1.json /app/engine/research/rotation_challenger/delivery_abbreviated_actions_v1.json
COPY research/rotation_challenger/delivery_april_replay_v1.json /app/engine/research/rotation_challenger/delivery_april_replay_v1.json
RUN chmod 755 /app/docker/entrypoint.sh \
    && mkdir -p /cache/local-engine \
    && chown -R swing:swing /app /cache/local-engine \
    && chmod 700 /cache/local-engine
USER swing
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=5s --start-period=15s --retries=6 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/login', timeout=3).read()"
ENTRYPOINT ["sh", "/app/docker/entrypoint.sh"]
