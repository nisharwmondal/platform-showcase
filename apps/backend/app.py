import json
import logging
import os
import time
import psycopg2
import paramiko
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from prometheus_client import Counter, Histogram, generate_latest
import redis

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("backend")

def init_db():
    conn = psycopg2.connect(
        host="postgres", database="transactions", user="app", password="securepass2026"
    )
    with conn.cursor() as cur:
        cur.execute("""
            CREATE TABLE IF NOT EXISTS mft_settlements (
                id SERIAL PRIMARY KEY,
                filename VARCHAR(128),
                record_count INT,
                status VARCHAR(32),
                processed_at TIMESTAMP DEFAULT NOW()
            );
        """)
    conn.commit()
    conn.close()

app = FastAPI()
redis_client = redis.Redis(host=os.getenv("REDIS_HOST", "redis"), port=6379, decode_responses=True)
APP_VERSION = os.getenv("APP_VERSION", "v3.1.0")

REQUEST_COUNT = Counter("app_requests_total", "Total HTTP requests", ["method", "endpoint"])
REQUEST_LATENCY = Histogram("app_request_latency_seconds", "Request latency", ["endpoint"])

# Store (expiry_timestamp, payload) so idle RAM is purged after 60s
MEMORY_BUFFER = []

def purge_expired():
    now = time.time()
    MEMORY_BUFFER[:] = [item for item in MEMORY_BUFFER if item[0] > now]

@app.get("/api/health")
def health():
    purge_expired()
    return {"status": "healthy", "version": APP_VERSION}

@app.get("/api/version")
def version():
    purge_expired()
    REQUEST_COUNT.labels(method="GET", endpoint="/api/version").inc()
    return {"service": "backend", "version": APP_VERSION}

@app.get("/api/work")
def do_work(mb: int = 1):
    start = time.time()
    purge_expired()
    REQUEST_COUNT.labels(method="GET", endpoint="/api/work").inc()

    if len(MEMORY_BUFFER) < 38:
        MEMORY_BUFFER.append((time.time() + 60, "X" * (mb * 1024 * 1024)))

    hits = redis_client.incr("work_hits")
    duration = time.time() - start
    REQUEST_LATENCY.labels(endpoint="/api/work").observe(duration)

    logger.info(json.dumps({
        "level": "info",
        "event": "work_processed",
        "version": APP_VERSION,
        "redis_hits": hits,
        "allocated_mb": len(MEMORY_BUFFER),
        "latency_ms": round(duration * 1000, 2)
    }))
    return {"version": APP_VERSION, "hits": hits, "allocated_mb": len(MEMORY_BUFFER)}

@app.get("/metrics")
def metrics():
    purge_expired()
    return PlainTextResponse(generate_latest())


@app.post("/api/mft/ingest")
def ingest_mft_batch():
    init_db()
    transport = paramiko.Transport(("sftp-mft", 22), timeout=5)
    transport=paramiko.Transport(sock)
    transport.banner_timeout = 5
    transport.auth_timeout=5
    transport.connect(username="mftuser", password="mftpass2026")
    sftp = paramiko.SFTPClient.from_transport(transport)
    sftp.get_channel().settimeout(5.0)

    files = sftp.listdir("/inbound")
    processed = []
    conn = psycopg2.connect(
        host="postgres", database="transactions", user="app", password="securepass2026"
    )

    for fname in files:
        remote_in = f"/inbound/{fname}"
        with sftp.open(remote_in, "r") as f:
            lines = [line.strip() for line in f.readlines() if line.strip()]
        with conn.cursor() as cur:
            cur.execute(
                "INSERT INTO mft_settlements (filename, record_count, status) VALUES (%s, %s, %s)",
                (fname, len(lines), "PROCESSED")
            )
        sftp.rename(remote_in, f"/processed/{fname}")
        processed.append({"file": fname, "records": len(lines)})

    conn.commit()
    conn.close()
    sftp.close()
    transport.close()
    return {"processed_batches": processed}


