"""TeamSpace projects, membership, assigned work, and progress routes."""

import sqlite3
from datetime import date, datetime

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from auth import login_required
from database import get_db


projects_bp = Blueprint("projects", __name__, url_prefix="/projects")
TASK_STATUSES = {"pending", "in_progress", "completed"}
TASK_PRIORITIES = {"low", "medium", "high", "urgent"}


def _project_member(project_id):
    return get_db().execute(
        """SELECT p.*, pm.role FROM projects p JOIN project_members pm
           ON pm.project_id = p.id WHERE p.id = ? AND pm.user_id = ?""",
        (project_id, g.user["id"]),
    ).fetchone()


def _parse_due(date_value, time_value=""):
    if not date_value:
        return "" if not time_value else None
    due_value = f"{date_value}T{time_value or '23:59'}"
    try:
        datetime.fromisoformat(due_value)
    except ValueError:
        return None
    return due_value


@projects_bp.get("/")
@login_required
def index():
    projects = get_db().execute(
        """SELECT p.id, p.title, p.description, p.due_date, p.is_complete,
                  owner.name AS owner_name, COUNT(t.id) AS task_count,
                  SUM(CASE WHEN t.status = 'completed' THEN 1 ELSE 0 END) AS completed_count
           FROM projects p
           JOIN project_members pm ON pm.project_id = p.id AND pm.user_id = ?
           JOIN users owner ON owner.id = p.owner_id
           LEFT JOIN tasks t ON t.project_id = p.id
           GROUP BY p.id ORDER BY p.is_complete ASC,
                    CASE WHEN p.due_date = '' THEN 1 ELSE 0 END, p.due_date ASC, p.id DESC""",
        (g.user["id"],),
    ).fetchall()
    return render_template("projects.html", projects=projects)


@projects_bp.get("/<int:project_id>")
@login_required
def detail(project_id):
    project = _project_member(project_id)
    if project is None:
        abort(404)
    db = get_db()
    members = db.execute(
        """SELECT u.id, u.name, u.email, pm.role FROM project_members pm
           JOIN users u ON u.id = pm.user_id WHERE pm.project_id = ?
           ORDER BY CASE pm.role WHEN 'owner' THEN 0 ELSE 1 END, u.name COLLATE NOCASE""",
        (project_id,),
    ).fetchall()
    tasks = db.execute(
        """SELECT t.id, t.title, t.status, t.priority, t.due_at, t.owner_id AS creator_id,
                  t.estimated_minutes, t.assigned_to, creator.name AS creator_name,
                  assignee.name AS assignee_name
           FROM tasks t JOIN users creator ON creator.id = t.owner_id
           LEFT JOIN users assignee ON assignee.id = t.assigned_to
           WHERE t.project_id = ?
           ORDER BY CASE t.status WHEN 'completed' THEN 2 WHEN 'in_progress' THEN 1 ELSE 0 END,
                    CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
                    t.due_at ASC, t.id DESC""",
        (project_id,),
    ).fetchall()
    counts = db.execute(
        """SELECT u.id, u.name, COUNT(t.id) AS assigned_count,
                  SUM(CASE WHEN t.status = 'completed' THEN 1 ELSE 0 END) AS completed_count
           FROM project_members pm JOIN users u ON u.id = pm.user_id
           LEFT JOIN tasks t ON t.project_id = pm.project_id AND t.assigned_to = u.id
           WHERE pm.project_id = ? GROUP BY u.id ORDER BY u.name COLLATE NOCASE""",
        (project_id,),
    ).fetchall()
    return render_template(
        "project_detail.html", project=project, members=members, tasks=tasks,
        contributions=counts, statuses=sorted(TASK_STATUSES),
    )


