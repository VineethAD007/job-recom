"""Job catalog, health, frontend static entry, and recommendation routes."""
from flask import Blueprint, jsonify, request, send_from_directory

from config import FRONTEND_DIR, VALID_MODES
from services import engine
from utils.security import login_required
from utils.validators import is_integer_input, to_int

jobs_bp = Blueprint("jobs", __name__)


@jobs_bp.get("/")
def index():
    """Serve the single-page frontend application."""
    return send_from_directory(FRONTEND_DIR, "index.html")


@jobs_bp.route("/api/<path:_name>", methods=["OPTIONS"])
def api_preflight(_name):
    """Handle CORS preflight checks for local frontend dev servers."""
    return "", 204


@jobs_bp.get("/api/health")
def health():
    """Report server status and loaded job count."""
    return jsonify(status="ok", jobs=len(engine.jobs))


@jobs_bp.get("/api/skills")
@login_required
def skills():
    """Return all unique skills present in the job dataset."""
    return jsonify(engine.all_skills())


@jobs_bp.get("/api/cities")
@login_required
def cities():
    """Return all onsite/hybrid job cities."""
    return jsonify(engine.all_cities())


@jobs_bp.get("/api/jobs")
@login_required
def jobs():
    """Return all available job listings."""
    return jsonify(engine.jobs)


@jobs_bp.get("/api/jobs/<int:job_id>")
@login_required
def job_detail(job_id):
    """Return a single job listing by ID."""
    for job in engine.jobs:
        if job["id"] == job_id:
            return jsonify(job)
    return jsonify(error="Job not found"), 404


@jobs_bp.post("/api/recommend")
@login_required
def recommend():
    """Score and rank job listings against the submitted candidate profile."""
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="Send a JSON body."), 400

    raw_skills = body.get("skills", [])
    if not isinstance(raw_skills, list) or not all(isinstance(s, str) for s in raw_skills):
        return jsonify(error="'skills' must be a list of strings."), 400
    skills_in = [s.strip()[:40] for s in raw_skills if s.strip()][:50]

    mode = body.get("mode", "Any")
    if not isinstance(mode, str) or mode not in VALID_MODES:
        return jsonify(error="'mode' must be one of Any, Onsite, Hybrid, Remote."), 400

    preferred_mode = body.get("preferred_mode", "Any")
    if not isinstance(preferred_mode, str) or preferred_mode not in VALID_MODES:
        return jsonify(
            error="'preferred_mode' must be one of Any, Onsite, Hybrid, or Remote."
        ), 400

    for key in ("experience", "min_salary", "limit", "offset"):
        if key in body and not is_integer_input(body[key]):
            return jsonify(error=f"'{key}' must be an integer."), 400
    city = body.get("city", "Anywhere")
    if not isinstance(city, str):
        return jsonify(error="'city' must be a string."), 400

    limit = to_int(body.get("limit"), 50, 1, 50)
    offset = to_int(body.get("offset"), 0, 0, 10000)
    sort = body.get("sort", "score")
    if not isinstance(sort, str) or sort not in {"score", "salary", "title"}:
        return jsonify(error="'sort' must be one of score, salary, title."), 400

    all_results = engine.recommend(
        skills=skills_in,
        experience=to_int(body.get("experience"), 0, 0, 40),
        city=city[:40],
        mode=mode,
        min_salary=to_int(body.get("min_salary"), 0, 0, 200),
        preferred_mode=preferred_mode,
    )
    if sort == "salary":
        all_results.sort(
            key=lambda result: (result["salary_max"], result["salary_min"]),
            reverse=True,
        )
    elif sort == "title":
        all_results.sort(key=lambda result: result["title"].lower())

    results = all_results[offset : offset + limit]
    return jsonify(
        total_jobs=len(engine.jobs),
        total_matches=len(all_results),
        limit=limit,
        offset=offset,
        results=results,
        skill_gaps=engine.skill_gaps(results) if skills_in else [],
    )
