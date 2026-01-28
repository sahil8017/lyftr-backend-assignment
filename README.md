# Lyftr AI - Webhook API

A production-style FastAPI service for ingesting WhatsApp-like messages with HMAC signature verification, idempotent processing, and comprehensive observability.

## Features

- **POST /webhook**: Ingest messages with HMAC-SHA256 signature verification
- **GET /messages**: Paginated and filterable message listing
- **GET /stats**: Message analytics with sender statistics
- **GET /metrics**: Prometheus-style metrics endpoint
- **GET /health/live**: Kubernetes liveness probe
- **GET /health/ready**: Kubernetes readiness probe
- Structured JSON logging
- SQLite persistence with idempotent message handling
- 12-factor configuration via environment variables

## Quick Start

### Prerequisites

- Docker and Docker Compose
- (Optional) Python 3.10+ for local development

### Running the Application

```bash
# Set environment variables
export WEBHOOK_SECRET="sahil_secret_key_123"

# Start the application
make up

# Check logs
make logs

# Stop the application
make down
```

The API will be available at http://localhost:8000

### API Documentation

Once running, visit:
- **Interactive API Docs**: http://localhost:8000/docs
- **Alternative Docs**: http://localhost:8000/redoc

## Endpoints

### POST /webhook

Ingest a new message with signature verification.

**Headers:**
- `Content-Type: application/json`
- `X-Signature: <HMAC-SHA256 hex signature>`

**Request Body:**
```json
{
  "message_id": "m1",
  "from": "+919876543210",
  "to": "+14155550100",
  "ts": "2025-01-15T10:00:00Z",
  "text": "Hello World"
}
```

**Signature Computation:**
```bash
# Python method
BODY='{"message_id":"m1","from":"+919876543210","to":"+14155550100","ts":"2025-01-15T10:00:00Z","text":"Hello"}'
SIGNATURE=$(python3 -c "import hmac, hashlib; print(hmac.new(b'sahil_secret_key_123', b'$BODY', hashlib.sha256).hexdigest())")

# Make request
curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIGNATURE" \
  -d "$BODY"
```

**Responses:**
- `200`: Message accepted (new or duplicate)
- `401`: Invalid or missing signature
- `422`: Validation error

### GET /messages

List stored messages with pagination and filtering.

**Query Parameters:**
| Parameter | Type | Default | Description |
|-----------|------|---------|-------------|
| `limit` | int | 50 | Number of messages (1-100) |
| `offset` | int | 0 | Pagination offset |
| `from` | string | - | Filter by sender phone |
| `since` | string | - | Filter by timestamp (ISO-8601) |
| `q` | string | - | Free-text search in message text |

**Example:**
```bash
# Get all messages
curl "http://localhost:8000/messages"

# Get paginated results
curl "http://localhost:8000/messages?limit=10&offset=0"

# Filter by sender
curl "http://localhost:8000/messages?from=%2B919876543210"

# Filter by time
curl "http://localhost:8000/messages?since=2025-01-15T09:00:00Z"

# Search text
curl "http://localhost:8000/messages?q=Hello"
```

**Response:**
```json
{
  "data": [
    {
      "message_id": "m1",
      "from": "+919876543210",
      "to": "+14155550100",
      "ts": "2025-01-15T10:00:00Z",
      "text": "Hello"
    }
  ],
  "total": 1,
  "limit": 50,
  "offset": 0
}
```

### GET /stats

Get message statistics.

**Response:**
```json
{
  "total_messages": 123,
  "senders_count": 10,
  "messages_per_sender": [
    { "from": "+919876543210", "count": 50 },
    { "from": "+911234567890", "count": 30 }
  ],
  "first_message_ts": "2025-01-10T09:00:00Z",
  "last_message_ts": "2025-01-15T10:00:00Z"
}
```

### GET /metrics

Prometheus-style metrics in text format.

**Metrics Exposed:**
- `http_requests_total{path, status}` - HTTP request counter
- `webhook_requests_total{result}` - Webhook processing outcomes
- `request_latency_ms_bucket{le}` - Request latency histogram

### Health Endpoints

```bash
# Liveness probe (always 200 when running)
curl http://localhost:8000/health/live

# Readiness probe (200 when DB ready and WEBHOOK_SECRET set)
curl http://localhost:8000/health/ready
```

## Configuration

All configuration via environment variables (12-factor app):

| Variable | Description | Default |
|----------|-------------|---------|
| `WEBHOOK_SECRET` | Secret for HMAC signature | **Required** |
| `DATABASE_URL` | SQLite database URL | `sqlite:////data/app.db` |
| `LOG_LEVEL` | Logging level (DEBUG/INFO/WARNING/ERROR) | `INFO` |

## Design Decisions

### HMAC Signature Verification

The webhook endpoint uses HMAC-SHA256 for request authentication:

