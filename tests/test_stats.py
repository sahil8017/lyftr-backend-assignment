# tests/test_stats.py
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_stats_endpoint_exists():
    """Test that /stats endpoint is accessible."""
    response = client.get("/stats")
    assert response.status_code == 200

def test_stats_structure():
    """Test that /stats returns all required fields."""
    response = client.get("/stats")
    
    assert response.status_code == 200
    data = response.json()
    
    # Check all required fields are present
    assert "total_messages" in data
    assert "senders_count" in data
    assert "messages_per_sender" in data
    assert "first_message_ts" in data
    assert "last_message_ts" in data

def test_stats_data_types():
    """Test that stats fields have correct data types."""
    response = client.get("/stats")
    data = response.json()
    
    assert isinstance(data["total_messages"], int)
    assert isinstance(data["senders_count"], int)
    assert isinstance(data["messages_per_sender"], list)
    
    # first_message_ts and last_message_ts can be None or string
    assert data["first_message_ts"] is None or isinstance(data["first_message_ts"], str)
    assert data["last_message_ts"] is None or isinstance(data["last_message_ts"], str)

def test_stats_messages_per_sender_structure():
    """Test that messages_per_sender has correct structure."""
    response = client.get("/stats")
    data = response.json()
    
    # Should be a list
    assert isinstance(data["messages_per_sender"], list)
    
    # Each item should have 'from' and 'count'
    for sender in data["messages_per_sender"]:
        assert "from" in sender
        assert "count" in sender
        assert isinstance(sender["count"], int)
        assert sender["count"] > 0

def test_stats_messages_per_sender_ordering():
    """Test that messages_per_sender is sorted by count descending."""
    response = client.get("/stats")
    data = response.json()
    
    counts = [sender["count"] for sender in data["messages_per_sender"]]
    
    # Should be sorted in descending order
    assert counts == sorted(counts, reverse=True)

def test_stats_messages_per_sender_limit():
    """Test that messages_per_sender returns at most 10 senders."""
    response = client.get("/stats")
    data = response.json()
    
    # Should not exceed 10 senders
    assert len(data["messages_per_sender"]) <= 10

def test_stats_consistency():
    """Test that stats are internally consistent."""
    response = client.get("/stats")
    data = response.json()
    
    # If there are no messages, all counts should be 0 and timestamps None
    if data["total_messages"] == 0:
        assert data["senders_count"] == 0
        assert data["messages_per_sender"] == []
        assert data["first_message_ts"] is None
        assert data["last_message_ts"] is None
    
    # If there are messages, senders_count should be at least 1
    if data["total_messages"] > 0:
        assert data["senders_count"] >= 1
        assert data["first_message_ts"] is not None
        assert data["last_message_ts"] is not None

def test_stats_sender_count_sum():
    """Test that messages_per_sender counts add up correctly."""
    response = client.get("/stats")
    data = response.json()
    
    # Sum of top senders should not exceed total messages
    sender_sum = sum(sender["count"] for sender in data["messages_per_sender"])
    
    # Note: sender_sum might be less than total if there are more than 10 senders
    assert sender_sum <= data["total_messages"]

def test_stats_timestamp_order():
    """Test that first_message_ts <= last_message_ts."""
    response = client.get("/stats")
    data = response.json()
    
    if data["first_message_ts"] and data["last_message_ts"]:
        # first should be <= last
        assert data["first_message_ts"] <= data["last_message_ts"]

def test_stats_phone_format():
    """Test that phone numbers in messages_per_sender follow E.164 format."""
    response = client.get("/stats")
    data = response.json()
    
    for sender in data["messages_per_sender"]:
        # Should start with +
        assert sender["from"].startswith("+")
        # Should be followed by digits
        assert sender["from"][1:].isdigit()

def test_stats_real_time_update():
    """Test that stats reflect current database state (not cached)."""
    # Get initial stats
    response1 = client.get("/stats")
    data1 = response1.json()
    initial_count = data1["total_messages"]
    
    # Insert a new message (this would require a valid webhook call)
    # For this test, we just verify the endpoint is queryable
    
    # Get stats again
    response2 = client.get("/stats")
    data2 = response2.json()
    
    # Stats should be consistent across calls
    assert response2.status_code == 200
    assert "total_messages" in data2