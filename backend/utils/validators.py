"""Input validation and parsing helpers for API endpoints."""
import math
import re
from datetime import date

EMAIL_PATTERN = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def to_int(value, default, lo, hi):
    """Convert value to an integer clamped to [lo, hi], or return default."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, parsed))


def is_integer_input(value):
    """Return True when value represents a finite integer (excluding booleans)."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    if isinstance(value, float):
        return math.isfinite(value) and value.is_integer()
    return isinstance(value, str) and re.fullmatch(r"[+-]?\d+", value.strip()) is not None


def valid_application_date(value):
    """Return True when value is a strict YYYY-MM-DD calendar date string."""
    if not isinstance(value, str):
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def is_valid_email(value):
    """Return True when value is a syntactically valid email up to 254 chars."""
    return (
        isinstance(value, str)
        and len(value.strip()) <= 254
        and EMAIL_PATTERN.fullmatch(value.strip()) is not None
    )
