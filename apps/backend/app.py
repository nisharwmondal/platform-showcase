import json
import logging
import os
import time
from fastapi import FastAPI
from prometheus_client import Counter, Histogram, generate_latest
from fastapi.responses import PlainTextResponse
import redis

# Structured JSON logging for OpenSearch / Loki
logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("backend")

app = FastAPI()
redis_client = redis.Redis(host=os.getenv("REDIS_HOST", "redis"), port=6379, decode_responses=True)
APP_VERSION=os.getenv("APP_VERSION", "v2.0.0")

REQUEST_COUNT = Counter("app_requests_total", "Total HTTP requests", ["method", "endpoint"])
REQUEST_LATENCY = Histogram("app_request_latency_seconds", "Request latency", ["endpoint"])

# In-memory store to simulate realistic working set memory (~12% of a 256Mi limit = ~31MB)
MEMORY_BUFFER = []

@app.get("/api/health")
def health():
    return {"status": "healthy"}

@app.get("/api/version")
def version():
    REQUEST_COUNT.labels(method="GET", endpoint("/api/version").inc()
    logger.info(json.dumos({"level": "info", "event": "version_checked", "version": APP_VERSION}))
    return {"service": "backend", "version": APP_VERSION}


@app.get("/api/work")
def do_work(mb: int = 1):
    start = time.time()
    REQUEST_COUNT.labels(method="GET", endpoint="/api/work").inc()
    
    # Allocate ~1MB string chunks up to 35MB to hold steady ~12-14% of a 256Mi pod limit
    if len(MEMORY_BUFFER) < 35:
        MEMORY_BUFFER.append("X" * (mb * 1024 * 1024))
    
    hits = redis_client.incr("work_hits")
    duration = time.time() - start
    REQUEST_LATENCY.labels(endpoint="/api/work").observe(duration)
    
    logger.info(json.dumps({
        "level": "info",
        "event": "work_processed",
        "redis_hits": hits,
        "allocated_mb": len(MEMORY_BUFFER),
        "latency_ms": round(duration * 1000, 2)
    }))
    return {"hits": hits, "allocated_mb": len(MEMORY_BUFFER)}

@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest())

