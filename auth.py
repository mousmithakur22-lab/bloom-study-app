"""Registration, login, logout, and protected dashboard routes."""

import hmac
import json
import tempfile
import zipfile
from pathlib import Path
from flask import send_file
import hashlib
import secrets
import sqlite3
import smtplib
from functools import wraps
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import urlparse

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from database import get_db
from time_utils import local_now


auth_bp = Blueprint("auth", __name__)


def csrf_token():
    """Return a session-bound token used to protect form submissions."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


@auth_bp.app_context_processor
def inject_csrf_token():
    return {"csrf_token": csrf_token}


@auth_bp.before_app_request
def load_logged_in_user():
    """Load the current account once per request for templates and routes."""
    user_id = session.get("user_id")
    g.user = get_db().execute(
        "SELECT id, name, email FROM users WHERE id = ?", (user_id,)
    ).fetchone() if user_id is not None else None
    # Numeric IDs can be reused after an ephemeral database is reset.
    g.device_user = hmac.new(
        str(current_app.secret_key).encode(),
        f"device:{user_id}:{g.user['email']}".encode(), "sha256"
    ).hexdigest() if g.user else ""


@auth_bp.before_app_request
def protect_form_posts():
    """Reject form posts without a valid session CSRF token (supports X-CSRF-Token for JSON APIs)."""
    if request.method == "POST":
        sent_token = (
            request.form.get("csrf_token")
            or request.headers.get("X-CSRF-Token")
            or request.headers.get("X-CSRFToken")
            or ""
        )
        saved_token = session.get("csrf_token", "")

        if sent_token and saved_token and hmac.compare_digest(sent_token, saved_token):
            return

        # Allow same-origin JSON fetch to /api/robo/chat for logged-in sessions
        # when the client template doesn't attach an explicit X-CSRF-Token header.
        if request.path == "/api/robo/chat" and request.is_json and g.user is not None:
            origin = request.headers.get("Origin") or request.headers.get("Referer") or ""
            if not origin or urlparse(origin).netloc == request.host:
                return

        abort(400, description="This form expired. Reload the page and try again.")


def login_required(view):
    @wraps(view)
    def wrapped_view(**kwargs):
        if g.user is None:
            flash("Please log in to view your dashboard.", "error")
            return redirect(url_for("auth.login"))
        return view(**kwargs)
    return wrapped_view


def _send_password_reset(email, reset_url):
    """Send a single-use reset link using optional SMTP environment settings."""
    server = current_app.config.get("MAIL_SERVER")
    sender = current_app.config.get("MAIL_FROM")
    if not server or not sender:
        current_app.logger.warning("Password reset requested but SMTP is not configured")
        return False

    message = EmailMessage()
    message["Subject"] = "Reset your BLOOM password"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        "Use this link within 30 minutes to reset your BLOOM password:\n\n"
        f"{reset_url}\n\nIf you did not request this, you can ignore this email."
    )
    try:
        with smtplib.SMTP(server, current_app.config["MAIL_PORT"], timeout=15) as smtp:
            if current_app.config["MAIL_USE_TLS"]:
                smtp.starttls()
            username = current_app.config.get("MAIL_USERNAME")
            if username:
                smtp.login(username, current_app.config.get("MAIL_PASSWORD", ""))
            smtp.send_message(message)
    except (OSError, smtplib.SMTPException):
        current_app.logger.exception("Could not send password reset email")
        return False
    return True


@auth_bp.route("/register", methods=("GET", "POST"))
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        error = None

        if not name:
            error = "Please enter your name."
        elif len(name) > 80:
            error = "Name must be 80 characters or fewer."
        elif not email or len(email) > 254 or "@" not in email:
            error = "Please enter a valid email address."
        elif len(password) < 8:
            error = "Password must be at least 8 characters."
        elif len(password) > 128:
            error = "Password must be 128 characters or fewer."

        if error is None:
            try:
                get_db().execute(
                    "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                    (name, email, generate_password_hash(password)),
                )
                get_db().commit()
            except sqlite3.IntegrityError:
                error = "An account with that email already exists. Try logging in."
            else:
                flash("Account created. You can log in now.", "success")
                return redirect(url_for("auth.login"))

        flash(error, "error")
        return render_template("auth/register.html", name=name, email=email)

    return render_template("auth/register.html", name="", email="")


@auth_bp.route("/login", methods=("GET", "POST"))
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = get_db().execute(
            "SELECT id, name, email, password_hash FROM users WHERE email = ?", (email,)
        ).fetchone()

        if user is None or not check_password_hash(user["password_hash"], password):
            flash("Email or password is incorrect.", "error")
            return render_template("auth/login.html", email=email)

        session.clear()
        session["user_id"] = user["id"]
        session["csrf_token"] = secrets.token_urlsafe(32)
        flash(f"Welcome back, {user['name']}!", "success")
        return redirect(url_for("auth.dashboard"))

    return render_template("auth/login.html", email="")


@auth_bp.route("/forgot-password", methods=("GET", "POST"))
def forgot_password():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        flash("If an account exists for that address, a reset link will be sent.", "success")
        user = get_db().execute(
            "SELECT id, email FROM users WHERE email = ?", (email,)
        ).fetchone()
        if user:
            raw_token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
            now = datetime.now(timezone.utc)
            db = get_db()
            db.execute(
                "UPDATE password_resets SET used_at = ? WHERE user_id = ? AND used_at = ''",
                (now.isoformat(timespec="seconds"), user["id"]),
            )
            db.execute(
                "INSERT INTO password_resets (user_id, token_hash, expires_at) VALUES (?, ?, ?)",
                (user["id"], token_hash, (now + timedelta(minutes=30)).isoformat(timespec="seconds")),
            )
            db.commit()
            reset_path = url_for("auth.reset_password", token=raw_token)
            base_url = current_app.config.get("PUBLIC_BASE_URL")
            reset_url = f"{base_url}{reset_path}" if base_url else url_for(
                "auth.reset_password", token=raw_token, _external=True
            )
            _send_password_reset(user["email"], reset_url)
        return redirect(url_for("auth.login"))
    return render_template("auth/forgot_password.html")


@auth_bp.route("/reset-password/<token>", methods=("GET", "POST"))
def reset_password(token):
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    reset_row = get_db().execute(
        """SELECT id, user_id FROM password_resets
           WHERE token_hash = ? AND used_at = '' AND expires_at > ?""",
        (token_hash, now),
    ).fetchone()
    if reset_row is None:
        flash("This reset link is invalid or has expired. Request a new one.", "error")
        return redirect(url_for("auth.forgot_password"))

    if request.method == "POST":
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if len(password) < 8 or len(password) > 128:
            flash("Password must be between 8 and 128 characters.", "error")
        elif password != confirm:
            flash("The passwords do not match.", "error")
        else:
            db = get_db()
            db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?",
                (generate_password_hash(password), reset_row["user_id"]),
            )
            db.execute(
                "UPDATE password_resets SET used_at = ? WHERE user_id = ? AND used_at = ''",
                (now, reset_row["user_id"]),
            )
            db.commit()
            session.clear()
            flash("Password reset. You can log in with your new password.", "success")
            return redirect(url_for("auth.login"))
    return render_template("auth/reset_password.html")


@auth_bp.post("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))


@auth_bp.get("/workspace-export")
@login_required
def workspace_export():
    """Download only this account's study records and original note files."""
    uid = g.user["id"]
    db = get_db()
    data = {}
    for table in ("projects", "tasks", "skills", "study_sessions", "learning_goals", "reminders", "notes"):
        data[table] = [dict(row) for row in db.execute(
            f"SELECT * FROM {table} WHERE owner_id = ?", (uid,)
        )]
    folder = (Path(current_app.instance_path) / "uploads").resolve()
    output = tempfile.SpooledTemporaryFile(max_size=1024 * 1024)
    try:
        with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
            for note in data["notes"]:
                path = (folder / note.pop("storage_key")).resolve()
                if path.parent == folder and path.is_file():
                    name = f"notes/{note['id']}-{Path(note['original_filename']).name}"
                    archive.write(path, name)
                    note["file"] = name
                else:
                    note["file"] = "Original file unavailable"
            archive.writestr("study-data.json", json.dumps(data, ensure_ascii=False, indent=2))
        output.seek(0)
        return send_file(output, mimetype="application/zip", as_attachment=True,
                         download_name="BLOOM-study-data.zip", conditional=False)
    except Exception:
        output.close()
        raise


