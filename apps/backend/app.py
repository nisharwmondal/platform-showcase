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
from pydantic import BaseModel
from crypto_kms import EnvelopeKMS


logging.basicConfig(level=logging.INFO, format="%(message)s")
logger = logging.getLogger("backend")

app = FastAPI()
kms=EnvelopeKMS()
class CryptoRequest(BaseModel):
    payload: str
    context: str = "api-payload"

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
                    kek_version VARCHAR(32),
                    encrypted_payload TEXT,
                    processed_at TIMESTAMP DEFAULT NOW()
                );
            """)
            cur.execute("ALTER TABLE mft_settlements ADD COLUMN IF NOT EXISTS kek_version VARCHAR(32);")
            cur.execute("ALTER TABLE mft_settlements ADD COLUMN IF NOT EXISTS encrypted_payload TEXT;")
        conn.commit()
    finally:
        conn.close()

def run_sftp_curl(url_path: str, extra_args: list[str] | None = None) -> str:
    cmd = [
        "curl",
        "-sS",
        "-k",
        "--connect-timeout", "5",
        "--max-time", "30",
        "-u", f"{SFTP_USER}:{SFTP_PASSWORD}",
    ]
    if extra_args:
        cmd.extend(extra_args)
    cmd.append(f"sftp://{SFTP_HOST}{url_path}")

    res = subprocess.run(cmd, text=True, capture_output=True, timeout=35)
    if res.returncode != 0:
        raise RuntimeError(f"SFTP curl failed (rc={res.returncode}): {res.stderr.strip()}")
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

        # 1. List filenames in /inbound/
        raw_listing = run_sftp_curl("/inbound/", ["-l"])
        files = sorted(
            f.strip() for f in raw_listing.splitlines()
            if f.strip() and f.strip() not in (".", "..")
        )

        processed = []
        conn = get_db_conn()

        # 2. Download each file, record in PostgreSQL, and move to /processed/
        for fname in files:
            local_path = os.path.join(tmp_dir, fname)
            run_sftp_curl(f"/inbound/{fname}", ["-o", local_path])

            with open(local_path, "r", encoding="utf-8") as f:
                raw_content=f.read()
                lines = [line.strip() for line in f if line.strip()]
            # Encrypt full settlement batch with per-file DEK wrapped by Master KEK
            encrypted_envelope = kms.encrypt_payload(raw_content, context_aad=f"mft:{fname}")

            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO mft_settlements (filename, record_count, status) VALUES (%s, %s, %s)",
                    (fname, len(lines), "PROCESSED"),
                )

            # Write encrypted envelope to /processed/<fname>.enc and remove plaintext from /inbound/
            enc_local_path = f"{local_path}.enc"
            with open(enc_local_path, "w", encoding="utf-8") as ef:
                ef.write(encrypted_envelope)
            run_sftp_curl(f"/processed/{fname}.enc", ["-T", enc_local_path])
            run_sftp_curl("/", ["-Q", f"-rm /inbound/{fname}"])

            processed.append({"file": fname, 
                              "records": len(lines),
                              "kek_version": kms.kek_version,
                              "encrypted": True,
                              })
            logger.info(json.dumps({
                "level": "info",
                "event": "mft_file_processed",
                "filename": fname,
                "records": len(lines),
            }))

        conn.commit()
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

@app.post("/api/crypto/encrypt")
def encrypt_item(req: CryptoRequest):
    envelope=kms.encrypt_payload(req.payload, context_aad=req.context)
    return {"kek_version": kms.kek_version, "envelope": json.loads(envelope)}

@app.post("/api/cryto/decrypt")
def decrypt_item(req: CryptoRequest):
    try:
        plaintext = kms.decrypt_payload(req.payload, context_aad = req.context)
        return {"plaintext": plaintext}
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Decryption or GCM integrity check failed: {repr(e)}")

@app.get("/api/mft/settlements/{settlement_id}")
def get_decrypted_settlement(settlement_id: int):
    conn = get_db_conn()
    try:
        with conn.cursor() as cur:
            cur.execute(
                    "SELECT filename, record_count, status, kek_version, encrypted_payload FROM mft_settlements WHERE id = %s", (settlement_id,), )
            row = cur.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Settlement record not found")
            fname, count, status, kek_ver, enc_payload = row
            decrypted_lines = kms.decrypt_payload(enc_payload, context_aad=f"mft:{fname}").splitlines()
            return {
                    "id": settlement_id,
                    "filename": fname,
                    "record_count": count,
                    "status": status,
                    "kek_version": kek_ver,
                    "decrypted_records": decrypted_lines,
                    }
    finally:
        conn.close()
