import json
import logging
import os
import time
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from prometheus_client import Counter, Histogram, generate_latest
import redis

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("backend")

app = FastAPI()
redis_client = redis.Redis(host=os.getenv("REDIS_HOST", "redis"), port=6379, decode_responses=True)
APP_VERSION = os.getenv("APP_VERSION", "v2.0.0")

REQUEST_COUNT = Counter("app_requests_total", "Total HTTP requests", ["method", "endpoint"])
REQUEST_LATENCY = Histogram("app_request_latency_seconds", "Request latency", ["endpoint"])

MEMORY_BUFFER = []

@app.get("/api/health")
def health():
    return {"status": "healthy", "version": APP_VERSION}

@app.get("/api/version")
def version():
    REQUEST_COUNT.labels(method="GET", endpoint="/api/version").inc()
    logger.info(json.dumps({"level": "info", "event": "version_checked", "version": APP_VERSION}))
    return {"service": "backend", "version": APP_VERSION}

@app.get("/api/work")
def do_work(mb: int = 1):
    start = time.time()
    REQUEST_COUNT.labels(method="GET", endpoint="/api/work").inc()

    if len(MEMORY_BUFFER) < 38:
        MEMORY_BUFFER.append("X" * (mb * 1024 * 1024))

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
    return PlainTextResponse(generate_latest())

