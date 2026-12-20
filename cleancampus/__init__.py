import os
from flask import Flask, abort, render_template, request
from werkzeug.middleware.proxy_fix import ProxyFix

from config import Config
from .db import close_db, get_campus_settings, init_db
from .routes.admin import admin_bp
from .routes.api import api_bp
from .routes.auth import auth_bp
from .routes.main import main_bp
from .routes.staff import staff_bp
from .utils import format_dt, get_csrf_token, get_current_user, verify_csrf_token


def create_app(test_config=None) -> Flask:
    """Application factory for the CleanCampus platform."""
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    app = Flask(
        __name__,
        template_folder=os.path.join(base_dir, "templates"),
        static_folder=os.path.join(base_dir, "static"),
    )
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)

    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    os.makedirs(app.config["REPORT_UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["RESOLVED_UPLOAD_FOLDER"], exist_ok=True)

    app.teardown_appcontext(close_db)
    app.jinja_env.filters["dt"] = format_dt
    app.jinja_env.globals["csrf_token"] = get_csrf_token

    @app.before_request
    def enforce_csrf():
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if not verify_csrf_token():
                abort(403)

    @app.after_request
    def add_security_headers(response):
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(self), geolocation=(self), microphone=()"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline' https://unpkg.com https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://unpkg.com https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: blob: https://*.tile.openstreetmap.org https://unpkg.com; "
            "connect-src 'self' https://router.project-osrm.org; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self';"
        )
        if request.path.startswith(("/auth", "/admin", "/staff", "/api")):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        return response

    @app.context_processor
    def inject_globals():
        campus = get_campus_settings()
        return {
            "current_user": get_current_user(),
            "app_developer": app.config["APP_DEVELOPER"],
            "app_version": app.config["APP_VERSION"],
            "campus_name": campus["campus_name"],
            "campus_address": campus["campus_address"],
            "campus_lat": campus["campus_lat"],
            "campus_lng": campus["campus_lng"],
            "campus_areas": app.config["CAMPUS_AREAS"],
            "waste_categories": app.config["WASTE_CATEGORIES"],
            "severity_levels": app.config["SEVERITY_LEVELS"],
            "status_levels": app.config["STATUS_LEVELS"],
        }

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(staff_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)

    @app.errorhandler(403)
    def forbidden(_err):
        return render_template("errors/error.html", code=403, title="Access Denied", message="Security check failed or permission denied. Please refresh and try again."), 403

    @app.errorhandler(404)
    def not_found(_err):
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def payload_too_large(_err):
        return render_template("errors/error.html", code=413, title="File Too Large", message="Uploaded file exceeds the 10 MB limit."), 413

    @app.errorhandler(429)
    def too_many_requests(_err):
        return render_template("errors/error.html", code=429, title="Too Many Requests", message="Please wait a moment before trying again."), 429

    @app.errorhandler(500)
    def internal_error(_err):
        return render_template("errors/error.html", code=500, title="Server Error", message="Something went wrong while processing your request."), 500

    with app.app_context():
        seed = not bool(test_config and test_config.get("SKIP_SEED"))
        init_db(seed_demo=seed)

    return app
