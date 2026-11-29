import os
from flask import Flask, g, jsonify
from flask_cors import CORS
from dotenv import load_dotenv
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy import text
from .auth import ConfigurationError, database, require_auth
from .academic import list_offerings
from .imports import MAX_BYTES
from .administration import admin, bootstrap_accounts
from .marks import marks as marks_blueprint, reviews
from .performance import performance as performance_blueprint
from .mentoring import mentoring as mentoring_blueprint
from .ai import studio
from .reports import reports as reports_blueprint
from .configuration import validate_deployment

load_dotenv()


def create_app():
    validate_deployment()
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_BYTES + 64 * 1024
    origins = [x.strip() for x in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if x.strip()]
    CORS(app, resources={r"/api/*": {"origins": origins}})
    app.register_blueprint(admin)
    app.register_blueprint(marks_blueprint)
    app.register_blueprint(reviews)
    app.register_blueprint(performance_blueprint)
    app.register_blueprint(mentoring_blueprint)
    app.register_blueprint(studio)
    app.register_blueprint(reports_blueprint)
    app.cli.add_command(bootstrap_accounts)

    @app.after_request
    def protect_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @app.errorhandler(413)
    def too_large(_error):
        return jsonify(error="Request exceeds the upload size limit"), 413

    @app.get("/api/health")
    def health():
        return jsonify({"status": "ok", "service": "christ-academic-intelligence-api"})

    @app.get("/api/ready")
    def ready():
        try:
            with database(os.environ["DATABASE_URL"]).connect() as connection:
                connection.execute(text("SELECT id FROM intervention_plans LIMIT 0"))
        except (SQLAlchemyError, KeyError, ValueError, ConfigurationError):
            return jsonify(status="unavailable"), 503
        return jsonify(status="ready")

    @app.get("/api/me")
    @require_auth
    def me():
        return jsonify(g.user)

    @app.get("/api/offerings")
    @require_auth
    def offerings():
        try:
            with database(os.environ["DATABASE_URL"]).connect() as connection:
                return jsonify({"items": list_offerings(connection, g.user)})
        except (SQLAlchemyError, KeyError):
            return jsonify(error="Academic data is unavailable"), 503

    @app.get("/api/offerings/<int:offering_id>/assessments")
    @require_auth
    def assessments(offering_id):
        try:
            with database(os.environ["DATABASE_URL"]).connect() as connection:
                if not list_offerings(connection, g.user, offering_id):
                    return jsonify(error="Access denied"), 403
                rows = connection.execute(text("""SELECT a.id,a.name,a.maximum,v.id AS latest_version_id
                    FROM assessments a
                    LEFT JOIN LATERAL (SELECT id FROM marks_versions WHERE assessment_id=a.id
                        ORDER BY version_number DESC LIMIT 1) v ON true
                    WHERE a.offering_id=:id ORDER BY a.name"""), {"id": offering_id}).mappings()
                return jsonify(items=[{"id": row["id"], "name": row["name"], "maximum": str(row["maximum"]),
                                       "latest_version_id": row["latest_version_id"]} for row in rows])
        except (SQLAlchemyError, KeyError):
            return jsonify(error="Academic data is unavailable"), 503

    return app
