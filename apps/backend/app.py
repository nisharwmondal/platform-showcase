import json
import logging
import os
import socket
import time
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
import paramiko
from prometheus_client import Counter, Histogram, generate_latest
import psycopg2
import redis

logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("backend")

app = FastAPI()

REDIS_HOST = os.getenv("REDIS_HOST", "redis")
POSTGRES_HOST = os.getenv("POSTGRES_HOST", "postgres")
POSTGRES_DB = os.getenv("POSTGRES_DB", "transactions")
POSTGRES_USER = os.getenv("POSTGRES_USER", "app")
POSTGRES_PASSWORD = os.getenv("POSTGRES_PASSWORD", "securepass2026")
SFTP_HOST = os.getenv("SFTP_HOST", "sftp-mft")
SFTP_USER = os.getenv("SFTP_USER", "mftuser")
SFTP_PASSWORD = os.getenv("SFTP_PASSWORD", "mftpass2026")
APP_VERSION = os.getenv("APP_VERSION", "v4.0.0")

redis_client = redis.Redis(host=REDIS_HOST, port=6379, decode_responses=True)

REQUEST_COUNT = Counter("app_requests_total", "Total HTTP requests", ["method", "endpoint"])
REQUEST_LATENCY = Histogram("app_request_latency_seconds", "Request latency", ["endpoint"])

MEMORY_BUFFER = []


def purge_expired():
    now = time.time()
    MEMORY_BUFFER[:] = [item for item in MEMORY_BUFFER if item[0] > now]


def get_db_conn():
    return psycopg2.connect(
        host=POSTGRES_HOST,
        database=POSTGRES_DB,
        user=POSTGRES_USER,
        password=POSTGRES_PASSWORD,
        connect_timeout=5,
    )


def init_db():
    conn = get_db_conn()
    try:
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
    finally:
        conn.close()


@app.get("/api/health")
def health():
    purge_expired()
    return {"status": "healthy", "version": APP_VERSION}


@app.get("/api/version")
def version():
    purge_expired()
    REQUEST_COUNT.labels(method="GET", endpoint="/api/version").inc()
    logger.info(json.dumps({"level": "info", "event": "version_checked", "version": APP_VERSION}))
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
        "latency_ms": round(duration * 1000, 2),
    }))
    return {"version": APP_VERSION, "hits": hits, "allocated_mb": len(MEMORY_BUFFER)}


@app.post("/api/mft/ingest")
def ingest_mft_batch():
    REQUEST_COUNT.labels(method="POST", endpoint="/api/mft/ingest").inc()
    transport = None
    sftp = None
    conn = None
    try:
        init_db()

        sock = socket.create_connection((SFTP_HOST, 22), timeout=5)
        transport = paramiko.Transport(sock)
        transport.banner_timeout = 5
        transport.auth_timeout = 5
        transport.connect(username=SFTP_USER, password=SFTP_PASSWORD)


        chan=transport.open_session(timeout=5)
        chan.settimeout(5.0)
        chan.invoke_subsystem("sftp")
        sftp=paramiko.SFTPClient(chan)
        logger.info(json.dumps({"level": "info", "event": "sftp_channel_opened"}))

        sftp = paramiko.SFTPClient.from_transport(transport)
        sftp.get_channel().settimeout(5.0)
        logger.info(json.dumps({"level": "info", "event": "sftp_channel_opened"}))

        files = sftp.listdir("/inbound")
        logger.info(json.dumps({"level": "info", "event": "sftp_listed", "files": files}))

        processed = []
        conn = get_db_conn()

        for fname in files:
            remote_in = f"/inbound/{fname}"
            with sftp.open(remote_in, "r") as f:
                lines = [line.strip() for line in f.readlines() if line.strip()]

            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mft_settlements (filename, record_count, status) VALUES (%s, %s, %s)",
                    (fname, len(lines), "PROCESSED"),
                )

            sftp.rename(remote_in, f"/processed/{fname}")
            processed.append({"file": fname, "records": len(lines)})
            logger.info(json.dumps({
                "level": "info",
                "event": "mft_file_processed",
                "filename": fname,
                "records": len(lines),
            }))

        conn.commit()
        return {"version": APP_VERSION, "processed_batches": processed}

    except Exception as e:
        logger.error(json.dumps({"level": "error", "event": "mft_ingest_failed", "error": str(e)}))
        raise HTTPException(status_code=500, detail=f"MFT Ingest Error: {str(e)}")
    finally:
        if conn:
            conn.close()
        if sftp:
            sftp.close()
        if transport:
            transport.close()


@app.get("/metrics")
def metrics():
    purge_expired()
    return PlainTextResponse(generate_latest())
