"""User career profile and saved/dismissed/applied job interaction routes."""
import json
from contextlib import closing

from flask import Blueprint, jsonify, request, session

from config import VALID_MODES
from database import get_db_connection
from services import engine
from utils.security import login_required
from utils.validators import is_integer_input, to_int

profile_bp = Blueprint("profile", __name__)


@profile_bp.get("/api/profile")
@login_required
def get_profile():
    """Fetch the signed-in user's saved profile."""
    with closing(get_db_connection()) as db:
        row = db.execute(
            "SELECT data FROM profiles WHERE user_id = ?", (session["user_id"],)
        ).fetchone()
    if row is None:
        return jsonify(profile=None)
    try:
        return jsonify(profile=json.loads(row["data"]))
    except (json.JSONDecodeError, TypeError):
        return jsonify(profile=None)


@profile_bp.put("/api/profile")
@login_required
def save_profile():
    """Validate and persist the signed-in user's career profile."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON profile."), 400
    if len(request.data) > 16 * 1024:
        return jsonify(error="Profile is too large."), 413

    allowed = {"skills", "exp", "city", "mode", "sal"}
    clean = {key: body[key] for key in allowed if key in body}
    skills_in = clean.get("skills", [])
    if (
        not isinstance(skills_in, list)
        or not all(isinstance(skill, str) and len(skill) <= 80 for skill in skills_in)
    ):
        return jsonify(error="'skills' must be a list of strings."), 400
    clean["skills"] = skills_in[:50]
    for key in ("exp", "sal"):
        if key in clean and not is_integer_input(clean[key]):
            return jsonify(error=f"'{key}' must be an integer."), 400
    clean["exp"] = to_int(clean.get("exp"), 0, 0, 40)
    clean["sal"] = to_int(clean.get("sal"), 0, 0, 200)
    mode = clean.get("mode", "Any")
    if not isinstance(mode, str) or mode not in VALID_MODES:
        return jsonify(error="Invalid work mode."), 400
    if not isinstance(clean.get("city", "Anywhere"), str):
        return jsonify(error="Invalid preferred city."), 400
    clean["city"] = str(clean.get("city", "Anywhere"))[:40]

    with closing(get_db_connection()) as db, db:
        db.execute(
            """
            INSERT INTO profiles (user_id, data, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                data = excluded.data,
                updated_at = CURRENT_TIMESTAMP
            """,
            (session["user_id"], json.dumps(clean, ensure_ascii=False)),
        )
    return jsonify(profile=clean)


@profile_bp.get("/api/saved-jobs")
@login_required
def saved_jobs():
    """Return all job listings with a saved/dismissed/applied status for this user."""
    with closing(get_db_connection()) as db:
        rows = db.execute(
            "SELECT job_id, status FROM job_interactions WHERE user_id = ?",
            (session["user_id"],),
        ).fetchall()
    by_id = {row["job_id"]: row["status"] for row in rows}
    return jsonify(interactions=[
        {**job, "status": by_id[job["id"]]}
        for job in engine.jobs
        if job["id"] in by_id
    ])


@profile_bp.put("/api/jobs/<int:job_id>/interaction")
@login_required
def set_job_interaction(job_id):
    """Set saved, dismissed, or applied status for a job listing."""
    if not any(job["id"] == job_id for job in engine.jobs):
        return jsonify(error="Job not found"), 404
    body = request.get_json(silent=True)
    status = body.get("status") if isinstance(body, dict) else None
    if not isinstance(status, str) or status not in {"saved", "dismissed", "applied"}:
        return jsonify(error="'status' must be saved, dismissed, or applied."), 400
    with closing(get_db_connection()) as db, db:
        db.execute(
            """
            INSERT INTO job_interactions (user_id, job_id, status)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, job_id) DO UPDATE SET
                status = excluded.status,
                updated_at = CURRENT_TIMESTAMP
            """,
            (session["user_id"], job_id, status),
        )
    return jsonify(status=status, job_id=job_id)


@profile_bp.delete("/api/jobs/<int:job_id>/interaction")
@login_required
def delete_job_interaction(job_id):
    """Remove any interaction record for a job listing."""
    with closing(get_db_connection()) as db, db:
        db.execute(
            "DELETE FROM job_interactions WHERE user_id = ? AND job_id = ?",
            (session["user_id"], job_id),
        )
    return jsonify(status="removed", job_id=job_id)
