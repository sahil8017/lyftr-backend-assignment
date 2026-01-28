# app/storage.py
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from app.config import settings
import logging

logger = logging.getLogger(__name__)

# SQL to create the table exactly as requested
INIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    message_id TEXT PRIMARY KEY,
    from_msisdn TEXT NOT NULL,
    to_msisdn TEXT NOT NULL,
    ts TEXT NOT NULL,
    text TEXT,
    created_at TEXT NOT NULL
);

-- Optional indexes for performance (can be added if needed)
-- CREATE INDEX IF NOT EXISTS idx_from_msisdn ON messages(from_msisdn);
-- CREATE INDEX IF NOT EXISTS idx_ts ON messages(ts);
"""

@contextmanager
def get_db():
    """
    Context manager to get a DB connection and ensure proper cleanup.
    
    The DATABASE_URL is in the format 'sqlite:///path/to/db'
    We need to strip the 'sqlite:///' prefix to get the actual file path.
    """
    # settings.DATABASE_URL is like "sqlite:////data/app.db"
    # We strip "sqlite:///" to get the actual file path.
    db_path = settings.DATABASE_URL.replace("sqlite:///", "")
    
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row  # Allows accessing columns by name
    
    try:
        yield conn
        conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"Database error: {str(e)}")
        raise e
    finally:
        conn.close()

def init_db():
    """
    Initialize the database by creating the messages table if it doesn't exist.
    Called during application startup.
    """
    try:
        with get_db() as conn:
            conn.executescript(INIT_SCHEMA)
        logger.info("Database initialized successfully")
    except Exception as e:
        logger.error(f"Failed to initialize database: {str(e)}")
        raise

def insert_message(data: dict) -> str:
    """
    Insert a message into the database.
    
    Args:
        data: Dictionary containing message fields (message_id, from_msisdn, to_msisdn, ts, text)
    
    Returns:
        'created' if the message was successfully inserted
        'duplicate' if the message_id already exists
    
    Note: This function is idempotent. Duplicate message_ids will not raise errors,
    but will return 'duplicate' to indicate the message already exists.
    """
    query = """
    INSERT INTO messages (message_id, from_msisdn, to_msisdn, ts, text, created_at)
    VALUES (:message_id, :from_msisdn, :to_msisdn, :ts, :text, :created_at)
    """
    
    # Add our server-side timestamp
    params = data.copy()
    params["created_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    
    # Ensure 'ts' is a string (ISO format) for SQLite storage
    if hasattr(params["ts"], "isoformat"):
        params["ts"] = params["ts"].isoformat().replace("+00:00", "Z")

    try:
        with get_db() as conn:
            conn.execute(query, params)
        logger.debug(f"Message {params['message_id']} inserted successfully")
        return "created"
    except sqlite3.IntegrityError as e:
        # This error means the PRIMARY KEY (message_id) already exists.
        logger.debug(f"Message {params['message_id']} already exists (duplicate)")
        return "duplicate"

def list_messages(limit=50, offset=0, filter_from=None, filter_since=None, filter_q=None):
    """
    Retrieve messages with pagination and optional filters.
    
    Args:
        limit: Maximum number of messages to return (1-100)
        offset: Number of messages to skip (for pagination)
        filter_from: Filter by exact sender phone number (optional)
        filter_since: Filter by timestamp >= this value (ISO-8601 string, optional)
        filter_q: Search in message text (case-insensitive substring, optional)
    
    Returns:
        Tuple of (list_of_messages, total_count)
        - list_of_messages: List of message dictionaries
        - total_count: Total number of messages matching filters (ignoring limit/offset)
    
    Messages are ordered by: ts ASC, message_id ASC (deterministic ordering)
    """
    base_query = "FROM messages"
    where_clauses = []
    params = {}

    # Build Dynamic Filters
    if filter_from:
        where_clauses.append("from_msisdn = :f_from")
        params["f_from"] = filter_from
    
    if filter_since:
        where_clauses.append("ts >= :f_since")
        params["f_since"] = filter_since

    if filter_q:
        # Case-insensitive substring match using LIKE
        where_clauses.append("text LIKE :f_q")
        params["f_q"] = f"%{filter_q}%"

    if where_clauses:
        base_query += " WHERE " + " AND ".join(where_clauses)

    # Query 1: Get the total count (for pagination metadata)
    count_query = f"SELECT COUNT(*) {base_query}"
    
    # Query 2: Get the actual data with ordering and pagination
    # Ordering: ts ASC, message_id ASC (deterministic, "newest last")
    data_query = f"""
        SELECT message_id, from_msisdn, to_msisdn, ts, text 
        {base_query} 
        ORDER BY ts ASC, message_id ASC 
        LIMIT :limit OFFSET :offset
    """
    params["limit"] = limit
    params["offset"] = offset

    try:
        with get_db() as conn:
            # Get total count
            total = conn.execute(count_query, params).fetchone()[0]
            
            # Get data
            cursor = conn.execute(data_query, params)
            rows = [dict(row) for row in cursor.fetchall()]
        
        # Map database columns back to JSON keys (e.g., from_msisdn -> from)
        results = []
        for r in rows:
            results.append({
                "message_id": r["message_id"],
                "from": r["from_msisdn"],
                "to": r["to_msisdn"],
                "ts": r["ts"],
                "text": r["text"] or ""  # Ensure empty string instead of None
            })
        
        logger.debug(f"Retrieved {len(results)} messages (total: {total})")
        return results, total
        
    except Exception as e:
        logger.error(f"Error listing messages: {str(e)}")
        raise

def get_stats():
    """
    Compute analytics and statistics about stored messages.
    
    Returns:
        Dictionary containing:
        - total_messages: Total number of messages in database
        - senders_count: Number of unique senders
        - messages_per_sender: List of top 10 senders with message counts (sorted desc)
        - first_message_ts: Timestamp of earliest message (null if no messages)
        - last_message_ts: Timestamp of latest message (null if no messages)
    """
    stats = {}
    
    try:
        with get_db() as conn:
            # Total messages
            stats["total_messages"] = conn.execute(
                "SELECT COUNT(*) FROM messages"
            ).fetchone()[0]
            
            # Min/Max timestamp
            times = conn.execute(
                "SELECT MIN(ts), MAX(ts) FROM messages"
            ).fetchone()
            stats["first_message_ts"] = times[0]  # None if no messages
            stats["last_message_ts"] = times[1]   # None if no messages

            # Senders count (unique senders)
            stats["senders_count"] = conn.execute(
                "SELECT COUNT(DISTINCT from_msisdn) FROM messages"
            ).fetchone()[0]

            # Top senders list (top 10, sorted by message count descending)
            cursor = conn.execute("""
                SELECT from_msisdn, COUNT(*) as count 
                FROM messages 
                GROUP BY from_msisdn 
                ORDER BY count DESC 
                LIMIT 10
            """)
            stats["messages_per_sender"] = [
                {"from": row["from_msisdn"], "count": row["count"]} 
                for row in cursor.fetchall()
            ]
        
        logger.debug(f"Stats computed: {stats['total_messages']} total messages")
        return stats
        
    except Exception as e:
        logger.error(f"Error computing stats: {str(e)}")
        raise