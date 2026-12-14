"""SkillPath proficiency, learning goals, and rule-based job matching."""

import re
import sqlite3
from datetime import date

from flask import Blueprint, abort, flash, g, redirect, render_template, request, url_for

from auth import login_required
from database import get_db


skills_bp = Blueprint("skills", __name__, url_prefix="/skills")
SKILL_CATALOG = {
    "Python": ("python",), "Java": ("java",), "JavaScript": ("javascript", "js"),
    "HTML": ("html", "html5"), "CSS": ("css", "css3"), "SQL": ("sql",),
    "Flask": ("flask",), "React": ("react",), "Git": ("git", "github"),
    "Excel": ("excel", "spreadsheets"), "Data analysis": ("data analysis", "data analytics"),
    "Machine learning": ("machine learning", "ml"), "Communication": ("communication", "written communication", "verbal communication"),
    "Teamwork": ("teamwork", "collaboration", "team player"), "Project management": ("project management", "project coordination"),
    "Problem solving": ("problem solving", "analytical thinking"), "Public speaking": ("public speaking", "presentation skills"),
}


def _contains_phrase(text, phrase):
    return bool(re.search(r"(?<!\w)" + re.escape(phrase.lower()) + r"(?!\w)", text.lower()))


def _match_job_description(description, skills):
    text = description.lower()
    entered = {skill["name"].strip().casefold(): skill["name"] for skill in skills}
    catalog_found = {}
    for name, aliases in SKILL_CATALOG.items():
        if any(_contains_phrase(text, alias) for alias in aliases):
            catalog_found[name.casefold()] = name

    detected = dict(catalog_found)
    for key, original_name in entered.items():
        if _contains_phrase(text, key):
            detected[key] = original_name
    present, missing = [], []
    for key, name in detected.items():
        if key in entered or any(alias in entered for alias in (x.casefold() for x in SKILL_CATALOG.get(name, ()))):
            present.append(name)
        else:
            missing.append(name)
    return sorted(set(present), key=str.casefold), sorted(set(missing), key=str.casefold)


@skills_bp.route("/", methods=("GET", "POST"))
@login_required
def index():
    db = get_db()
    skills = db.execute(
        "SELECT id, name, level FROM skills WHERE owner_id = ? ORDER BY name COLLATE NOCASE",
        (g.user["id"],),
    ).fetchall()
    goals = db.execute(
        """SELECT lg.*, s.name AS skill_name FROM learning_goals lg
           JOIN skills s ON s.id = lg.skill_id WHERE lg.owner_id = ?
           ORDER BY CASE WHEN lg.target_date = '' THEN 1 ELSE 0 END, lg.target_date ASC, lg.id DESC""",
        (g.user["id"],),
    ).fetchall()
    description = ""
    present = missing = None
    if request.method == "POST":
        description = request.form.get("job_description", "").strip()[:12000]
        if description:
            present, missing = _match_job_description(description, skills)
        else:
            flash("Paste a job description to compare skills.", "error")
    goals_by_skill = {skill["id"]: [] for skill in skills}
    for goal in goals:
        goals_by_skill.setdefault(goal["skill_id"], []).append(goal)
    return render_template(
        "skills.html", skills=skills, goals=goals, description=description,
        goals_by_skill=goals_by_skill, present=present, missing=missing,
    )


@skills_bp.post("/add")
@login_required
def add():
    name = request.form.get("name", "").strip()[:80]
    if not name:
        flash("Enter a skill name first.", "error")
        return redirect(url_for("skills.index"))
    try:
        db = get_db()
        db.execute("INSERT INTO skills (owner_id, name) VALUES (?, ?)", (g.user["id"], name))
        db.commit()
    except sqlite3.IntegrityError:
        flash("That skill is already on your list.", "error")
    else:
        flash("Skill added to your growth list.", "success")
    return redirect(url_for("skills.index"))


@skills_bp.post("/<int:skill_id>/level")
@login_required
def update_level(skill_id):
    try:
        level = int(request.form.get("level", ""))
    except ValueError:
        abort(400, description="Choose a skill level from 1 to 5.")
    if not 1 <= level <= 5:
        abort(400, description="Choose a skill level from 1 to 5.")
    db = get_db()
    cursor = db.execute("UPDATE skills SET level = ? WHERE id = ? AND owner_id = ?", (level, skill_id, g.user["id"]))
    if cursor.rowcount == 0:
        abort(404)
    db.commit()
    return redirect(url_for("skills.index"))


@skills_bp.post("/<int:skill_id>/goals/add")
@login_required
def add_goal(skill_id):
    db = get_db()
    skill = db.execute("SELECT id FROM skills WHERE id = ? AND owner_id = ?", (skill_id, g.user["id"])).fetchone()
    if skill is None:
        abort(404)
    title = request.form.get("title", "").strip()[:160]
    target_date = request.form.get("target_date", "").strip()
    if not title:
        flash("Add a learning goal first.", "error")
    elif target_date:
        try:
            date.fromisoformat(target_date)
        except ValueError:
            flash("Choose a valid goal date.", "error")
            return redirect(url_for("skills.index"))
        db.execute("INSERT INTO learning_goals (owner_id, skill_id, title, target_date) VALUES (?, ?, ?, ?)",
                   (g.user["id"], skill_id, title, target_date))
        db.commit()
        flash("Learning goal added.", "success")
    else:
        db.execute("INSERT INTO learning_goals (owner_id, skill_id, title) VALUES (?, ?, ?)",
                   (g.user["id"], skill_id, title))
        db.commit()
        flash("Learning goal added.", "success")
    return redirect(url_for("skills.index"))


@skills_bp.post("/goals/<int:goal_id>/progress")
@login_required
def update_goal_progress(goal_id):
    try:
        progress = int(request.form.get("progress", ""))
    except ValueError:
        abort(400, description="Goal progress must be between 0 and 100.")
    if not 0 <= progress <= 100:
        abort(400, description="Goal progress must be between 0 and 100.")
    cursor = get_db().execute(
        "UPDATE learning_goals SET progress = ? WHERE id = ? AND owner_id = ?",
        (progress, goal_id, g.user["id"]),
    )
    if cursor.rowcount == 0:
        abort(404)
    get_db().commit()
    return redirect(url_for("skills.index"))


@skills_bp.post("/goals/<int:goal_id>/delete")
@login_required
def delete_goal(goal_id):
    cursor = get_db().execute("DELETE FROM learning_goals WHERE id = ? AND owner_id = ?", (goal_id, g.user["id"]))
    if cursor.rowcount == 0:
        abort(404)
    get_db().commit()
    flash("Learning goal removed.", "success")
    return redirect(url_for("skills.index"))


@skills_bp.post("/<int:skill_id>/delete")
@login_required
def delete(skill_id):
    cursor = get_db().execute("DELETE FROM skills WHERE id = ? AND owner_id = ?", (skill_id, g.user["id"]))
    if cursor.rowcount == 0:
        abort(404)
    get_db().commit()
    flash("Skill and its learning goals removed.", "success")
    return redirect(url_for("skills.index"))
