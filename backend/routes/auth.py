"""Authentication and session management routes."""
from contextlib import closing

from flask import Blueprint, jsonify, request, session
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db_connection, get_integrity_errors
from utils.security import ensure_csrf_token, is_rate_limited
from utils.validators import is_valid_email

auth_bp = Blueprint("auth", __name__)


@auth_bp.get("/api/csrf")
def csrf_token():
    """Return or initialize the CSRF token bound to the current session."""
    return jsonify(token=ensure_csrf_token())


@auth_bp.post("/api/register")
def register():
    """Create a new user account and sign the user in immediately."""
    if is_rate_limited("register:" + str(request.remote_addr), limit=30, window=300):
        return jsonify(error="Too many registration attempts. Please try again later."), 429
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON body."), 400

    email = body.get("email")
    password = body.get("password")
    if not is_valid_email(email):
        return jsonify(error="Enter a valid email address."), 400
    if not isinstance(password, str) or len(password) < 8 or len(password) > 128:
        return jsonify(error="Password must be between 8 and 128 characters."), 400

    normalized_email = email.strip().lower()
    try:
        with closing(get_db_connection()) as db, db:
            cursor = db.execute(
                "INSERT INTO users (email, password_hash) VALUES (?, ?)",
                (normalized_email, generate_password_hash(password)),
            )
            user_id = cursor.lastrowid
    except get_integrity_errors():
        return jsonify(error="An account with that email already exists."), 409

    session.clear()
    session.permanent = True
    session["user_id"] = user_id
    session["email"] = normalized_email
    return jsonify(email=normalized_email), 201


@auth_bp.post("/api/login")
def login():
    """Authenticate an existing user and issue a permanent session cookie."""
    if is_rate_limited("login:" + str(request.remote_addr), limit=12, window=300):
        return jsonify(error="Too many login attempts. Please try again later."), 429
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON body."), 400

    email = body.get("email")
    password = body.get("password")
    if (
        not isinstance(email, str)
        or len(email.strip()) > 254
        or not isinstance(password, str)
        or len(password) > 128
    ):
        return jsonify(error="Enter your email and password."), 400

    with closing(get_db_connection()) as db:
        user = db.execute(
            "SELECT id, email, password_hash FROM users WHERE email = ?",
            (email.strip().lower(),),
        ).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        return jsonify(error="Email or password is incorrect."), 401

    session.clear()
    session.permanent = True
    session["user_id"] = user["id"]
    session["email"] = user["email"]
    return jsonify(email=user["email"])


@auth_bp.get("/api/session")
def session_status():
    """Return whether the caller currently holds a valid authenticated session."""
    user_id = session.get("user_id")
    if user_id is None:
        return jsonify(authenticated=False)
    with closing(get_db_connection()) as db:
        user = db.execute(
            "SELECT email FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()
    if user is None:
        session.clear()
        return jsonify(authenticated=False)
    return jsonify(authenticated=True, email=user["email"])


@auth_bp.post("/api/logout")
def logout():
    """Clear the current user session."""
    session.clear()
    return jsonify(status="ok")
