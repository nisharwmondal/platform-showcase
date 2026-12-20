import glob
import json
import logging
import os
import shutil
import subprocess
import tempfile
import time
from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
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


def run_sftp_batch(batch_commands: str) -> str:
    ssh_wrapper = "/tmp/sftp_ssh_wrapper.sh"
    with open(ssh_wrapper, "w", encoding="utf-8") as f:
        f.write(
            '#!/bin/sh\n'
            'args=""\n'
            'for a in "$@"; do\n'
            '  [ "$a" = "-oBatchMode=yes" ] && continue\n'
            '  args="$args \\"$a\\""\n'
            'done\n'
            'eval exec sshpass -e ssh -oBatchMode=no $args\n'
        )
    os.chmod(ssh_wrapper, 0o700)

    sftp_env = os.environ.copy()
    sftp_env["SSHPASS"] = SFTP_PASSWORD

    res = subprocess.run(
        [
            "sftp",
            "-S", ssh_wrapper,
            "-b", "-",
            "-o", "StrictHostKeyChecking=no",
            "-o", "UserKnownHostsFile=/dev/null",
            "-o", "ConnectTimeout=5",
            f"{SFTP_USER}@{SFTP_HOST}",
        ],
        input=batch_commands,
        env=sftp_env,
        text=True,
        capture_output=True,
        timeout=15,
    )
    if res.returncode != 0:
        raise RuntimeError(f"SFTP batch failed (rc={res.returncode}): {res.stderr.strip()}")
    return res.stdout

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
    conn = None
    tmp_dir = tempfile.mkdtemp()
    try:
        init_db()

        # 1. Download all files from inbound/ into local tmp_dir
        try:
            run_sftp_batch(f"lcd {tmp_dir}\nmget inbound/*\nbye\n")
        except RuntimeError as e:
            if "not found" not in str(e).lower():
                raise

        downloaded_files = sorted(f for f in glob.glob(f"{tmp_dir}/*") if os.path.isfile(f))
        processed = []
        move_commands = []
        conn = get_db_conn()

        # 2. Parse downloaded files and record in PostgreSQL
        for filepath in downloaded_files:
            fname = os.path.basename(filepath)
            with open(filepath, "r", encoding="utf-8") as f:
                lines = [line.strip() for line in f if line.strip()]

            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mft_settlements (filename, record_count, status) VALUES (%s, %s, %s)",
                    (fname, len(lines), "PROCESSED"),
                )

            move_commands.append(f"rename inbound/{fname} processed/{fname}")
            processed.append({"file": fname, "records": len(lines)})
            logger.info(json.dumps({
                "level": "info",
                "event": "mft_file_processed",
                "filename": fname,
                "records": len(lines),
            }))

        conn.commit()

        # 3. Archive processed files on the SFTP server
        if move_commands:
            run_sftp_batch("\n".join(move_commands) + "\nbye\n")

        return {"version": APP_VERSION, "processed_batches": processed}

    except Exception as e:
        if conn:
            conn.rollback()
        logger.error(json.dumps({
            "level": "error",
            "event": "mft_ingest_failed",
            "error": repr(e),
        }))
        raise HTTPException(status_code=500, detail=repr(e))
    finally:
        if conn:
            conn.close()
        shutil.rmtree(tmp_dir, ignore_errors=True)


@app.get("/metrics")
def metrics():
    purge_expired()
    return PlainTextResponse(generate_latest())

