# app/main.py
import hmac
import hashlib
import json
import time
import uuid
import logging
from collections import Counter
from fastapi import FastAPI, Header, Request, HTTPException, Query
from fastapi.responses import JSONResponse, PlainTextResponse
from contextlib import asynccontextmanager
from pydantic import ValidationError

from app.config import settings
from app.logging_utils import setup_logging
from app.storage import init_db, insert_message, list_messages, get_stats
from app.models import WebhookPayload

# --- Setup Logging ---
setup_logging()
logger = logging.getLogger(__name__)

# --- In-Memory Metrics Store ---
# We use simple counters to avoid external dependencies like prometheus_client
metrics_store = {
    "http_requests_total": Counter(),
    "webhook_requests_total": Counter(),
    "request_latency_ms_bucket": Counter()
}

@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Server starting up...")
    init_db()
    yield
    logger.info("Server shutting down...")

app = FastAPI(title="Lyftr AI Webhook Service", lifespan=lifespan)

# --- MIDDLEWARE: Logging & Metrics ---
@app.middleware("http")
async def observability_middleware(request: Request, call_next):
    # 1. Start Timer
    start_time = time.time()
    
    # 2. Generate or extract Request ID
    req_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    
    # Store request_id in request state for access in route handlers
    request.state.request_id = req_id
    
    # 3. Process Request
    status_code = 500
    try:
        response = await call_next(request)
        status_code = response.status_code
    except HTTPException as e:
        status_code = e.status_code
        raise
    except Exception as e:
        status_code = 500
        logger.error(f"Unhandled exception: {str(e)}", extra={
            "request_id": req_id,
            "method": request.method,
            "path": request.url.path
        })
        raise
    finally:
        # 4. Calculate Latency
        process_time_ms = (time.time() - start_time) * 1000
        
        # 5. Update Metrics (http_requests_total)
        path = request.url.path
        metrics_store["http_requests_total"][(path, str(status_code))] += 1
        
        # Update latency buckets (100ms, 500ms, +Inf)
        if process_time_ms <= 100:
            metrics_store["request_latency_ms_bucket"][("100",)] += 1
        if process_time_ms <= 500:
            metrics_store["request_latency_ms_bucket"][("500",)] += 1
        metrics_store["request_latency_ms_bucket"][("+Inf",)] += 1
        
        # 6. Structured Log (Required for all requests)
        # Note: webhook endpoint will add its own detailed log with message_id, dup, result
        # This is the general access log for all other endpoints
        if path not in ["/webhook"]:
            log_payload = {
                "method": request.method,
                "path": path,
                "status": status_code,
                "latency_ms": round(process_time_ms, 2),
                "request_id": req_id
            }
            logger.info("HTTP Request", extra=log_payload)

    return response

# --- Helper: Verify HMAC Signature ---
def verify_signature(body_bytes: bytes, x_signature: str) -> bool:
    """
    Verify HMAC-SHA256 signature of request body.
    Returns True if signature is valid, False otherwise.
    """
    if not x_signature:
        return False
    expected_sig = hmac.new(
        settings.WEBHOOK_SECRET.encode(),
        body_bytes,
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected_sig, x_signature)

# --- Routes ---

@app.get("/")
def root():
    """Root endpoint - basic service info."""
    return {"status": "ok", "service": "Lyftr AI Webhook"}

@app.get("/health/live")
def health_live():
    """
    Liveness probe - returns 200 if the app is running.
    Used by container orchestrators to determine if container should be restarted.
    """
    return {"status": "ok"}

@app.get("/health/ready")
def health_ready():
    """
    Readiness probe - returns 200 only if:
    - Database is reachable and schema is applied
    - WEBHOOK_SECRET is set
    
    Returns 503 if not ready.
    """
    try:
        # Check WEBHOOK_SECRET is set (already validated in config.py at startup)
        if not settings.WEBHOOK_SECRET:
            raise HTTPException(status_code=503, detail="WEBHOOK_SECRET not configured")
        
        # Check DB connection
        from app.storage import get_db
        with get_db() as conn:
            conn.execute("SELECT 1")
        return {"status": "ready"}
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Service not ready: {str(e)}")

@app.get("/metrics")
def get_metrics():
    """
    Prometheus-style metrics endpoint.
    Returns text-based exposition format with:
    - http_requests_total: Counter for all HTTP requests
    - webhook_requests_total: Counter for webhook processing outcomes
    - request_latency_ms_bucket: Histogram buckets for request latency
    """
    lines = []
    
    # HTTP Requests Counter
    lines.append("# HELP http_requests_total Total HTTP requests")
    lines.append("# TYPE http_requests_total counter")
    for (path, status), count in sorted(metrics_store["http_requests_total"].items()):
        lines.append(f'http_requests_total{{path="{path}",status="{status}"}} {count}')
    
    # Webhook Outcomes Counter
    lines.append("# HELP webhook_requests_total Webhook processing outcomes")
    lines.append("# TYPE webhook_requests_total counter")
    for (result,), count in sorted(metrics_store["webhook_requests_total"].items()):
        lines.append(f'webhook_requests_total{{result="{result}"}} {count}')
    
    # Request Latency Histogram
    lines.append("# HELP request_latency_ms_bucket Request latency in milliseconds")
    lines.append("# TYPE request_latency_ms_bucket histogram")
    total_requests = 0
    for (le,), count in sorted(metrics_store["request_latency_ms_bucket"].items()):
        lines.append(f'request_latency_ms_bucket{{le="{le}"}} {count}')
        if le == "+Inf":
            total_requests = count
    lines.append(f'request_latency_ms_count {total_requests}')

    return PlainTextResponse("\n".join(lines) + "\n")

