"""Flask application factory and entrypoint for Pathfinder Jobs.

Run:  python backend/app.py      then open http://localhost:8000
"""
import os

from flask import Flask

from config import FRONTEND_DIR, build_app_config
from database import bind_app, get_db_connection, init_db
from routes import register_blueprints
from services import engine
from utils.security import register_security_hooks, request_counts


def create_app():
    """Assemble and configure the Flask application instance."""
    flask_app = Flask(__name__, static_folder=str(FRONTEND_DIR), static_url_path="")
    flask_app.config.update(build_app_config())

    bind_app(flask_app)
    register_security_hooks(flask_app)
    register_blueprints(flask_app)
    init_db()
    return flask_app


app = create_app()

# Compatibility aliases for scripts and tests.
_database_connection = get_db_connection
_request_counts = request_counts
__all__ = [
    "app",
    "create_app",
    "engine",
    "init_db",
    "_database_connection",
    "_request_counts",
]


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=False)