@auth_bp.get("/dashboard")
@login_required
def dashboard():
    db = get_db()
    user_id = g.user["id"]
    current = local_now()
    today = current.date().isoformat()
    now = current.isoformat(timespec="minutes")
    tasks = db.execute(
        """SELECT t.id, t.title, t.due_at, t.priority, t.status, t.estimated_minutes,
                  p.title AS project_title
           FROM tasks t LEFT JOIN projects p ON p.id = t.project_id
           WHERE (t.project_id IS NULL AND t.owner_id = ?) OR
                 (t.project_id IS NOT NULL AND EXISTS
                   (SELECT 1 FROM project_members pm WHERE pm.project_id = t.project_id
                    AND pm.user_id = ? AND (pm.role = 'owner' OR t.assigned_to = ?)))
           ORDER BY CASE t.status WHEN 'completed' THEN 3 WHEN 'in_progress' THEN 1 ELSE 0 END,
                    CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
                    CASE WHEN t.due_at = '' THEN 1 ELSE 0 END, t.due_at ASC, t.id DESC LIMIT 12""",
        (user_id, user_id, user_id),
    ).fetchall()
    projects = db.execute(
        """SELECT p.id, p.owner_id, p.title, p.description, p.due_date, p.is_complete,
                  owner.name AS owner_name, COUNT(t.id) AS task_count,
                  SUM(CASE WHEN t.status = 'completed' THEN 1 ELSE 0 END) AS completed_count
           FROM projects p JOIN project_members pm ON pm.project_id = p.id AND pm.user_id = ?
           JOIN users owner ON owner.id = p.owner_id LEFT JOIN tasks t ON t.project_id = p.id
           GROUP BY p.id ORDER BY p.is_complete ASC, p.due_date ASC, p.id DESC LIMIT 5""",
        (user_id,),
    ).fetchall()
    skills = db.execute(
        """SELECT s.id, s.name, s.level, COUNT(lg.id) AS goal_count,
                  SUM(CASE WHEN lg.progress = 100 THEN 1 ELSE 0 END) AS completed_goals
           FROM skills s LEFT JOIN learning_goals lg ON lg.skill_id = s.id AND lg.owner_id = s.owner_id
           WHERE s.owner_id = ? GROUP BY s.id ORDER BY s.name COLLATE NOCASE LIMIT 6""",
        (user_id,),
    ).fetchall()
    study_sessions = db.execute(
        """SELECT id, subject, topic, session_date, start_time, duration_minutes,
                  is_complete, task_id
           FROM study_sessions WHERE owner_id = ?
           ORDER BY is_complete ASC, session_date ASC, start_time ASC, id DESC LIMIT 10""",
        (user_id,),
    ).fetchall()
    recent_notes = db.execute(
        """SELECT n.id, n.title, n.subject, n.original_filename, na.accessed_at,
                  EXISTS (SELECT 1 FROM bookmarks b WHERE b.note_id = n.id AND b.user_id = ?) AS is_bookmarked
           FROM note_access na JOIN notes n ON n.id = na.note_id
           WHERE na.user_id = ? AND n.owner_id = ?
           ORDER BY na.accessed_at DESC LIMIT 5""",
        (user_id, user_id, user_id),
    ).fetchall()
    bookmarked_notes = db.execute(
        """SELECT n.id, n.title, n.subject, n.original_filename
           FROM bookmarks b JOIN notes n ON n.id = b.note_id
           WHERE b.user_id = ? AND n.owner_id = ? ORDER BY b.created_at DESC LIMIT 5""",
        (user_id, user_id),
    ).fetchall()
    summary = {
        "today": db.execute("""SELECT COUNT(*) FROM tasks t WHERE
            ((t.project_id IS NULL AND t.owner_id = ?) OR (t.project_id IS NOT NULL AND EXISTS
              (SELECT 1 FROM project_members pm WHERE pm.project_id = t.project_id AND pm.user_id = ?)))
            AND t.status != 'completed' AND substr(t.due_at, 1, 10) = ?""", (user_id, user_id, today)).fetchone()[0],
        "upcoming": db.execute("""SELECT COUNT(*) FROM tasks t WHERE
            ((t.project_id IS NULL AND t.owner_id = ?) OR (t.project_id IS NOT NULL AND EXISTS
              (SELECT 1 FROM project_members pm WHERE pm.project_id = t.project_id AND pm.user_id = ?)))
            AND t.status != 'completed' AND t.due_at > ?""", (user_id, user_id, f"{today}T23:59")).fetchone()[0],
        "overdue": db.execute("""SELECT COUNT(*) FROM tasks t WHERE
            ((t.project_id IS NULL AND t.owner_id = ?) OR (t.project_id IS NOT NULL AND EXISTS
              (SELECT 1 FROM project_members pm WHERE pm.project_id = t.project_id AND pm.user_id = ?)))
            AND t.status != 'completed' AND t.due_at != '' AND t.due_at < ?""", (user_id, user_id, now)).fetchone()[0],
        "completed": db.execute("""SELECT COUNT(*) FROM tasks t WHERE
            ((t.project_id IS NULL AND t.owner_id = ?) OR (t.project_id IS NOT NULL AND EXISTS
              (SELECT 1 FROM project_members pm WHERE pm.project_id = t.project_id AND pm.user_id = ?)))
            AND t.status = 'completed'""", (user_id, user_id)).fetchone()[0],
    }
    return render_template(
        "dashboard.html", user=g.user, tasks=tasks, projects=projects, skills=skills,
        study_sessions=study_sessions, recent_notes=recent_notes,
        bookmarked_notes=bookmarked_notes, summary=summary, today=today, now_local=now,
    )
