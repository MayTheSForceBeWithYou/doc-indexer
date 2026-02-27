"""Timestamp utilities."""
from datetime import datetime, timezone


def utc_now_iso() -> str:
    """Return current UTC time as ISO 8601 string."""
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def timestamp_slug() -> str:
    """Short timestamp suitable for filenames."""
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