1. The client computes `HMAC-SHA256(secret=WEBHOOK_SECRET, message=raw_body_bytes)`
2. The result is sent as a hex string in the `X-Signature` header
3. The server recomputes the signature and uses constant-time comparison (`hmac.compare_digest`)
4. Invalid signatures return 401 before any database operations

This prevents unauthorized message injection and ensures request integrity.

**Implementation:**
```python
def verify_signature(body_bytes: bytes, x_signature: str) -> bool:
    if not x_signature:
        return False
    expected_sig = hmac.new(
        settings.WEBHOOK_SECRET.encode(),
        body_bytes,
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected_sig, x_signature)
```

### Pagination Contract

The `/messages` endpoint uses offset-based pagination:

- `limit`: Controls page size (1-100, default 50)
- `offset`: Starting position (0-indexed)
- `total`: Always returns full count of matching records (ignoring pagination)

Ordering is deterministic: `ORDER BY ts ASC, message_id ASC`

This ensures consistent results across paginated requests. The dual-key ordering prevents ambiguity when multiple messages share the same timestamp.

### Stats Aggregation

The `/stats` endpoint uses SQL aggregation for efficiency:

- `total_messages`: Simple COUNT(*)
- `senders_count`: COUNT(DISTINCT from_msisdn)
- `messages_per_sender`: Top 10 senders by COUNT, ordered DESC
- `first_message_ts` / `last_message_ts`: MIN/MAX of ts column

All aggregations are computed in-database for performance. For larger datasets, consider adding indexes on `from_msisdn` and `ts` columns.

### Metrics Design

Prometheus-compatible metrics with:

- **Counters**: Monotonically increasing values
  - `http_requests_total{path, status}` - All HTTP requests
  - `webhook_requests_total{result}` - Webhook outcomes (created/duplicate/invalid_signature/validation_error)
- **Histograms**: Request latency distribution
  - `request_latency_ms_bucket{le}` - Buckets at 100ms, 500ms, +Inf
  - `request_latency_ms_count` - Total request count

Labels are kept minimal to prevent cardinality explosion. Manual implementation avoids external dependencies while maintaining Prometheus compatibility.

### Idempotency

Message deduplication is enforced at the database level:

1. `message_id` is the PRIMARY KEY constraint
2. Duplicate inserts raise `sqlite3.IntegrityError`
3. Errors are caught gracefully and return 200 (idempotent behavior)
4. Metrics distinguish between `created` and `duplicate` outcomes
5. Logs include `dup: true/false` field for observability

This approach ensures both data integrity and API idempotency without additional application logic.

## Running Tests

```bash
# Run full test suite
make test

# Run with coverage
pytest tests/ --cov=app --cov-report=html

# Run specific test file
pytest tests/test_webhook.py -v
```

## Logs

Structured JSON logs for easy aggregation:

```json
{
  "ts": "2025-01-15T10:00:00.123Z",
  "level": "INFO",
  "request_id": "abc-123",
  "method": "POST",
  "path": "/webhook",
  "status": 200,
  "latency_ms": 12.5,
  "message_id": "m1",
  "dup": false,
  "result": "created"
}
```

View logs with pretty printing:
```bash
docker compose logs api | jq -R 'fromjson?'
```

## Project Structure

```
├── app/
│   ├── __init__.py
│   ├── main.py          # FastAPI app, routes, middleware
│   ├── models.py        # Pydantic models
│   ├── storage.py       # SQLite operations
│   ├── logging_utils.py # JSON logger
│   └── config.py        # Environment configuration
├── tests/
│   ├── __init__.py
│   ├── test_webhook.py  # Webhook endpoint tests
│   ├── test_messages.py # Pagination and filtering tests
│   └── test_stats.py    # Statistics endpoint tests
├── Dockerfile           # Multi-stage Docker build
├── docker-compose.yml   # Container orchestration
├── Makefile             # Convenience commands
├── requirements.txt     # Python dependencies
└── README.md            # This file
```

## Development

### Local Development

```bash
# Install dependencies
pip install -r requirements.txt

# Set environment variables
export WEBHOOK_SECRET="sahil_secret_key_123"
export DATABASE_URL="sqlite:///./app.db"
export LOG_LEVEL="DEBUG"

# Run with hot reload
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

### Docker Development

```bash
# Build and run
docker compose up --build

# View logs
docker compose logs -f api

# Execute commands in container
docker compose exec api bash

# Stop and cleanup
docker compose down -v
```

## Setup Used

This project was developed with:
- **IDE**: VSCode with Python extension
- **AI Assistance**: Claude AI (Anthropic), ChatGPT, Gemini, and Cursor Composer for code generation, debugging, and improvements
- **Testing**: Manual testing with curl and automated pytest suite

---

**Built for the Lyftr AI Backend Assignment**
