# app/models.py
from pydantic import BaseModel, Field, field_validator, ConfigDict
from datetime import datetime
import re

class WebhookPayload(BaseModel):
    """
    Pydantic model for validating webhook payloads.
    
    Fields:
    - message_id: Non-empty string identifier (unique per message)
    - from: Phone number in E.164 format (e.g., +919876543210)
    - to: Phone number in E.164 format
    - ts: ISO-8601 UTC timestamp (e.g., 2025-01-15T10:00:00Z)
    - text: Optional message text (max 4096 chars)
    """
    
    message_id: str = Field(
        ...,
        min_length=1,
        description="Unique message identifier"
    )
    
    from_msisdn: str = Field(
        ...,
        alias="from",
        pattern=r"^\+\d+$",
        description="Sender phone number in E.164 format (starts with +, followed by digits)"
    )
    
    to_msisdn: str = Field(
        ...,
        alias="to",
        pattern=r"^\+\d+$",
        description="Recipient phone number in E.164 format"
    )
    
    ts: datetime = Field(
        ...,
        description="Message timestamp in ISO-8601 UTC format"
    )
    
    text: str = Field(
        default="",
        max_length=4096,
        description="Message text content (optional, max 4096 chars)"
    )

    @field_validator("ts", mode="before")
    def parse_ts(cls, value):
        """
        Validate and parse ISO-8601 timestamp.
        Accepts both string and datetime objects.
        """
        if isinstance(value, str):
            # Pydantic will automatically parse ISO-8601 strings
            return value
        return value

    # Modern Pydantic V2 config
    model_config = ConfigDict(
        populate_by_name=True,  # Allow using both alias and field name
        str_strip_whitespace=True,  # Strip whitespace from strings
        json_schema_extra={
            "example": {
                "message_id": "m1",
                "from": "+919876543210",
                "to": "+14155550100",
                "ts": "2025-01-15T10:00:00Z",
                "text": "Hello World"
            }
        }
    )