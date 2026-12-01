"""Application configuration and domain constants for Pathfinder Jobs."""
import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR.parent / "frontend"
DEFAULT_DATABASE = BASE_DIR / "data" / "users.db"

VALID_MODES = {"Any", "Onsite", "Hybrid", "Remote"}
APPLICATION_STATUSES = (
    "Interested",
    "Applied",
    "Assessment",
    "Interview",
    "Offered",
    "Rejected",
)
ROADMAP_STATUSES = {"planned", "learning", "completed"}
ALLOWED_CORS_ORIGINS = {"http://localhost:5500", "http://127.0.0.1:5500"}


def build_app_config():
    """Return the Flask configuration dictionary from environment variables."""
    return {
        "SECRET_KEY": os.environ.get("SECRET_KEY") or secrets.token_hex(32),
        "DATABASE": os.environ.get("DATABASE_PATH", str(DEFAULT_DATABASE)),
        "DATABASE_BACKEND": os.environ.get("DATABASE_BACKEND", "sqlite").strip().lower(),
        "TURSO_DATABASE_URL": os.environ.get("TURSO_DATABASE_URL", ""),
        "TURSO_AUTH_TOKEN": os.environ.get("TURSO_AUTH_TOKEN", ""),
        "SESSION_COOKIE_HTTPONLY": True,
        "SESSION_COOKIE_SAMESITE": "Lax",
        "SESSION_COOKIE_SECURE": (
            os.environ.get("COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
        ),
        "PERMANENT_SESSION_LIFETIME": int(
            os.environ.get("SESSION_LIFETIME_SECONDS", "28800")
        ),
        "MAX_CONTENT_LENGTH": 64 * 1024,
    }