@projects_bp.post("/add")
@login_required
def add():
    title = request.form.get("title", "").strip()[:160]
    description = request.form.get("description", "").strip()[:1000]
    due_date = request.form.get("due_date", "").strip()
    if not title:
        flash("Add a project name first.", "error")
        return redirect(url_for("projects.index"))
    if due_date:
        try:
            date.fromisoformat(due_date)
        except ValueError:
            flash("Choose a valid project deadline.", "error")
            return redirect(url_for("projects.index"))

    db = get_db()
    cursor = db.execute(
        "INSERT INTO projects (owner_id, title, description, due_date) VALUES (?, ?, ?, ?)",
        (g.user["id"], title, description, due_date),
    )
    project_id = cursor.lastrowid
    db.execute(
        "INSERT INTO project_members (project_id, user_id, role, invited_by) VALUES (?, ?, 'owner', ?)",
        (project_id, g.user["id"], g.user["id"]),
    )
    db.commit()
    flash("Project created. Add classmates to collaborate.", "success")
    return redirect(url_for("projects.detail", project_id=project_id))


@projects_bp.post("/<int:project_id>/members/add")
@login_required
def add_member(project_id):
    project = _project_member(project_id)
    if project is None or project["role"] != "owner":
        abort(404)
    email = request.form.get("email", "").strip().lower()
    user = get_db().execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
    if user is None:
        flash("That email does not have a BLOOM account yet. Ask them to register first.", "error")
    elif user["id"] == g.user["id"]:
        flash("You are already the project owner.", "error")
    else:
        try:
            get_db().execute(
                "INSERT INTO project_members (project_id, user_id, role, invited_by) VALUES (?, ?, 'member', ?)",
                (project_id, user["id"], g.user["id"]),
            )
            get_db().commit()
            flash("Classmate added to the project.", "success")
        except sqlite3.IntegrityError:
            flash("That classmate is already a project member.", "error")
    return redirect(url_for("projects.detail", project_id=project_id))


@projects_bp.post("/<int:project_id>/members/<int:user_id>/remove")
@login_required
def remove_member(project_id, user_id):
    project = _project_member(project_id)
    if project is None:
        abort(404)
    if project["role"] != "owner" and user_id != g.user["id"]:
        abort(404)
    if user_id == project["owner_id"]:
        flash("The project owner cannot leave before transferring ownership.", "error")
    else:
        get_db().execute(
            "DELETE FROM study_sessions WHERE owner_id = ? AND task_id IN "
            "(SELECT id FROM tasks WHERE project_id = ? AND (owner_id = ? OR assigned_to = ?))",
            (user_id, project_id, user_id, user_id),
        )
        get_db().execute(
            "UPDATE reminders SET status = 'canceled' WHERE task_id IN "
            "(SELECT id FROM tasks WHERE project_id = ? AND (owner_id = ? OR assigned_to = ?)) AND status = 'pending'",
            (project_id, user_id, user_id),
        )
        get_db().execute(
            "DELETE FROM project_members WHERE project_id = ? AND user_id = ?",
            (project_id, user_id),
        )
        get_db().execute(
            "UPDATE tasks SET assigned_to = NULL WHERE project_id = ? AND assigned_to = ?",
            (project_id, user_id),
        )
        get_db().commit()
        flash("Project member removed.", "success")
    if user_id == g.user["id"] and user_id != project["owner_id"]:
        return redirect(url_for("projects.index"))
    return redirect(url_for("projects.detail", project_id=project_id))


