"""Flask Blueprint registration for all API and static routes."""
from routes.applications import applications_bp
from routes.auth import auth_bp
from routes.jobs import jobs_bp
from routes.profile import profile_bp
from routes.roadmap import roadmap_bp


def register_blueprints(app):
    """Attach all route blueprints to the Flask application."""
    for blueprint in (auth_bp, jobs_bp, profile_bp, applications_bp, roadmap_bp):
        app.register_blueprint(blueprint)
