# tests/test_messages.py
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_messages_default_pagination():
    """Test that /messages returns correct default pagination parameters."""
    response = client.get("/messages")
    
    assert response.status_code == 200
    data = response.json()
    
    # Check structure
    assert "data" in data
    assert "total" in data
    assert "limit" in data
    assert "offset" in data
    
    # Check defaults
    assert data["limit"] == 50  # Default limit
    assert data["offset"] == 0  # Default offset
    assert isinstance(data["data"], list)

def test_messages_custom_pagination():
    """Test that custom limit and offset are applied correctly."""
    response = client.get("/messages?limit=10&offset=5")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["limit"] == 10
    assert data["offset"] == 5
    assert len(data["data"]) <= 10  # Should not exceed limit

def test_messages_limit_validation():
    """Test that limit parameter is validated (1-100)."""
    # Limit too high
    response = client.get("/messages?limit=200")
    assert response.status_code == 422  # Validation error
    
    # Limit too low
    response = client.get("/messages?limit=0")
    assert response.status_code == 422
    
    # Valid limits
    response = client.get("/messages?limit=1")
    assert response.status_code == 200
    
    response = client.get("/messages?limit=100")
    assert response.status_code == 200

def test_messages_offset_validation():
    """Test that offset parameter is validated (>= 0)."""
    # Negative offset
    response = client.get("/messages?offset=-1")
    assert response.status_code == 422
    
    # Valid offset
    response = client.get("/messages?offset=0")
    assert response.status_code == 200

def test_messages_filter_by_from():
    """Test filtering messages by sender phone number."""
    response = client.get("/messages?from=%2B919876543210")
    
    assert response.status_code == 200
    data = response.json()
    
    # All returned messages should be from the specified number
    for msg in data["data"]:
        assert msg["from"] == "+919876543210"

def test_messages_filter_by_since():
    """Test filtering messages by timestamp."""
    response = client.get("/messages?since=2025-01-15T00:00:00Z")
    
    assert response.status_code == 200
    data = response.json()
    
    # All returned messages should have ts >= since
    for msg in data["data"]:
        assert msg["ts"] >= "2025-01-15T00:00:00Z"

def test_messages_filter_by_text():
    """Test searching messages by text content."""
    response = client.get("/messages?q=hello")
    
    assert response.status_code == 200
    data = response.json()
    
    # All returned messages should contain the search term (case-insensitive)
    for msg in data["data"]:
        assert "hello" in msg["text"].lower() or "hello" in msg["text"]

def test_messages_combined_filters():
    """Test combining multiple filters."""
    response = client.get(
        "/messages?from=%2B919876543210&since=2025-01-01T00:00:00Z&q=test&limit=5"
    )
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["limit"] == 5
    assert len(data["data"]) <= 5

def test_messages_ordering():
    """Test that messages are ordered by ts ASC, message_id ASC."""
    response = client.get("/messages?limit=10")
    
    assert response.status_code == 200
    data = response.json()
    
    if len(data["data"]) > 1:
        # Check ordering
        for i in range(len(data["data"]) - 1):
            current = data["data"][i]
            next_msg = data["data"][i + 1]
            
            # Either ts is less, or ts is equal and message_id is less
            if current["ts"] == next_msg["ts"]:
                assert current["message_id"] <= next_msg["message_id"]
            else:
                assert current["ts"] <= next_msg["ts"]

def test_messages_total_count():
    """Test that total count reflects all matching messages, not just returned ones."""
    # Get first page
    response1 = client.get("/messages?limit=2&offset=0")
    assert response1.status_code == 200
    data1 = response1.json()
    
    # Get second page
    response2 = client.get("/messages?limit=2&offset=2")
    assert response2.status_code == 200
    data2 = response2.json()
    
    # Total should be the same across pages
    assert data1["total"] == data2["total"]
    
    # If there are enough messages, second page should have different data
    if data1["total"] > 2:
        assert data1["data"] != data2["data"]

def test_messages_empty_result():
    """Test that endpoint handles no results gracefully."""
    # Use a filter that likely returns no results
    response = client.get("/messages?from=%2B910000000000&q=nonexistent")
    
    assert response.status_code == 200
    data = response.json()
    
    assert data["data"] == []
    assert data["total"] == 0

def test_messages_response_structure():
    """Test that each message has the required fields."""
    response = client.get("/messages?limit=1")
    
    assert response.status_code == 200
    data = response.json()
    
    if len(data["data"]) > 0:
        msg = data["data"][0]
        
        # Check required fields
        assert "message_id" in msg
        assert "from" in msg
        assert "to" in msg
        assert "ts" in msg
        assert "text" in msg
        
        # Check phone number format
        assert msg["from"].startswith("+")
        assert msg["to"].startswith("+")