@app.get("/messages")
def get_messages_route(
    limit: int = Query(50, ge=1, le=100, description="Number of messages to return (1-100)"),
    offset: int = Query(0, ge=0, description="Number of messages to skip"),
    from_param: str = Query(None, alias="from", description="Filter by sender phone number"),
    since: str = Query(None, description="Filter by timestamp (ISO-8601 UTC)"),
    q: str = Query(None, description="Search in message text (case-insensitive)")
):
    """
    List stored messages with pagination and filtering.
    
    Query Parameters:
    - limit: Number of results (default: 50, min: 1, max: 100)
    - offset: Pagination offset (default: 0)
    - from: Filter by exact sender phone number
    - since: Filter by messages >= this timestamp (ISO-8601)
    - q: Free-text search in message text (case-insensitive substring)
    
    Response includes:
    - data: Array of message objects
    - total: Total count matching filters (ignoring limit/offset)
    - limit: Echo back limit parameter
    - offset: Echo back offset parameter
    
    Messages are ordered by: ts ASC, message_id ASC
    """
    messages, total = list_messages(
        limit=limit,
        offset=offset,
        filter_from=from_param,
        filter_since=since,
        filter_q=q
    )
    return {
        "data": messages,
        "limit": limit,
        "offset": offset,
        "total": total
    }

@app.get("/stats")
def get_stats_route():
    """
    Provide simple message-level analytics.
    
    Returns:
    - total_messages: Total number of messages stored
    - senders_count: Number of unique senders
    - messages_per_sender: Top 10 senders by message count (sorted desc)
    - first_message_ts: Timestamp of earliest message (null if no messages)
    - last_message_ts: Timestamp of latest message (null if no messages)
    """
    return get_stats()

@app.post("/webhook")
async def receive_webhook(
    request: Request,
    x_signature: str = Header(None, alias="X-Signature")
):
    """
    Ingest inbound WhatsApp-like messages with HMAC signature verification.
    
    Requirements:
    - X-Signature header must contain valid HMAC-SHA256 of raw request body
    - Payload must be valid JSON matching WebhookPayload schema
    - message_id must be unique (idempotent - duplicate IDs return 200 without re-inserting)
    
    Returns:
    - 200: {"status": "ok"} on success or duplicate
    - 401: {"detail": "invalid signature"} if signature missing/invalid
    - 422: Validation error if payload schema is invalid
    """
    # Get request ID from middleware
    req_id = getattr(request.state, 'request_id', '-')
    
    # Read raw body bytes (needed for signature verification)
    body_bytes = await request.body()
    
    # Calculate latency for webhook-specific logging
    start_time = time.time()
    
    # Validate Signature
    if not verify_signature(body_bytes, x_signature):
        metrics_store["webhook_requests_total"][("invalid_signature",)] += 1
        latency_ms = round((time.time() - start_time) * 1000, 2)
        logger.error("Invalid signature attempt", extra={
            "method": "POST",
            "path": "/webhook",
            "status": 401,
            "latency_ms": latency_ms,
            "request_id": req_id,
            "result": "invalid_signature",
            "dup": False
        })
        return JSONResponse(status_code=401, content={"detail": "invalid signature"})

    # Parse JSON and Validate Schema
    try:
        json_data = json.loads(body_bytes)
        payload = WebhookPayload(**json_data)
    except json.JSONDecodeError as e:
        metrics_store["webhook_requests_total"][("validation_error",)] += 1
        latency_ms = round((time.time() - start_time) * 1000, 2)
        logger.error(f"JSON decode error: {str(e)}", extra={
            "method": "POST",
            "path": "/webhook",
            "status": 422,
            "latency_ms": latency_ms,
            "request_id": req_id,
            "result": "validation_error"
        })
        raise HTTPException(status_code=422, detail="Invalid JSON")
    except ValidationError as e:
        metrics_store["webhook_requests_total"][("validation_error",)] += 1
        latency_ms = round((time.time() - start_time) * 1000, 2)
        logger.error(f"Validation error: {str(e)}", extra={
            "method": "POST",
            "path": "/webhook",
            "status": 422,
            "latency_ms": latency_ms,
            "request_id": req_id,
            "result": "validation_error"
        })
        raise HTTPException(status_code=422, detail=str(e))

    # Insert into Database (idempotent)
    data_dict = payload.model_dump()
    result = insert_message(data_dict)  # returns "created" or "duplicate"
    
    # Update Metrics
    metrics_store["webhook_requests_total"][(result,)] += 1
    
    # Calculate final latency
    latency_ms = round((time.time() - start_time) * 1000, 2)
    
    # Log Success/Duplicate with all required fields
    is_dup = (result == "duplicate")
    logger.info("Webhook processed", extra={
        "method": "POST",
        "path": "/webhook",
        "status": 200,
        "latency_ms": latency_ms,
        "request_id": req_id,
        "message_id": payload.message_id,
        "dup": is_dup,
        "result": result
    })

    return {"status": "ok"}