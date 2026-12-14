"""Deadline Tracker and My Day task management routes."""

from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, url_for

from auth import login_required
from database import get_db
from time_utils import local_now


tasks_bp = Blueprint("tasks", __name__, url_prefix="/tasks")
STATUSES = {"pending", "in_progress", "completed"}
PRIORITIES = {"low", "medium", "high", "urgent"}
VIEWS = {"all", "today", "upcoming", "overdue", "in_progress", "completed"}


def _can_manage(task):
    if task["project_id"] is None:
        return task["owner_id"] == g.user["id"]
    membership = get_db().execute(
        "SELECT role FROM project_members WHERE project_id = ? AND user_id = ?",
        (task["project_id"], g.user["id"]),
    ).fetchone()
    return bool(membership and (membership["role"] == "owner" or task["owner_id"] == g.user["id"]))


def _form_values(form):
    title = form.get("title", "").strip()[:160]
    due_date = form.get("due_date", "").strip()
    due_time = form.get("due_time", "").strip()
    if due_date:
        try:
            datetime.fromisoformat(f"{due_date}T{due_time or '23:59'}")
        except ValueError:
            return None, "Choose a valid due date and time."
        due_at = f"{due_date}T{due_time or '23:59'}"
    elif due_time:
        return None, "Choose a due date before adding a due time."
    else:
        due_at = ""
    priority = form.get("priority", "medium")
    raw_estimate = form.get("estimated_minutes", "30")
    try:
        estimate = int(raw_estimate)
    except ValueError:
        estimate = 0
    if not title:
        return None, "Add a task name first."
    if priority not in PRIORITIES or not 5 <= estimate <= 480:
        return None, "Choose a valid priority and estimated duration."
    raw_reminder = form.get("remind_at", "").strip()
    if raw_reminder:
        try:
            reminder_at = datetime.fromisoformat(raw_reminder)
        except ValueError:
            return None, "Choose a valid reminder date and time."
        if due_at and reminder_at > datetime.fromisoformat(due_at):
            return None, "Set the reminder before the task deadline."
    else:
        reminder_at = None
    channel = form.get("reminder_channel", "in_app")
    if channel not in {"in_app", "email"}:
        return None, "Choose a valid reminder type."
    return {
        "title": title,
        "due_at": due_at,
        "due_date": due_at[:10] if due_at else "",
        "priority": priority,
        "estimated_minutes": estimate,
        "reminder_at": reminder_at.isoformat(timespec="minutes") if reminder_at else "",
        "reminder_channel": channel,
    }, None


def _save_reminder(db, task_id, owner_id, values):
    db.execute(
        "UPDATE reminders SET status = 'canceled' WHERE task_id = ? AND status = 'pending'",
        (task_id,),
    )
    if values["reminder_at"]:
        db.execute(
            "INSERT INTO reminders (owner_id, task_id, remind_at, channel) VALUES (?, ?, ?, ?)",
            (owner_id, task_id, values["reminder_at"], values["reminder_channel"]),
        )


