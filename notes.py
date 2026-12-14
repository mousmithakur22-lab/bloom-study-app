"""LearnSpace note upload, search, download, and bookmark routes."""

import sqlite3
import uuid
import zipfile
from zipfile import BadZipFile
from pathlib import Path

from flask import Blueprint, abort, current_app, flash, g, redirect, render_template, request, send_from_directory, url_for
from werkzeug.utils import secure_filename

from auth import login_required
from database import get_db


notes_bp = Blueprint("notes", __name__, url_prefix="/notes")
ALLOWED_EXTENSIONS = {"pdf", "txt", "docx", "pptx", "png", "jpg", "jpeg"}


def _has_allowed_extension(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def _has_allowed_content(uploaded_file, extension):
    """Check simple file signatures so a renamed executable is not accepted."""
    stream = uploaded_file.stream
    stream.seek(0)
    header = stream.read(8192)
    valid = False
    if extension == "pdf":
        valid = header.startswith(b"%PDF-")
    elif extension == "png":
        valid = header.startswith(b"\x89PNG\r\n\x1a\n")
    elif extension in {"jpg", "jpeg"}:
        valid = header.startswith(b"\xff\xd8\xff")
    elif extension == "txt":
        valid = b"\x00" not in header
    elif extension in {"docx", "pptx"}:
        stream.seek(0)
        try:
            with zipfile.ZipFile(stream) as archive:
                names = set(archive.namelist())
                required = "word/document.xml" if extension == "docx" else "ppt/presentation.xml"
                valid = "[Content_Types].xml" in names and required in names
        except (BadZipFile, OSError):
            valid = False
    stream.seek(0)
    return valid


@notes_bp.get("/")
@login_required
def index():
    search = request.args.get("q", "").strip()[:100]
    subject = request.args.get("subject", "").strip()[:80]
    semester = request.args.get("semester", "").strip()[:40]
    conditions = ["n.owner_id = ?"]
    values = [g.user["id"]]

    if search:
        conditions.append("(n.title LIKE ? OR n.subject LIKE ? OR n.unit LIKE ?)")
        pattern = f"%{search}%"
        values.extend([pattern, pattern, pattern])
    if subject:
        conditions.append("n.subject = ?")
        values.append(subject)
    if semester:
        conditions.append("n.semester = ?")
        values.append(semester)

    db = get_db()
    notes = db.execute(
        f"""
        SELECT n.id, n.title, n.subject, n.semester, n.unit,
               n.original_filename, n.created_at,
               EXISTS (
                   SELECT 1 FROM bookmarks b
                   WHERE b.note_id = n.id AND b.user_id = ?
               ) AS is_bookmarked
        FROM notes n
        WHERE {' AND '.join(conditions)}
        ORDER BY n.created_at DESC, n.id DESC
        """,
        [g.user["id"], *values],
    ).fetchall()
    subjects = db.execute(
        "SELECT DISTINCT subject FROM notes WHERE owner_id = ? ORDER BY subject",
        (g.user["id"],),
    ).fetchall()
    semesters = db.execute(
        "SELECT DISTINCT semester FROM notes WHERE owner_id = ? AND semester != '' ORDER BY semester",
        (g.user["id"],),
    ).fetchall()
    return render_template(
        "notes.html", notes=notes, subjects=subjects, semesters=semesters,
        search=search, selected_subject=subject, selected_semester=semester,
        offline_user_id=g.device_user,
    )


@notes_bp.post("/upload")
@login_required
def upload():
    title = request.form.get("title", "").strip()[:120]
    subject = request.form.get("subject", "").strip()[:80]
    semester = request.form.get("semester", "").strip()[:40]
    unit = request.form.get("unit", "").strip()[:80]
    uploaded_file = request.files.get("note_file")

    if not title or not subject:
        flash("Add a note title and subject first.", "error")
        return redirect(url_for("notes.index"))
    if uploaded_file is None or not uploaded_file.filename:
        flash("Choose a file to upload.", "error")
        return redirect(url_for("notes.index"))

    original_filename = secure_filename(uploaded_file.filename)
    if not original_filename or not _has_allowed_extension(original_filename):
        flash("Allowed file types: PDF, TXT, DOCX, PPTX, PNG and JPG.", "error")
        return redirect(url_for("notes.index"))

    extension = original_filename.rsplit(".", 1)[1].lower()
    if not _has_allowed_content(uploaded_file, extension):
        flash("The file contents do not match its extension. Choose a valid study file.", "error")
        return redirect(url_for("notes.index"))
    storage_key = f"{uuid.uuid4().hex}.{extension}"
    upload_dir = Path(current_app.instance_path) / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    destination = upload_dir / storage_key

    try:
        uploaded_file.save(destination)
        db = get_db()
        db.execute(
            """INSERT INTO notes
               (owner_id, title, subject, semester, unit, original_filename, storage_key)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (g.user["id"], title, subject, semester, unit, original_filename, storage_key),
        )
        db.commit()
    except (OSError, sqlite3.Error):
        destination.unlink(missing_ok=True)
        current_app.logger.exception("Could not store uploaded note")
        flash("The note could not be saved. Please try again.", "error")
        return redirect(url_for("notes.index"))

    flash("Note uploaded to your LearnSpace.", "success")
    return redirect(url_for("notes.index"))


@notes_bp.get("/<int:note_id>/download")
@login_required
def download(note_id):
    db = get_db()
    note = db.execute(
        "SELECT id, storage_key, original_filename FROM notes WHERE id = ? AND owner_id = ?",
        (note_id, g.user["id"]),
    ).fetchone()
    if note is None:
        abort(404)
    db.execute(
        """INSERT INTO note_access (user_id, note_id) VALUES (?, ?)
           ON CONFLICT(user_id, note_id) DO UPDATE SET
             accessed_at = CURRENT_TIMESTAMP, access_count = access_count + 1""",
        (g.user["id"], note_id),
    )
    db.commit()
    return send_from_directory(
        Path(current_app.instance_path) / "uploads",
        note["storage_key"],
        as_attachment=True,
        download_name=note["original_filename"],
    )


@notes_bp.post("/<int:note_id>/bookmark")
@login_required
def toggle_bookmark(note_id):
    db = get_db()
    note = db.execute(
        "SELECT id FROM notes WHERE id = ? AND owner_id = ?",
        (note_id, g.user["id"]),
    ).fetchone()
    if note is None:
        abort(404)

    saved = db.execute(
        "SELECT 1 FROM bookmarks WHERE user_id = ? AND note_id = ?",
        (g.user["id"], note_id),
    ).fetchone()
    if saved:
        db.execute("DELETE FROM bookmarks WHERE user_id = ? AND note_id = ?", (g.user["id"], note_id))
        flash("Bookmark removed.", "success")
    else:
        db.execute("INSERT INTO bookmarks (user_id, note_id) VALUES (?, ?)", (g.user["id"], note_id))
        flash("Note bookmarked.", "success")
    db.commit()
    return redirect(url_for("notes.index"))
