# tests/test_webhook.py
import hmac
import hashlib
import json
import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.config import settings

client = TestClient(app)

def compute_signature(payload_dict: dict) -> str:
    """
    Compute HMAC-SHA256 signature for a payload.
    
    Important: We serialize to JSON first, then sign the exact bytes
    to match what FastAPI will receive in the request body.
    """
    payload_json = json.dumps(payload_dict, separators=(',', ':'), sort_keys=False)
    signature = hmac.new(
        settings.WEBHOOK_SECRET.encode(),
        payload_json.encode(),
        hashlib.sha256
    ).hexdigest()
    return signature, payload_json

def test_health_endpoints():
    """Test that health check endpoints are working."""
    # Liveness probe
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    
    # Readiness probe
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert "status" in response.json()

def test_root_endpoint():
    """Test the root endpoint returns service info."""
    response = client.get("/")
    assert response.status_code == 200
    assert "status" in response.json()
    assert response.json()["status"] == "ok"

def test_webhook_invalid_signature():
    """Test that webhook rejects invalid signatures with 401."""
    payload = {
        "message_id": "test_invalid",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-27T10:00:00Z",
        "text": "Invalid signature test"
    }
    
    # Send with intentionally wrong signature
    response = client.post(
        "/webhook",
        json=payload,
        headers={"X-Signature": "invalid_signature_deadbeef"}
    )
    
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid signature"

def test_webhook_missing_signature():
    """Test that webhook rejects requests without signature header."""
    payload = {
        "message_id": "test_missing_sig",
        "from": "+919876543210",
        "to": "+14155550100",
        "ts": "2025-01-27T10:00:00Z",
        "text": "Missing signature test"
    }
    
    response = client.post("/webhook", json=payload)
    
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid signature"

def test_webhook_valid_signature():
    """Test that webhook accepts valid signatures and inserts message."""
    payload = {
        "message_id": "test_valid_001",
        "from": "+919999999999",
        "to": "+15555555555",
        "ts": "2025-01-27T10:00:00Z",
        "text": "Valid signature test"
    }
    
    # Compute valid signature
    signature, payload_json = compute_signature(payload)
    
    # Send with correct signature using raw content
    response = client.post(
        "/webhook",
        content=payload_json,
        headers={
            "X-Signature": signature,
            "Content-Type": "application/json"
        }
    )
    
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

def test_webhook_idempotency():
    """Test that duplicate message_ids are handled correctly (idempotent)."""
    payload = {
        "message_id": "test_duplicate_001",
        "from": "+918888888888",
        "to": "+15555555555",
        "ts": "2025-01-27T10:00:00Z",
        "text": "Idempotency test"
    }
    
    signature, payload_json = compute_signature(payload)
    
    # First request - should create
    response1 = client.post(
        "/webhook",
        content=payload_json,
        headers={
            "X-Signature": signature,
            "Content-Type": "application/json"
        }
    )
    
    assert response1.status_code == 200
    assert response1.json() == {"status": "ok"}
    
    # Second request with same message_id - should still return 200 (idempotent)
    response2 = client.post(
        "/webhook",
        content=payload_json,
        headers={
            "X-Signature": signature,
            "Content-Type": "application/json"
        }
    )
    
    assert response2.status_code == 200
    assert response2.json() == {"status": "ok"}

def test_webhook_invalid_json():
    """Test that invalid JSON returns 422."""
    invalid_json = "{invalid json"
    signature = hmac.new(
        settings.WEBHOOK_SECRET.encode(),
        invalid_json.encode(),
        hashlib.sha256
    ).hexdigest()
    
    response = client.post(
        "/webhook",
        content=invalid_json,
        headers={
            "X-Signature": signature,
            "Content-Type": "application/json"
        }
    )
    
    assert response.status_code == 422

def test_webhook_invalid_schema():
    """Test that invalid schema (missing required fields) returns 422."""
    payload = {
        "message_id": "test_invalid_schema",
        # Missing 'from', 'to', 'ts' fields
    }
    
    signature, payload_json = compute_signature(payload)
    
    response = client.post(
        "/webhook",
        content=payload_json,
        headers={
            "X-Signature": signature,
            "Content-Type": "application/json"
        }
    )
    
    assert response.status_code == 422

def test_webhook_invalid_phone_format():
    """Test that invalid phone number format is rejected."""
    payload = {
        "message_id": "test_invalid_phone",
        "from": "919876543210",  # Missing +
        "to": "+14155550100",
        "ts": "2025-01-27T10:00:00Z",
        "text": "Invalid phone test"
    }
    
    signature, payload_json = compute_signature(payload)
    
    response = client.post(
        "/webhook",
        content=payload_json,
        headers={
            "X-Signature": signature,
            "Content-Type": "application/json"
        }
    )
    
    assert response.status_code == 422

def test_messages_pagination():
    """Test that /messages endpoint returns paginated results."""
    response = client.get("/messages?limit=2&offset=0")
    
    assert response.status_code == 200
    data = response.json()
    
    assert "data" in data
    assert "total" in data
    assert "limit" in data
    assert "offset" in data
    assert data["limit"] == 2
    assert data["offset"] == 0
    assert isinstance(data["data"], list)

def test_metrics_endpoint():
    """Test that /metrics endpoint returns Prometheus format."""
    response = client.get("/metrics")
    
    assert response.status_code == 200
    assert "text/plain" in response.headers["content-type"]
    
    content = response.text
    assert "http_requests_total" in content
    assert "webhook_requests_total" in content

def test_stats_endpoint():
    """Test that /stats endpoint returns analytics."""
    response = client.get("/stats")
    
    assert response.status_code == 200
    data = response.json()
    
    assert "total_messages" in data
    assert "senders_count" in data
    assert "messages_per_sender" in data
    assert "first_message_ts" in data
    assert "last_message_ts" in data