@projects_bp.post("/<int:project_id>/tasks/add")
@login_required
def add_task(project_id):
    project = _project_member(project_id)
    if project is None:
        abort(404)
    title = request.form.get("title", "").strip()[:160]
    due_at = _parse_due(request.form.get("due_date", "").strip(), request.form.get("due_time", "").strip())
    priority = request.form.get("priority", "medium")
    raw_duration = request.form.get("estimated_minutes", "30")
    raw_assignee = request.form.get("assigned_to", "")
    raw_reminder = request.form.get("remind_at", "").strip()
    reminder_channel = request.form.get("reminder_channel", "in_app")
    try:
        duration = int(raw_duration)
    except ValueError:
        duration = 0
    if not title:
        flash("Add a task name first.", "error")
    elif due_at is None:
        flash("Choose a valid task deadline.", "error")
    elif priority not in TASK_PRIORITIES or not 5 <= duration <= 480:
        flash("Choose a valid priority and estimated duration.", "error")
    elif reminder_channel not in {"in_app", "email"}:
        flash("Choose a valid reminder type.", "error")
    else:
        assigned_to = None
        if raw_assignee:
            try:
                assigned_to = int(raw_assignee)
            except ValueError:
                assigned_to = -1
            if not get_db().execute(
                "SELECT 1 FROM project_members WHERE project_id = ? AND user_id = ?",
                (project_id, assigned_to),
            ).fetchone():
                flash("Tasks can only be assigned to a project member.", "error")
                return redirect(url_for("projects.detail", project_id=project_id))
        reminder_at = ""
        if raw_reminder:
            try:
                parsed_reminder = datetime.fromisoformat(raw_reminder)
            except ValueError:
                flash("Choose a valid reminder date and time.", "error")
                return redirect(url_for("projects.detail", project_id=project_id))
            if due_at and parsed_reminder > datetime.fromisoformat(due_at):
                flash("Set the reminder before the task deadline.", "error")
                return redirect(url_for("projects.detail", project_id=project_id))
            reminder_at = parsed_reminder.isoformat(timespec="minutes")
        db = get_db()
        cursor = db.execute(
            """INSERT INTO tasks
               (owner_id, project_id, assigned_to, title, due_date, due_at,
                priority, estimated_minutes, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')""",
            (g.user["id"], project_id, assigned_to, title, due_at[:10] if due_at else "", due_at,
             priority, duration),
        )
        if reminder_at:
            db.execute(
                "INSERT INTO reminders (owner_id, task_id, remind_at, channel) VALUES (?, ?, ?, ?)",
                (assigned_to or g.user["id"], cursor.lastrowid, reminder_at, reminder_channel),
            )
        db.commit()
        flash("Task added to the project.", "success")
    return redirect(url_for("projects.detail", project_id=project_id))


@projects_bp.post("/<int:project_id>/tasks/<int:task_id>/status")
@login_required
def update_task_status(project_id, task_id):
    if _project_member(project_id) is None:
        abort(404)
    status = request.form.get("status", "")
    if status not in TASK_STATUSES:
        abort(400, description="Choose a valid task status.")
    db = get_db()
    task = db.execute(
        "SELECT assigned_to FROM tasks WHERE id = ? AND project_id = ?",
        (task_id, project_id),
    ).fetchone()
    if task is None:
        abort(404)
    membership = _project_member(project_id)
    if membership["role"] != "owner" and task["assigned_to"] not in (None, g.user["id"]):
        abort(404)
    db.execute(
        "UPDATE tasks SET status = ?, is_complete = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND project_id = ?",
        (status, 1 if status == "completed" else 0, task_id, project_id),
    )
    if status == "completed":
        db.execute("UPDATE study_sessions SET is_complete = 1 WHERE task_id = ? AND is_complete = 0", (task_id,))
        db.execute("UPDATE reminders SET status = 'canceled' WHERE task_id = ? AND status = 'pending'", (task_id,))
    db.commit()
    return redirect(url_for("projects.detail", project_id=project_id))


@projects_bp.post("/<int:project_id>/tasks/<int:task_id>/delete")
@login_required
def delete_task(project_id, task_id):
    project = _project_member(project_id)
    if project is None:
        abort(404)
    db = get_db()
    if project["role"] == "owner":
        cursor = db.execute("DELETE FROM tasks WHERE id = ? AND project_id = ?", (task_id, project_id))
    else:
        cursor = db.execute(
            "DELETE FROM tasks WHERE id = ? AND project_id = ? AND owner_id = ?",
            (task_id, project_id, g.user["id"]),
        )
    if cursor.rowcount == 0:
        abort(404)
    db.commit()
    flash("Project task deleted.", "success")
    return redirect(url_for("projects.detail", project_id=project_id))


@projects_bp.post("/<int:project_id>/toggle")
@login_required
def toggle(project_id):
    project = _project_member(project_id)
    if project is None or project["role"] != "owner":
        abort(404)
    complete = 0 if project["is_complete"] else 1
    get_db().execute("UPDATE projects SET is_complete = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (complete, project_id))
    get_db().commit()
    return redirect(url_for("projects.detail", project_id=project_id))


@projects_bp.post("/<int:project_id>/delete")
@login_required
def delete(project_id):
    project = _project_member(project_id)
    if project is None or project["role"] != "owner":
        abort(404)
    get_db().execute("DELETE FROM projects WHERE id = ?", (project_id,))
    get_db().commit()
    flash("Project deleted.", "success")
    return redirect(url_for("projects.index"))
