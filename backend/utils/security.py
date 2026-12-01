"""Authentication guard, CSRF protection, rate limiting, and HTTP security headers."""
import secrets
import time
from collections import defaultdict
from contextlib import closing
from functools import wraps

from flask import jsonify, request, session

from config import ALLOWED_CORS_ORIGINS
from database import get_db_connection

request_counts = defaultdict(list)
CSRF_SESSION_KEY = "csrf_token"


def is_rate_limited(key, limit=20, window=60):
    """Track sliding-window request timestamps per key and return True if over limit."""
    now = time.monotonic()
    timestamps = request_counts[key]
    timestamps[:] = [ts for ts in timestamps if now - ts < window]
    if len(timestamps) >= limit:
        return True
    timestamps.append(now)
    return False


def ensure_csrf_token():
    """Return the session's CSRF token, generating one if absent."""
    if CSRF_SESSION_KEY not in session:
        session[CSRF_SESSION_KEY] = secrets.token_urlsafe(32)
    return session[CSRF_SESSION_KEY]


def login_required(view):
    """Decorator ensuring the caller has an active session for an existing user."""

    @wraps(view)
    def wrapped(*args, **kwargs):
        user_id = session.get("user_id")
        if user_id is None:
            return jsonify(error="Please sign in to continue."), 401
        with closing(get_db_connection()) as db:
            user = db.execute(
                "SELECT email FROM users WHERE id = ?", (user_id,)
            ).fetchone()
        if user is None:
            session.clear()
            return jsonify(error="Please sign in to continue."), 401
        return view(*args, **kwargs)

    return wrapped


def register_security_hooks(app):
    """Attach CSRF checks, security/CORS headers, and JSON error handlers to app."""

    @app.before_request
    def validate_mutating_requests():
        if request.method not in {"POST", "PUT", "PATCH", "DELETE"}:
            return None
        token = ensure_csrf_token()
        if request.headers.get("Origin") is None:
            return None
        supplied = request.headers.get("X-CSRF-Token")
        if not supplied or not secrets.compare_digest(supplied, token):
            return jsonify(error="Invalid or missing CSRF token."), 403
        return None

    @app.after_request
    def add_security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        resp.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; "
            "font-src https://fonts.gstatic.com; "
            "img-src 'self' data:"
        )
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.after_request
    def add_cors_headers(resp):
        """Allow requests when frontend is opened with VS Code Live Server (port 5500)."""
        origin = request.headers.get("Origin")
        if origin in ALLOWED_CORS_ORIGINS:
            resp.headers["Access-Control-Allow-Origin"] = origin
            resp.headers["Access-Control-Allow-Credentials"] = "true"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-CSRF-Token"
            resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
            resp.headers["Vary"] = "Origin"
        return resp

    @app.errorhandler(413)
    def request_too_large(_error):
        return jsonify(error="Request body is too large."), 413

    @app.errorhandler(404)
    def api_not_found(error):
        if request.path.startswith("/api/"):
            return jsonify(error="API endpoint not found."), 404
        return error
