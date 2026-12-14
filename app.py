"""BLOOM application entry point (deployment-ready with Robo integration)."""

import os
import json
import secrets
from pathlib import Path

from flask import Flask, g, jsonify, render_template, request, send_from_directory
from werkzeug.middleware.proxy_fix import ProxyFix

from database import init_db
from auth import auth_bp
from notes import notes_bp
from tasks import tasks_bp
from projects import projects_bp
from skills import skills_bp
from study import study_bp
from revision import revision_bp
from robo_chat import robo_bp


def get_secret_key(instance_path):
    """Use an environment key or create a stable local key for Flask sessions."""
    configured_key = os.environ.get("BLOOM_SECRET_KEY")
    if configured_key:
        return configured_key

    key_path = Path(instance_path) / "secret_key"
    key_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with key_path.open("x", encoding="utf-8") as key_file:
            key_file.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    return key_path.read_text(encoding="utf-8").strip()


def create_app(config=None):
    """Create and configure the Flask application."""
    app = Flask(__name__)
    # Respect X-Forwarded-* headers when deployed behind HTTPS reverse proxies.
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    config = config or {}
    instance_path = config.get("INSTANCE_PATH") or os.environ.get("BLOOM_INSTANCE_PATH")
    if instance_path:
        app.instance_path = str(Path(instance_path).resolve())

    local_ai_key = ""
    ai_config = {}
    ai_config_path = Path(app.instance_path) / "ai_config.json"
    if ai_config_path.is_file():
        try:
            ai_config = json.loads(ai_config_path.read_text(encoding="utf-8"))
            if not isinstance(ai_config, dict):
                ai_config = {}
            if isinstance(ai_config.get("api_key"), str):
                local_ai_key = ai_config["api_key"].strip()
        except (OSError, ValueError):
            app.logger.warning("Local AI configuration could not be read; run python setup_ai.py again.")

    database_path = config.get("DATABASE") or os.environ.get("BLOOM_DATABASE") or str(
        Path(app.instance_path) / "bloom.sqlite3"
    )
    Path(database_path).parent.mkdir(parents=True, exist_ok=True)

    openai_key = os.environ.get("OPENAI_API_KEY", "").strip() or (
        local_ai_key if ai_config.get("provider", "openai") == "openai" and not local_ai_key.startswith("AIza") else ""
    )
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip() or (
        local_ai_key if ai_config.get("provider") == "gemini" or local_ai_key.startswith("AIza") else ""
    )
    robo_api_url = os.environ.get("BLOOM_ROBO_API_URL", "").strip()

    configured_provider = os.environ.get("BLOOM_AI_PROVIDER", "").strip().lower()
    if not configured_provider:
        if gemini_key:
            configured_provider = "gemini"
        elif openai_key:
            configured_provider = "openai"
        else:
            configured_provider = str(ai_config.get("provider", "robo" if robo_api_url else "disabled")).strip().lower()

    debug_setting = os.environ.get("BLOOM_DEBUG", "").strip().lower()
    app.config.from_mapping(
        SECRET_KEY=config.get("SECRET_KEY") or get_secret_key(app.instance_path),
        DATABASE=database_path,
        MAX_CONTENT_LENGTH=10 * 1024 * 1024,
        DEBUG=debug_setting in {"1", "true", "yes", "on"},
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("BLOOM_HTTPS", "").strip().lower()
        in {"1", "true", "yes", "on"},
        MAIL_SERVER=os.environ.get("BLOOM_MAIL_SERVER"),
        MAIL_PORT=int(os.environ.get("BLOOM_MAIL_PORT", "587")),
        MAIL_USERNAME=os.environ.get("BLOOM_MAIL_USERNAME", ""),
        MAIL_PASSWORD=os.environ.get("BLOOM_MAIL_PASSWORD", ""),
        MAIL_FROM=os.environ.get("BLOOM_MAIL_FROM"),
        MAIL_USE_TLS=os.environ.get("BLOOM_MAIL_USE_TLS", "1").strip().lower()
        in {"1", "true", "yes", "on"},
        PUBLIC_BASE_URL=(os.getenv("BLOOM_PUBLIC_BASE_URL") or os.getenv("RENDER_EXTERNAL_URL", "")).rstrip("/"),
        TIMEZONE=os.environ.get("BLOOM_TIMEZONE", "Asia/Kolkata"),
        OPENAI_API_KEY=openai_key,
        OPENAI_MODEL=os.environ.get("BLOOM_AI_MODEL", "gpt-4o-mini"),
        GEMINI_API_KEY=gemini_key,
        GEMINI_MODEL=os.environ.get("BLOOM_GEMINI_MODEL", "gemini-3.5-flash-lite"),
        ROBO_API_URL=robo_api_url,
        AI_PROVIDER=configured_provider,
        OLLAMA_MODEL=os.environ.get("BLOOM_OLLAMA_MODEL", ai_config.get("ollama_model", "qwen3:4b")),
    )
    app.config.update(config)
    if app.config["AI_PROVIDER"] not in {"openai", "gemini", "robo", "ollama", "disabled"}:
        raise ValueError("BLOOM_AI_PROVIDER must be openai, gemini, robo, ollama or disabled")

    init_db(app)
    app.register_blueprint(auth_bp)
    app.register_blueprint(notes_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(skills_bp)
    app.register_blueprint(study_bp)
    app.register_blueprint(revision_bp)
    app.register_blueprint(robo_bp)

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        if getattr(g, "user", None) is not None and request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/")
    def home():
        return render_template("index.html")

    @app.get("/healthz")
    def healthz():
        return jsonify({"status": "ok", "provider": app.config["AI_PROVIDER"]})

    @app.get("/service-worker.js")
    def service_worker():
        response = send_from_directory(app.static_folder, "service-worker.js", mimetype="application/javascript")
        response.headers["Service-Worker-Allowed"] = "/"
        response.headers["Cache-Control"] = "no-cache"
        return response

    return app


if __name__ == "__main__":
    app = create_app({"TEMPLATES_AUTO_RELOAD": True})
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "5000")),
        debug=app.config["DEBUG"],
    )