@tasks_bp.get("/")
@login_required
def index():
    view = request.args.get("view", "all")
    if view not in VIEWS:
        view = "all"
    current = local_now()
    today = current.date().isoformat()
    now = current.isoformat(timespec="minutes")
    conditions = [
        "((t.project_id IS NULL AND t.owner_id = ?) OR "
        "(t.project_id IS NOT NULL AND EXISTS "
        "(SELECT 1 FROM project_members access_pm WHERE access_pm.project_id = t.project_id AND access_pm.user_id = ?)))"
    ]
    params = [g.user["id"], g.user["id"]]
    filters = {
        "today": "t.status != 'completed' AND substr(t.due_at, 1, 10) = ?",
        "upcoming": "t.status != 'completed' AND t.due_at > ?",
        "overdue": "t.status != 'completed' AND t.due_at != '' AND t.due_at < ?",
        "in_progress": "t.status = 'in_progress'",
        "completed": "t.status = 'completed'",
    }
    if view in filters:
        conditions.append(filters[view])
        if view == "today":
            params.append(today)
        elif view == "upcoming":
            params.append(f"{today}T23:59")
        elif view == "overdue":
            params.append(now)
    tasks = get_db().execute(
        f"""SELECT t.id, t.owner_id, t.project_id, t.title, t.due_at, t.priority,
                   t.status, t.estimated_minutes, t.assigned_to, p.title AS project_title,
                   assignee.name AS assignee_name,
                   EXISTS (SELECT 1 FROM project_members pm WHERE pm.project_id = t.project_id
                           AND pm.user_id = ? AND pm.role = 'owner') AS can_manage
            FROM tasks t LEFT JOIN projects p ON p.id = t.project_id
            LEFT JOIN users assignee ON assignee.id = t.assigned_to
            WHERE {' AND '.join(conditions)}
            ORDER BY CASE t.status WHEN 'completed' THEN 3 WHEN 'in_progress' THEN 1 ELSE 0 END,
                     CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
                     CASE WHEN t.due_at = '' THEN 1 ELSE 0 END, t.due_at ASC, t.id DESC""",
        [g.user["id"], *params],
    ).fetchall()
    return render_template(
        "tasks.html", tasks=tasks, view=view, views=VIEWS,
        now_local=now,
    )


