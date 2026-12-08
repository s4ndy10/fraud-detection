FROM python:3.12-slim AS builder
WORKDIR /build
COPY requirements.txt .
RUN pip wheel --timeout 120 --retries 5 --no-cache-dir --wheel-dir /wheels -r requirements.txt

FROM python:3.12-slim AS runtime
LABEL org.opencontainers.image.title="ShieldPay local fraud detection prototype"
LABEL org.opencontainers.image.version="0.1.0"
WORKDIR /app
COPY --from=builder /wheels /wheels
COPY requirements.txt .
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.txt \
    && rm -rf /wheels \
    && useradd --uid 1000 --create-home shieldpay \
    && mkdir /data && chown 1000:1000 /data
COPY backend ./backend
COPY services ./services
COPY frontend ./frontend
COPY samples ./samples
ENV FRAUD_DB_PATH=/data/fraud.db
USER 1000
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
