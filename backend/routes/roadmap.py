"""Career roadmap planning and skill learning progress routes."""
import json
from contextlib import closing

from flask import Blueprint, jsonify, request, session

from config import ROADMAP_STATUSES
from database import get_db_connection, read_user_profile
from services import engine
from services.recommender import _norm
from services.roadmap_service import build_roadmap_response, roadmap_skill_labels
from utils.security import login_required

roadmap_bp = Blueprint("roadmap", __name__)


@roadmap_bp.get("/api/roadmap")
@login_required
def get_roadmap():
    """Load the user's saved target roles and current skill progress."""
    user_id = session["user_id"]
    with closing(get_db_connection()) as db:
        preference = db.execute(
            "SELECT job_ids FROM roadmap_preferences WHERE user_id = ?", (user_id,)
        ).fetchone()
        progress_rows = db.execute(
            "SELECT skill, status FROM skill_learning_progress WHERE user_id = ?",
            (user_id,),
        ).fetchall()
    try:
        job_ids = json.loads(preference["job_ids"]) if preference else []
    except (json.JSONDecodeError, TypeError):
        job_ids = []
    if not isinstance(job_ids, list) or not all(
        isinstance(job_id, int) and not isinstance(job_id, bool)
        for job_id in job_ids
    ):
        job_ids = []
    else:
        valid_job_ids = {job["id"] for job in engine.jobs}
        job_ids = [job_id for job_id in job_ids if job_id in valid_job_ids]

    profile = read_user_profile(user_id)
    skills = profile.get("skills", [])
    if not isinstance(skills, list) or not all(isinstance(skill, str) for skill in skills):
        skills = []
    progress = {_norm(row["skill"]): row["status"] for row in progress_rows}
    return jsonify(build_roadmap_response(engine, job_ids, skills, progress))


@roadmap_bp.post("/api/roadmap")
@login_required
def build_roadmap():
    """Save selected target job IDs and generate the personalized learning roadmap."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON body."), 400
    job_ids = body.get("job_ids")
    valid_job_ids = {job["id"] for job in engine.jobs}
    if (
        not isinstance(job_ids, list)
        or not job_ids
        or len(job_ids) > len(valid_job_ids)
        or any(
            isinstance(job_id, bool)
            or not isinstance(job_id, int)
            or job_id not in valid_job_ids
            for job_id in job_ids
        )
    ):
        return jsonify(error="'job_ids' must be a non-empty list of available job IDs."), 400
    job_ids = list(dict.fromkeys(job_ids))

    profile = read_user_profile(session["user_id"])
    skills = body.get("skills", profile.get("skills", []))
    if (
        not isinstance(skills, list)
        or len(skills) > 50
        or any(not isinstance(skill, str) or len(skill.strip()) > 80 for skill in skills)
    ):
        return jsonify(error="'skills' must be a list of at most 50 skill names."), 400
    skills = list(dict.fromkeys(skill.strip() for skill in skills if skill.strip()))

    with closing(get_db_connection()) as db, db:
        db.execute(
            """
            INSERT INTO roadmap_preferences (user_id, job_ids, updated_at)
            VALUES (?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(user_id) DO UPDATE SET
                job_ids = excluded.job_ids,
                updated_at = CURRENT_TIMESTAMP
            """,
            (session["user_id"], json.dumps(job_ids)),
        )
        progress_rows = db.execute(
            "SELECT skill, status FROM skill_learning_progress WHERE user_id = ?",
            (session["user_id"],),
        ).fetchall()
    progress = {_norm(row["skill"]): row["status"] for row in progress_rows}
    return jsonify(build_roadmap_response(engine, job_ids, skills, progress))


@roadmap_bp.put("/api/roadmap/progress")
@login_required
def update_roadmap_progress():
    """Update a skill's learning status and sync completed skills to the user profile."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON body."), 400
    skill = body.get("skill")
    status = body.get("status")
    if not isinstance(skill, str) or not skill.strip() or len(skill.strip()) > 80:
        return jsonify(error="'skill' must be a non-empty skill name of at most 80 characters."), 400
    if not isinstance(status, str) or status not in ROADMAP_STATUSES:
        return jsonify(error="'status' must be planned, learning, or completed."), 400

    skill_labels = roadmap_skill_labels(engine)
    normalized = _norm(skill)
    if normalized not in skill_labels:
        return jsonify(error="Choose a skill from the available job and roadmap data."), 400
    canonical_skill = skill_labels[normalized]
    user_id = session["user_id"]

    if status == "completed":
        profile_skills = read_user_profile(user_id).get("skills", [])
        if not isinstance(profile_skills, list):
            profile_skills = []
        already_known = any(
            isinstance(existing, str) and _norm(existing) == normalized
            for existing in profile_skills
        )
        if not already_known and len(profile_skills) >= 50:
            return jsonify(
                error="Your profile already has 50 skills. Remove one before completing another."
            ), 409

    with closing(get_db_connection()) as db, db:
        if status == "planned":
            db.execute(
                "DELETE FROM skill_learning_progress WHERE user_id = ? AND skill = ?",
                (user_id, canonical_skill),
            )
        else:
            db.execute(
                """
                INSERT INTO skill_learning_progress (user_id, skill, status)
                VALUES (?, ?, ?)
                ON CONFLICT(user_id, skill) DO UPDATE SET
                    status = excluded.status,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (user_id, canonical_skill, status),
            )
        if status == "completed":
            row = db.execute(
                "SELECT data FROM profiles WHERE user_id = ?", (user_id,)
            ).fetchone()
            try:
                profile = json.loads(row["data"]) if row else {}
            except (json.JSONDecodeError, TypeError):
                profile = {}
            if not isinstance(profile, dict):
                profile = {}
            profile_skills = profile.get("skills", [])
            if not isinstance(profile_skills, list):
                profile_skills = []
            if not any(
                isinstance(existing, str) and _norm(existing) == normalized
                for existing in profile_skills
            ):
                profile_skills.append(canonical_skill)
            profile["skills"] = profile_skills[:50]
            db.execute(
                """
                INSERT INTO profiles (user_id, data, updated_at)
                VALUES (?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(user_id) DO UPDATE SET
                    data = excluded.data,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (user_id, json.dumps(profile, ensure_ascii=False)),
            )

        updated_profile = db.execute(
            "SELECT data FROM profiles WHERE user_id = ?", (user_id,)
        ).fetchone()
    try:
        profile_skills = (
            json.loads(updated_profile["data"]).get("skills", [])
            if updated_profile
            else []
        )
    except (json.JSONDecodeError, TypeError, AttributeError):
        profile_skills = []
    return jsonify(
        progress={"skill": canonical_skill, "status": status},
        profile_skills=profile_skills,
    )