@tasks_bp.post("/add")
@login_required
def add():
    values, error = _form_values(request.form)
    if error:
        flash(error, "error")
        return redirect(url_for("auth.dashboard"))
    db = get_db()
    cursor = db.execute(
        """INSERT INTO tasks (owner_id, title, due_date, due_at, priority, estimated_minutes)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (g.user["id"], values["title"], values["due_date"], values["due_at"],
         values["priority"], values["estimated_minutes"]),
    )
    _save_reminder(db, cursor.lastrowid, g.user["id"], values)
    db.commit()
    flash("Task added to your deadlines.", "success")
    return redirect(url_for("auth.dashboard"))


@tasks_bp.route("/<int:task_id>/edit", methods=("GET", "POST"))
@login_required
def edit(task_id):
    db = get_db()
    task = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None or not _can_manage(task):
        abort(404)
    if request.method == "POST":
        values, error = _form_values(request.form)
        if error:
            flash(error, "error")
        else:
            db.execute(
                """UPDATE tasks SET title = ?, due_date = ?, due_at = ?, priority = ?,
                   estimated_minutes = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?""",
                (values["title"], values["due_date"], values["due_at"], values["priority"],
                 values["estimated_minutes"], task_id),
            )
            _save_reminder(db, task_id, g.user["id"], values)
            db.commit()
            flash("Task and reminder updated.", "success")
            return redirect(url_for("tasks.index"))
    reminder = db.execute(
        "SELECT remind_at, channel FROM reminders WHERE task_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    return render_template("task_edit.html", task=task, reminder=reminder)


@tasks_bp.post("/<int:task_id>/status")
@login_required
def update_status(task_id):
    status = request.form.get("status", "")
    if status not in STATUSES:
        abort(400, description="Choose a valid task status.")
    db = get_db()
    task = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        abort(404)
    if task["project_id"] is not None:
        project = db.execute(
            "SELECT role FROM project_members WHERE project_id = ? AND user_id = ?",
            (task["project_id"], g.user["id"]),
        ).fetchone()
        allowed = bool(project and (project["role"] == "owner" or task["assigned_to"] == g.user["id"] or task["owner_id"] == g.user["id"]))
    else:
        allowed = task["owner_id"] == g.user["id"]
    if not allowed:
        abort(404)
    db.execute(
        "UPDATE tasks SET status = ?, is_complete = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (status, 1 if status == "completed" else 0, task_id),
    )
    if status == "completed":
        db.execute("UPDATE study_sessions SET is_complete = 1 WHERE task_id = ? AND is_complete = 0", (task_id,))
        db.execute("UPDATE reminders SET status = 'canceled' WHERE task_id = ? AND status = 'pending'", (task_id,))
    db.commit()
    return redirect(url_for("tasks.index"))


@tasks_bp.post("/<int:task_id>/toggle")
@login_required
def toggle(task_id):
    db = get_db()
    task = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None:
        abort(404)
    if task["project_id"] is None:
        allowed = task["owner_id"] == g.user["id"]
    else:
        member = db.execute(
            "SELECT role FROM project_members WHERE project_id = ? AND user_id = ?",
            (task["project_id"], g.user["id"]),
        ).fetchone()
        allowed = bool(member and (
            member["role"] == "owner" or task["assigned_to"] == g.user["id"]
            or task["owner_id"] == g.user["id"]
        ))
    if not allowed:
        abort(404)
    status = "pending" if task["status"] == "completed" else "completed"
    db.execute(
        "UPDATE tasks SET status = ?, is_complete = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (status, 1 if status == "completed" else 0, task_id),
    )
    if status == "completed":
        db.execute("UPDATE study_sessions SET is_complete = 1 WHERE task_id = ? AND is_complete = 0", (task_id,))
        db.execute("UPDATE reminders SET status = 'canceled' WHERE task_id = ? AND status = 'pending'", (task_id,))
    db.commit()
    return redirect(url_for("auth.dashboard"))


@tasks_bp.post("/<int:task_id>/delete")
@login_required
def delete(task_id):
    db = get_db()
    task = db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if task is None or not _can_manage(task):
        abort(404)
    db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    db.commit()
    flash("Task deleted.", "success")
    return redirect(url_for("tasks.index"))


@tasks_bp.post("/plan/unfinished")
@login_required
def reschedule_unfinished():
    tomorrow = local_now().date() + timedelta(days=1)
    db = get_db()
    db.execute(
        """UPDATE tasks SET due_date = ?, due_at = ?, updated_at = CURRENT_TIMESTAMP
           WHERE owner_id = ? AND project_id IS NULL AND status != 'completed' AND due_at != '' AND due_at < ?""",
        (tomorrow.isoformat(), f"{tomorrow.isoformat()}T09:00", g.user["id"], local_now().isoformat(timespec="minutes")),
    )
    db.execute(
        """UPDATE reminders SET remind_at = ? WHERE status = 'pending' AND task_id IN
           (SELECT id FROM tasks WHERE owner_id = ? AND project_id IS NULL
             AND status != 'completed' AND due_at = ?)""",
        (f"{tomorrow.isoformat()}T08:00", g.user["id"], f"{tomorrow.isoformat()}T09:00"),
    )
    db.commit()
    flash("Overdue unfinished tasks moved to tomorrow at 9:00 AM. Priorities are unchanged.", "success")
    return redirect(url_for("tasks.index", view="overdue"))


@tasks_bp.get("/api/reminders/due")
@login_required
def due_reminders():
    now = local_now().isoformat(timespec="minutes")
    reminders = get_db().execute(
        """SELECT r.id, r.remind_at, t.title, t.due_at FROM reminders r
           JOIN tasks t ON t.id = r.task_id
           WHERE r.owner_id = ? AND r.channel = 'in_app' AND r.status = 'pending'
             AND r.remind_at <= ? AND t.status != 'completed'
           ORDER BY r.remind_at LIMIT 20""",
        (g.user["id"], now),
    ).fetchall()
    return jsonify([dict(row) for row in reminders])


@tasks_bp.post("/api/reminders/<int:reminder_id>/dismiss")
@login_required
def dismiss_reminder(reminder_id):
    cursor = get_db().execute(
        """UPDATE reminders SET status = 'sent', sent_at = ?
           WHERE id = ? AND owner_id = ? AND channel = 'in_app' AND status = 'pending'""",
        (local_now().isoformat(timespec="seconds"), reminder_id, g.user["id"]),
    )
    if cursor.rowcount == 0:
        abort(404)
    get_db().commit()
    return jsonify({"dismissed": True})
