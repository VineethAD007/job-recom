"""Job application tracker CRUD and statistics routes."""
from contextlib import closing
from datetime import date

from flask import Blueprint, jsonify, request, session

from config import APPLICATION_STATUSES
from database import get_db_connection, get_integrity_errors
from services import engine
from utils.security import login_required
from utils.validators import valid_application_date

applications_bp = Blueprint("applications", __name__)


def _serialize_application(row):
    application = dict(row)
    job = next((item for item in engine.jobs if item["id"] == application["job_id"]), None)
    if job is not None:
        application["job"] = job
    return application


@applications_bp.get("/api/applications")
@login_required
def list_applications():
    """List applications for the current user with optional status and date filters."""
    status = request.args.get("status")
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    if status and status not in APPLICATION_STATUSES:
        return jsonify(error="Invalid application status."), 400
    if start_date and not valid_application_date(start_date):
        return jsonify(error="'start_date' must be an ISO date (YYYY-MM-DD)."), 400
    if end_date and not valid_application_date(end_date):
        return jsonify(error="'end_date' must be an ISO date (YYYY-MM-DD)."), 400
    if start_date and end_date and start_date > end_date:
        return jsonify(error="'start_date' must not be after 'end_date'."), 400

    clauses = ["user_id = ?"]
    values = [session["user_id"]]
    if status:
        clauses.append("status = ?")
        values.append(status)
    if start_date:
        clauses.append("application_date >= ?")
        values.append(start_date)
    if end_date:
        clauses.append("application_date <= ?")
        values.append(end_date)

    with closing(get_db_connection()) as db:
        rows = db.execute(
            "SELECT * FROM applications WHERE "
            + " AND ".join(clauses)
            + " ORDER BY application_date DESC, updated_at DESC",
            values,
        ).fetchall()
    return jsonify(applications=[_serialize_application(row) for row in rows])


@applications_bp.get("/api/applications/<int:application_id>")
@login_required
def get_application(application_id):
    """Fetch a single tracked application belonging to the signed-in user."""
    with closing(get_db_connection()) as db:
        row = db.execute(
            "SELECT * FROM applications WHERE id = ? AND user_id = ?",
            (application_id, session["user_id"]),
        ).fetchone()
    if row is None:
        return jsonify(error="Application not found."), 404
    return jsonify(application=_serialize_application(row))


@applications_bp.post("/api/applications")
@login_required
def create_application():
    """Add a job listing to the signed-in user's application tracker."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON body."), 400
    job_id = body.get("job_id")
    if isinstance(job_id, bool) or not isinstance(job_id, int):
        return jsonify(error="'job_id' must be an integer."), 400
    if not any(job["id"] == job_id for job in engine.jobs):
        return jsonify(error="Job not found."), 404

    status = body.get("status", "Interested")
    application_date = body.get("application_date", date.today().isoformat())
    notes = body.get("notes", "")
    if status not in APPLICATION_STATUSES:
        return jsonify(error="Invalid application status."), 400
    if not valid_application_date(application_date):
        return jsonify(error="'application_date' must be an ISO date (YYYY-MM-DD)."), 400
    if not isinstance(notes, str) or len(notes) > 2000:
        return jsonify(error="'notes' must be a string of at most 2000 characters."), 400

    try:
        with closing(get_db_connection()) as db, db:
            cursor = db.execute(
                """
                INSERT INTO applications (user_id, job_id, status, application_date, notes)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session["user_id"], job_id, status, application_date, notes.strip()),
            )
            row = db.execute(
                "SELECT * FROM applications WHERE id = ? AND user_id = ?",
                (cursor.lastrowid, session["user_id"]),
            ).fetchone()
    except get_integrity_errors():
        return jsonify(error="This job is already in your application tracker."), 409
    return jsonify(application=_serialize_application(row)), 201


@applications_bp.put("/api/applications/<int:application_id>")
@login_required
def update_application(application_id):
    """Update status, application date, or notes for an existing tracked application."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON body."), 400
    with closing(get_db_connection()) as db:
        existing = db.execute(
            "SELECT * FROM applications WHERE id = ? AND user_id = ?",
            (application_id, session["user_id"]),
        ).fetchone()
    if existing is None:
        return jsonify(error="Application not found."), 404

    status = body.get("status", existing["status"])
    application_date = body.get("application_date", existing["application_date"])
    notes = body.get("notes", existing["notes"])
    if status not in APPLICATION_STATUSES:
        return jsonify(error="Invalid application status."), 400
    if not valid_application_date(application_date):
        return jsonify(error="'application_date' must be an ISO date (YYYY-MM-DD)."), 400
    if not isinstance(notes, str) or len(notes) > 2000:
        return jsonify(error="'notes' must be a string of at most 2000 characters."), 400

    with closing(get_db_connection()) as db, db:
        db.execute(
            """
            UPDATE applications
            SET status = ?, application_date = ?, notes = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (status, application_date, notes.strip(), application_id, session["user_id"]),
        )
        row = db.execute(
            "SELECT * FROM applications WHERE id = ? AND user_id = ?",
            (application_id, session["user_id"]),
        ).fetchone()
    return jsonify(application=_serialize_application(row))


@applications_bp.delete("/api/applications/<int:application_id>")
@login_required
def delete_application(application_id):
    """Remove an application from the signed-in user's tracker."""
    with closing(get_db_connection()) as db, db:
        cursor = db.execute(
            "DELETE FROM applications WHERE id = ? AND user_id = ?",
            (application_id, session["user_id"]),
        )
    if cursor.rowcount == 0:
        return jsonify(error="Application not found."), 404
    return jsonify(status="removed", application_id=application_id)


@applications_bp.get("/api/application-stats")
@login_required
def application_stats():
    """Return total and per-status application counts for the signed-in user."""
    with closing(get_db_connection()) as db:
        rows = db.execute(
            "SELECT status, COUNT(*) AS count FROM applications WHERE user_id = ? GROUP BY status",
            (session["user_id"],),
        ).fetchall()
    counts = {status: 0 for status in APPLICATION_STATUSES}
    counts.update({row["status"]: row["count"] for row in rows})
    return jsonify(total=sum(counts.values()), statuses=counts)
