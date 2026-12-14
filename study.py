"""Manual and priority-aware study planning routes."""

import calendar
import json
import secrets
from datetime import date, datetime, timedelta

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for, current_app, jsonify
from study_coach import request_response, ask_coach, CoachUnavailable, ai_configured

from auth import login_required
from database import get_db
from time_utils import local_now


study_bp = Blueprint("study", __name__, url_prefix="/study")
PRIORITY_ORDER = {"urgent": 0, "high": 1, "medium": 2, "low": 3}


@study_bp.post("/coach/plan")
@login_required
def coach_plan():
    goal = request.form.get("goal", "").strip()
    try:
        days = int(request.form.get("days", "7"))
        minutes = int(request.form.get("minutes", "30"))
        start = date.fromisoformat(request.form.get("start", ""))
        if (not 1 <= len(goal) <= 1000 or not 1 <= days <= 14
                or not 15 <= minutes <= 120 or not local_now().date() <= start
                <= local_now().date() + timedelta(days=365)):
            raise ValueError
    except ValueError:
        return jsonify(error="Enter a goal, 1–14 days, 15–120 minutes per day and a start date within the next year."), 400
    if not ai_configured():
        return jsonify(error="Bloomie AI is disabled or not configured."), 503
    prompt = (
        f"Create a study roadmap for this goal: {goal}\n"
        f"Return ONLY a JSON array of exactly {days} objects, one per day. "
        f"Each day has {minutes} minutes. Each object must have only subject "
        "(nonempty string, max 80 characters) and topic (specific learning task, "
        "nonempty string, max 120 characters). No markdown fences or other text. "
        "Include practice and revision. Do not claim sessions are saved."
    )
    basic = False
    try:
        if current_app.config["AI_PROVIDER"] == "gemini":
            schema = {"type": "array", "minItems": days, "maxItems": days,
                      "items": {"type": "object", "required": ["subject", "topic"],
                                "properties": {"subject": {"type": "string"}, "topic": {"type": "string"}}}}
            items = json.loads(request_response({
                "instructions": "Build a progressive daily study plan from foundations through practical application. Keep titles short.",
                "input": [{"role": "user", "content": prompt}],
                "max_output_tokens": 6000, "gemini_schema": schema}))
        else:
            items = json.loads(ask_coach(prompt, []))
        if not isinstance(items, list) or len(items) != days:
            raise ValueError
        sessions = []
        for offset, item in enumerate(items):
            if not isinstance(item, dict):
                raise ValueError
            for field, limit in (("subject", 80), ("topic", 120)):
                if not isinstance(item.get(field), str) or not 1 <= len(item[field].strip()) <= limit:
                    raise ValueError
            sessions.append({"subject": item["subject"].strip(), "topic": item["topic"].strip(),
                             "session_date": (start + timedelta(days=offset)).isoformat(),
                             "duration_minutes": minutes})
    except CoachUnavailable as exc:
        if exc.reason not in {"busy", "rate_limit", "connection"}:
            return jsonify(error="AI could not create this plan. Check provider access and try again."), 502
        basic = True
        steps = ["List the core concepts and explain the first one in your own words.",
                 "Work through a simple example and label each step.",
                 "Solve a practice problem without notes, then check your answer.",
                 "Compare two approaches and explain when each works.",
                 "Apply the idea to a harder example and record your mistakes.",
                 "Take a timed quiz and revisit the weakest area.",
                 "Teach the topic from memory and review any gaps."]
        sessions = [{"subject": goal[:80].strip(),
                     "topic": steps[i * 6 // max(1, days - 1)] if days > 1 else "Review the basics, solve an example, then test yourself.",
                     "session_date": (start + timedelta(days=i)).isoformat(), "duration_minutes": minutes}
                    for i in range(days)]
    except (ValueError, TypeError):
        return jsonify(error="Bloomie couldn't create a usable plan. Please try again with a clear goal."), 502
    draft_id = secrets.token_urlsafe(24)
    db = get_db()
    db.execute("DELETE FROM coach_plan_drafts WHERE saved = 0 AND created_at < datetime('now', '-1 day')")
    db.execute("INSERT INTO coach_plan_drafts (id, owner_id, sessions_json) VALUES (?, ?, ?)",
               (draft_id, g.user["id"], json.dumps(sessions)))
    db.commit()
    return jsonify(draft_id=draft_id, sessions=sessions, basic=basic)


@study_bp.post("/coach/plan/save")
@login_required
def save_coach_plan():
    db = get_db()
    # Serialize checking/consuming a draft so retries cannot insert it twice.
    with db:
        db.execute("BEGIN IMMEDIATE")
        draft = db.execute(
            "SELECT * FROM coach_plan_drafts WHERE id = ? AND owner_id = ?",
            (request.form.get("draft_id", ""), g.user["id"]),
        ).fetchone()
        if draft is None:
            return jsonify(error="This plan wasn't found. Generate a new preview."), 404
        if draft["saved"]:
            return jsonify(saved=True, already_saved=True, url=url_for("study.plan", _anchor="saved-sessions"))
        fresh = db.execute("SELECT 1 FROM coach_plan_drafts WHERE id = ? AND created_at >= datetime('now', '-1 day')",
                           (draft["id"],)).fetchone()
        sessions = json.loads(draft["sessions_json"])
        if not fresh or sessions[0]["session_date"] < local_now().date().isoformat():
            return jsonify(error="This preview has expired. Generate a new plan."), 409
        for item in sessions:
            db.execute(
                """INSERT INTO study_sessions (owner_id, subject, topic, session_date, duration_minutes)
                   VALUES (?, ?, ?, ?, ?)""",
                (g.user["id"], item["subject"], item["topic"], item["session_date"], item["duration_minutes"]),
            )
        db.execute("UPDATE coach_plan_drafts SET saved = 1 WHERE id = ?", (draft["id"],))
    return jsonify(saved=True, url=url_for("study.plan", _anchor="saved-sessions"))


@study_bp.post("/coach")
@login_required
def coach():
    message = request.form.get("message", "").strip()
    if not message or len(message) > 2000:
        return jsonify(error="Write a message of 1–2,000 characters."), 400
    raw_history = request.form.get("history", "[]")
    if len(raw_history) > 24000:
        return jsonify(error="Please start a new chat; this conversation is too long."), 400
    try:
        history = json.loads(raw_history)
        if not isinstance(history, list) or len(history) > 12:
            raise ValueError
        for item in history:
            if (not isinstance(item, dict) or item.get("role") not in {"user", "assistant"}
                    or not isinstance(item.get("content"), str)
                    or not 1 <= len(item["content"]) <= 6000):
                raise ValueError
        history = [{"role": item["role"], "content": item["content"]} for item in history]
    except (ValueError, TypeError):
        return jsonify(error="Please start a new chat; the conversation could not be read."), 400
    if not ai_configured():
        return jsonify(error="Bloomie AI is disabled or not configured."), 503
    try:
        level = request.form.get("level", "")
        if level in {"easy", "medium", "hard", "progressive"}:
            instruction = "easy, then medium, then hard" if level == "progressive" else level
            message = f"Teaching level: {instruction}. Respond in the language of the following question.\n{message}"
        reply = ask_coach(message, history)
    except CoachUnavailable as exc:
        if current_app.config.get("AI_PROVIDER") == "ollama":
            return jsonify(error="Bloomie couldn't get a local reply. Make sure Ollama is running and its model is downloaded, then try a shorter message."), 502
        return jsonify(error="I couldn't reach my AI service just now. Please try again shortly."), 502
    return jsonify(reply=reply)


def _pending_tasks():
    return get_db().execute(
        """SELECT id, title, priority, due_at, estimated_minutes
           FROM tasks WHERE status != 'completed'
             AND ((project_id IS NULL AND owner_id = ?) OR
                  (project_id IS NOT NULL AND assigned_to = ? AND EXISTS
                    (SELECT 1 FROM project_members pm WHERE pm.project_id = tasks.project_id AND pm.user_id = ?)))
           ORDER BY CASE priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1
                    WHEN 'medium' THEN 2 ELSE 3 END,
                    CASE WHEN due_at = '' THEN 1 ELSE 0 END, due_at ASC, id ASC""",
        (g.user["id"], g.user["id"], g.user["id"]),
    ).fetchall()



def _build_plan(tasks, minutes_per_day, start_day=None):
    """Build priority-ordered focus blocks within a 9 AM–10 PM window."""
    current = local_now()

    if not 15 <= minutes_per_day <= 720:
        return []

    today = start_day or current.date()

    if start_day is None:
        minute_of_day = max(
            9 * 60,
            ((current.hour * 60 + current.minute + 14) // 15) * 15,
        )
        if minute_of_day >= 22 * 60:
            today += timedelta(days=1)
            minute_of_day = 9 * 60
    else:
        minute_of_day = 9 * 60

    plan = []
    day_offset = 0
    remaining_today = minutes_per_day

    for task in tasks:
        try:
            remaining = max(5, int(task["estimated_minutes"] or 0))
        except (TypeError, ValueError):
            remaining = 5

        chunk = 1

        while remaining > 0 and day_offset < 21:
            clock_left = 22 * 60 - minute_of_day
            available = min(remaining_today, clock_left)

            if available < 5:
                day_offset += 1
                minute_of_day = 9 * 60
                remaining_today = minutes_per_day
                continue

            block_minutes = min(45, remaining, available)

            # Use 5-minute increments when a task needs another block.
            if block_minutes < remaining and block_minutes > 5:
                block_minutes -= block_minutes % 5

            if block_minutes < 5:
                day_offset += 1
                minute_of_day = 9 * 60
                remaining_today = minutes_per_day
                continue

            session_day = today + timedelta(days=day_offset)
            due_day = task["due_at"][:10] if task["due_at"] else ""

            plan.append({
                "task_id": task["id"],
                "task_title": task["title"],
                "subject": task["title"][:80],
                "topic": f"Focus block {chunk}",
                "session_date": session_day.isoformat(),
                "start_time": (
                    f"{minute_of_day // 60:02d}:"
                    f"{minute_of_day % 60:02d}"
                ),
                "duration_minutes": block_minutes,
                "chunk_number": chunk,
                "priority": task["priority"],
                "due_at": task["due_at"],
                "at_risk": bool(
                    due_day and session_day.isoformat() > due_day
                ),
            })

            remaining -= block_minutes
            remaining_today -= block_minutes
            minute_of_day += block_minutes
            chunk += 1

            if remaining > 0:
                if (
                    minute_of_day + 5 <= 22 * 60
                    and remaining_today >= 5
                ):
                    minute_of_day += 5
                    remaining_today -= 5
                else:
                    minute_of_day = 22 * 60

    return plan

@study_bp.route("/plan", methods=("GET", "POST"))
@login_required
def plan():
    suggested = []
    unplanned = []
    minutes = 120
    if request.method == "POST":
        try:
            minutes = int(request.form.get("available_minutes", "120"))
        except ValueError:
            minutes = 0
        if not 15 <= minutes <= 720:
            flash("Available study time must be from 15 to 720 minutes per day.", "error")
        else:
            pending = _pending_tasks()
            suggested = _build_plan(pending, minutes)
            scheduled_minutes = {}
            for block in suggested:
                scheduled_minutes[block["task_id"]] = scheduled_minutes.get(block["task_id"], 0) + block["duration_minutes"]
            unplanned = [
                {"title": task["title"], "minutes": max(0, task["estimated_minutes"] - scheduled_minutes.get(task["id"], 0))}
                for task in pending if task["estimated_minutes"] > scheduled_minutes.get(task["id"], 0)
            ]
            if not suggested:
                flash("There are no unfinished tasks to schedule.", "success")
    now = local_now()
    upcoming = get_db().execute(
        """SELECT subject, topic, session_date, duration_minutes FROM study_sessions
           WHERE owner_id = ? AND session_date >= ? AND is_complete = 0
           ORDER BY session_date, start_time, id""", (g.user["id"], now.date().isoformat())).fetchall()
    month_start = date(now.year, now.month, 1)
    last_day = calendar.monthrange(now.year, now.month)[1]
    month_label = month_start.strftime("%B %Y")
    month_sessions = get_db().execute(
        """SELECT id, subject, topic, session_date, start_time, duration_minutes, is_complete
           FROM study_sessions WHERE owner_id = ? AND session_date >= ? AND session_date <= ?
           ORDER BY session_date, start_time, id""",
        (g.user["id"], month_start.isoformat(), date(now.year, now.month, last_day).isoformat()),
    ).fetchall()
    by_day = {}
    for item in month_sessions:
        by_day.setdefault(item["session_date"], []).append(item)
    calendar_weeks = []
    for week in calendar.Calendar(firstweekday=0).monthdatescalendar(now.year, now.month):
        calendar_weeks.append([
            {"day": day, "in_month": day.month == now.month, "is_today": day == now.date(),
             "sessions": by_day.get(day.isoformat(), [])}
            for day in week
        ])
    task_board = get_db().execute(
        """SELECT t.id, t.title, t.status, t.priority, t.due_at, p.title AS project_title
           FROM tasks t LEFT JOIN projects p ON p.id = t.project_id
           WHERE (t.project_id IS NULL AND t.owner_id = ?) OR
                 (t.project_id IS NOT NULL AND t.assigned_to = ? AND EXISTS
                   (SELECT 1 FROM project_members pm WHERE pm.project_id = t.project_id AND pm.user_id = ?))
           ORDER BY CASE t.status WHEN 'pending' THEN 0 WHEN 'in_progress' THEN 1 ELSE 2 END,
                    CASE t.priority WHEN 'urgent' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END,
                    CASE WHEN t.due_at = '' THEN 1 ELSE 0 END, t.due_at, t.id DESC LIMIT 60""",
        (g.user["id"], g.user["id"], g.user["id"]),
    ).fetchall()
    return render_template(
        "study_plan.html", suggested=suggested, minutes=minutes, unplanned=unplanned,
        calendar_weeks=calendar_weeks, month_label=month_label, today=now.date(),
        upcoming=upcoming, task_board=task_board, month_session_count=len(month_sessions),
    )


@study_bp.post("/plan/save")
@login_required
def save_plan():
    task_ids = request.form.getlist("task_id")
    dates = request.form.getlist("session_date")
    times = request.form.getlist("start_time")
    durations = request.form.getlist("duration_minutes")
    chunks = request.form.getlist("chunk_number")
    if not task_ids or len(task_ids) > 100 or not (len(task_ids) == len(dates) == len(times) == len(durations) == len(chunks)):
        abort(400, description="The study plan is incomplete. Generate it again.")

    db = get_db()
    entries = []
    tasks_by_id = {}
    for task_id, session_date, start_time, duration, chunk_number in zip(task_ids, dates, times, durations, chunks):
        try:
            task_id = int(task_id)
            duration = int(duration)
            chunk_number = int(chunk_number)
            date.fromisoformat(session_date)
            datetime.strptime(start_time, "%H:%M")
        except ValueError:
            abort(400, description="The study plan contains invalid data.")
        if duration < 5 or duration > 45 or chunk_number < 1:
            abort(400, description="The study plan contains an invalid focus block.")
        task = db.execute(
            """SELECT id, title FROM tasks WHERE id = ? AND status != 'completed'
               AND ((project_id IS NULL AND owner_id = ?) OR
                    (project_id IS NOT NULL AND assigned_to = ? AND EXISTS
                     (SELECT 1 FROM project_members pm WHERE pm.project_id = tasks.project_id AND pm.user_id = ?)))""",
            (task_id, g.user["id"], g.user["id"], g.user["id"]),
        ).fetchone()
        if task is None:
            abort(404)
        tasks_by_id[task_id] = task
        entries.append((task_id, session_date, start_time, duration, chunk_number))

    for task_id in tasks_by_id:
        db.execute(
            "DELETE FROM study_sessions WHERE owner_id = ? AND task_id = ? AND is_complete = 0",
            (g.user["id"], task_id),
        )
    for task_id, session_date, start_time, duration, chunk_number in entries:
        db.execute(
            """INSERT INTO study_sessions
               (owner_id, task_id, subject, topic, session_date, start_time, duration_minutes, chunk_number)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (g.user["id"], task_id, tasks_by_id[task_id]["title"][:80], f"Focus block {chunk_number}",
             session_date, start_time, duration, chunk_number),
        )
    db.commit()
    flash("Your suggested focus blocks are on the Study Planner.", "success")
    return redirect(url_for("auth.dashboard"))


@study_bp.post("/add")
@login_required
def add():
    subject = request.form.get("subject", "").strip()[:80]
    topic = request.form.get("topic", "").strip()[:120]
    session_date = request.form.get("session_date", "").strip()
    start_time = request.form.get("start_time", "").strip()
    raw_duration = request.form.get("duration_minutes", "30")

    if not subject:
        flash("Add a subject for your study session.", "error")
        return redirect(url_for("auth.dashboard"))
    try:
        date.fromisoformat(session_date)
    except ValueError:
        flash("Choose a valid study date.", "error")
        return redirect(url_for("auth.dashboard"))
    if start_time:
        try:
            datetime.strptime(start_time, "%H:%M")
        except ValueError:
            flash("Choose a valid session start time.", "error")
            return redirect(url_for("auth.dashboard"))
    try:
        duration = int(raw_duration)
    except ValueError:
        duration = 0
    if duration < 5 or duration > 480:
        flash("Choose a session length from 5 to 480 minutes.", "error")
        return redirect(url_for("auth.dashboard"))

    db = get_db()
    db.execute(
        """INSERT INTO study_sessions
           (owner_id, subject, topic, session_date, start_time, duration_minutes)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (g.user["id"], subject, topic, session_date, start_time, duration),
    )
    db.commit()
    flash("Study session scheduled.", "success")
    return redirect(url_for("auth.dashboard"))


@study_bp.post("/<int:session_id>/toggle")
@login_required
def toggle(session_id):
    db = get_db()
    session = db.execute(
        "SELECT is_complete, task_id FROM study_sessions WHERE id = ? AND owner_id = ?",
        (session_id, g.user["id"]),
    ).fetchone()
    if session is None:
        abort(404)
    if session["task_id"] is not None:
        task = db.execute("SELECT owner_id, project_id, assigned_to FROM tasks WHERE id = ?", (session["task_id"],)).fetchone()
        if task is None:
            abort(404)
        if task["project_id"] is None:
            allowed = task["owner_id"] == g.user["id"]
        else:
            membership = db.execute(
                "SELECT role FROM project_members WHERE project_id = ? AND user_id = ?",
                (task["project_id"], g.user["id"]),
            ).fetchone()
            allowed = bool(membership and task["assigned_to"] == g.user["id"])
        if not allowed:
            abort(404)
    db.execute(
        "UPDATE study_sessions SET is_complete = ? WHERE id = ? AND owner_id = ?",
        (0 if session["is_complete"] else 1, session_id, g.user["id"]),
    )
    if not session["is_complete"] and session["task_id"] is not None:
        remaining = db.execute(
            "SELECT COUNT(*) FROM study_sessions WHERE owner_id = ? AND task_id = ? AND is_complete = 0 AND id != ?",
            (g.user["id"], session["task_id"], session_id),
        ).fetchone()[0]
        if remaining == 0:
            db.execute(
                "UPDATE tasks SET status = 'completed', is_complete = 1, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND (owner_id = ? OR assigned_to = ?)",
                (session["task_id"], g.user["id"], g.user["id"]),
            )
            db.execute(
                "UPDATE reminders SET status = 'canceled' WHERE task_id = ? AND status = 'pending'",
                (session["task_id"],),
            )
    db.commit()
    return redirect(url_for("auth.dashboard"))


@study_bp.post("/<int:session_id>/delete")
@login_required
def delete(session_id):
    db = get_db()
    cursor = db.execute(
        "DELETE FROM study_sessions WHERE id = ? AND owner_id = ?",
        (session_id, g.user["id"]),
    )
    if cursor.rowcount == 0:
        abort(404)
    db.commit()
    flash("Study session removed.", "success")
    return redirect(url_for("auth.dashboard"))
