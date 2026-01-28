# app/logging_utils.py
import logging
import sys
from datetime import datetime, timezone
from pythonjsonlogger import jsonlogger
from app.config import settings

class CustomJsonFormatter(jsonlogger.JsonFormatter):
    """
    Custom JSON formatter for structured logging.
    
    Ensures all log records include:
    - ts: ISO-8601 timestamp in UTC with Z suffix
    - level: Log level in uppercase (INFO, ERROR, etc.)
    
    Additional fields can be added via the 'extra' parameter in log calls.
    """
    
    def add_fields(self, log_record, record, message_dict):
        """
        Add custom fields to each log record.
        
        Args:
            log_record: The JSON log record being built
            record: The original logging.LogRecord
            message_dict: Dictionary of fields from the message
        """
        super(CustomJsonFormatter, self).add_fields(log_record, record, message_dict)
        
        # Requirement: ts (server time, ISO-8601)
        if not log_record.get('ts'):
            log_record['ts'] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        
        # Requirement: level (uppercase)
        if log_record.get('level'):
            log_record['level'] = log_record['level'].upper()
        else:
            log_record['level'] = record.levelname

def setup_logging():
    """
    Configure structured JSON logging for the application.
    
    Sets up:
    - JSON formatter with required fields (ts, level)
    - Console handler (stdout)
    - Configured log level from settings
    - Disabled uvicorn access logs (we use our own middleware)
    
    Returns:
        Configured logger instance
    """
    # Get root logger
    logger = logging.getLogger()
    logger.setLevel(settings.LOG_LEVEL.upper())

    # Create handler for stdout
    handler = logging.StreamHandler(sys.stdout)
    
    # Define the JSON format
    # The format string defines which fields are extracted from LogRecord
    formatter = CustomJsonFormatter(
        '%(ts)s %(level)s %(message)s',
        json_ensure_ascii=False
    )
    
    handler.setFormatter(formatter)
    
    # Remove existing handlers to avoid duplicates
    # (e.g., uvicorn's default handler)
    logger.handlers = []
    logger.addHandler(handler)
    
    # Silence uvicorn access logs
    # We use our own structured middleware for access logging
    logging.getLogger("uvicorn.access").disabled = True
    
    # Keep uvicorn error logs enabled
    logging.getLogger("uvicorn.error").setLevel(logging.INFO)

    logger.info("Structured JSON logging configured", extra={
        "log_level": settings.LOG_LEVEL
    })

    return logger