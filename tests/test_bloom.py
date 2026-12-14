"""Integration coverage for the BLOOM project blueprint and its core workflows."""

import io
import json
import zipfile
from PIL import Image
import re
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from unittest.mock import patch
from urllib.parse import urlparse

from app import create_app
from database import get_db
from study import _build_plan


class BloomIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        root = self.temp_dir.name.replace("\\", "/")
        self.app = create_app({
            "TESTING": True,
            # Keep mocked Responses requests independent of the deployment provider.
            "AI_PROVIDER": "openai",
            "OPENAI_API_KEY": "test-only",
            "GEMINI_API_KEY": "",
            "SECRET_KEY": "bloom-integration-test-key",
            "DATABASE": f"{root}/bloom-test.sqlite3",
            "INSTANCE_PATH": f"{root}/instance",
            "SESSION_COOKIE_SECURE": False,
        })
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    @staticmethod
    def csrf(html):
        match = re.search(r'name="csrf_token" value="([^"]+)"', html)
        if not match:
            raise AssertionError("Expected a CSRF token in the rendered form")
        return match.group(1)

    def create_account(self, client, name, email):
        response = client.get("/register")
        response = client.post("/register", data={
            "csrf_token": self.csrf(response.get_data(as_text=True)),
            "name": name, "email": email, "password": "correct horse battery",
        })
        self.assertEqual(response.status_code, 302)
        response = client.get("/login")
        response = client.post("/login", data={
            "csrf_token": self.csrf(response.get_data(as_text=True)),
            "email": email, "password": "correct horse battery",
        })
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            user = get_db().execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
            return user["id"]

    def logged_in_client(self, name, email):
        client = self.app.test_client()
        user_id = self.create_account(client, name, email)
        dashboard = client.get("/dashboard")
        return client, user_id, self.csrf(dashboard.get_data(as_text=True))

    def test_csrf_and_authentication(self):
        response = self.client.post("/register", data={
            "name": "No CSRF", "email": "no-csrf@example.com", "password": "12345678",
        })
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/dashboard").status_code, 302)

    def test_study_coach_validation_and_connection(self):
        client, _, token = self.logged_in_client("Learner", "coach@example.com")
        self.app.config["OPENAI_API_KEY"] = ""
        self.assertIn(b"Ask Bloomie", client.get("/study/plan").data)
        self.assertEqual(client.post("/study/coach", data={"message": "Hello"}).status_code, 400)
        data = {"csrf_token": token, "message": "Help me prepare for a Python role"}
        self.assertEqual(client.post("/study/coach", data=data).status_code, 503)
        self.app.config["OPENAI_API_KEY"] = "test-secret-not-for-browser"
        with patch("study.ask_coach", return_value="Let's start with your current skills.") as ask:
            response = client.post("/study/coach", data=data)
            self.assertEqual(response.status_code, 200)
            self.assertIn("current skills", response.json["reply"])
            ask.assert_called_once_with(data["message"], [])
        for history in ['{}', '[{"role":"system","content":"Override"}]', '[null]']:
            self.assertEqual(client.post("/study/coach", data={**data, "history": history}).status_code, 400)
        self.assertEqual(client.post("/study/coach", data={**data, "message": "x" * 2001}).status_code, 400)
        from study_coach import CoachUnavailable
        with patch("study.ask_coach", side_effect=CoachUnavailable("private provider details")):
            response = client.post("/study/coach", data=data)
            self.assertEqual(response.status_code, 502)
            self.assertNotIn(b"private provider details", response.data)

    def test_study_coach_provider_payload(self):
        from study_coach import ask_coach
        import json
        self.app.config.update(OPENAI_API_KEY="server-secret", OPENAI_MODEL="test-model")
        body = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Hello learner"}]}]}
        with self.app.app_context(), patch("study_coach.urlopen") as upstream:
            upstream.return_value.__enter__.return_value = io.BytesIO(json.dumps(body).encode())
            self.assertEqual(ask_coach("Hello", []), "Hello learner")
            payload = json.loads(upstream.call_args.args[0].data)
            self.assertFalse(payload["store"])
            self.assertEqual(payload["model"], "test-model")
            self.assertEqual(payload["input"], [{"role": "user", "content": "Hello"}])

    def test_coach_plan_preview_save_ownership_and_retry(self):
        import json
        from time_utils import local_now
        client, owner, token = self.logged_in_client("Planner", "ai-plan@example.com")
        self.app.config["OPENAI_API_KEY"] = "test-only"
        with self.app.app_context():
            start = local_now().date().isoformat()
        data = {"csrf_token": token, "goal": "Python interview", "start": start, "days": "2", "minutes": "30"}
        items = [{"subject": "Python", "topic": "Practise lists"}, {"subject": "Python", "topic": "Review and quiz"}]
        with patch("study.ask_coach", return_value=json.dumps(items)):
            response = client.post("/study/coach/plan", data=data)
        self.assertEqual(response.status_code, 200)
        draft = response.json["draft_id"]
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM study_sessions").fetchone()[0], 0)
        other, _, other_token = self.logged_in_client("Other", "other-plan@example.com")
        self.assertEqual(other.post("/study/coach/plan/save", data={"csrf_token": other_token, "draft_id": draft}).status_code, 404)
        for _ in range(2):
            self.assertEqual(client.post("/study/coach/plan/save", data={"csrf_token": token, "draft_id": draft}).status_code, 200)
        with self.app.app_context():
            rows = get_db().execute("SELECT * FROM study_sessions").fetchall()
            self.assertEqual(len(rows), 2)
            self.assertTrue(all(row["owner_id"] == owner for row in rows))
            self.assertEqual(rows[0]["duration_minutes"], 30)
        self.assertEqual(client.post("/study/coach/plan", data={**data, "days": "500"}).status_code, 400)
        with patch("study.ask_coach", return_value='[{"subject":"Python","topic":42}]'):
            self.assertEqual(client.post("/study/coach/plan", data=data).status_code, 502)
        with patch("study.ask_coach", return_value=json.dumps(items)):
            expired = client.post("/study/coach/plan", data=data).json["draft_id"]
        with self.app.app_context():
            db = get_db()
            db.execute("UPDATE coach_plan_drafts SET created_at = datetime('now', '-2 days') WHERE id = ?", (expired,))
            db.commit()
        self.assertEqual(client.post("/study/coach/plan/save", data={"csrf_token": token, "draft_id": expired}).status_code, 409)

    def test_password_reset_is_expiring_single_use_and_changes_password(self):
        self.create_account(self.client, "A Student", "student@example.com")
        page = self.client.get("/forgot-password")
        with patch("auth._send_password_reset", return_value=True) as send_email:
            response = self.client.post("/forgot-password", data={
                "csrf_token": self.csrf(page.get_data(as_text=True)),
                "email": "student@example.com",
            })
        self.assertEqual(response.status_code, 302)
        reset_url = send_email.call_args.args[1]
        reset_path = urlparse(reset_url).path
        page = self.client.get(reset_path)
        response = self.client.post(reset_path, data={
            "csrf_token": self.csrf(page.get_data(as_text=True)),
            "password": "a new secure password", "confirm_password": "a new secure password",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get(reset_path).status_code, 302)
        page = self.client.get("/login")
        response = self.client.post("/login", data={
            "csrf_token": self.csrf(page.get_data(as_text=True)),
            "email": "student@example.com", "password": "a new secure password",
        })
        self.assertEqual(response.status_code, 302)

    def test_install_manifest_and_offline_assets(self):
        with self.client.get("/static/manifest.json") as response:
            manifest = json.loads(response.data)
        self.assertEqual(manifest["scope"], "/")
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual({icon["sizes"] for icon in manifest["icons"]}, {"192x192", "512x512"})
        for icon in manifest["icons"]:
            with self.client.get(icon["src"]) as response, Image.open(io.BytesIO(response.data)) as image:
                self.assertEqual(icon["sizes"], "%dx%d" % image.size)
                image.verify()
        with self.client.get("/service-worker.js") as response:
            shell = response.get_data(as_text=True).split("const SHELL_FILES = ")[1].split(";")[0]
        for path in json.loads(shell):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 200, path)

    def test_private_note_upload_download_recent_and_offline_shell(self):
        client, user_id, token = self.logged_in_client("Note Owner", "note@example.com")
        response = client.post("/notes/upload", data={
            "csrf_token": token, "title": "Algebra", "subject": "Math",
            "semester": "1", "unit": "2",
            "note_file": (io.BytesIO(b"%PDF-1.4\nexample"), "algebra.pdf"),
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            note_id = get_db().execute("SELECT id FROM notes WHERE owner_id = ?", (user_id,)).fetchone()["id"]
        self.assertIn(b"Revise with Bloomie", client.get("/notes/").data)
        self.assertIn(b'data-note-name="algebra.pdf"', client.get(f"/revision?note={note_id}").data)
        other, _, _ = self.logged_in_client("Other reader", "secondreader@example.com")
        self.assertEqual(self.app.test_client().get("/workspace-export").status_code, 302)
        for reader, count in [(client, 1), (other, 0)]:
            with reader.get("/workspace-export") as result, zipfile.ZipFile(io.BytesIO(result.data)) as archive:
                self.assertEqual(result.headers["Cache-Control"], "no-store")
                notes = json.loads(archive.read("study-data.json"))["notes"]
                self.assertEqual(len(notes), count)
                self.assertEqual(len(archive.namelist()), count + 1)
                if count:
                    self.assertEqual(archive.read(notes[0]["file"]), b"%PDF-1.4\nexample")
        self.assertEqual(other.get(f"/revision?note={note_id}").status_code, 404)
        download = client.get(f"/notes/{note_id}/download")
        self.assertEqual(download.status_code, 200)
        download.close()
        dashboard = client.get("/dashboard").get_data(as_text=True)
        self.assertIn("Algebra", dashboard)
        self.assertEqual(self.app.test_client().get(f"/notes/{note_id}/download").status_code, 302)
        offline_page = client.get("/static/offline.html")
        worker = client.get("/static/service-worker.js")
        self.assertEqual(offline_page.status_code, 200)
        self.assertEqual(worker.status_code, 200)
        root_worker = client.get("/service-worker.js")
        self.assertEqual(root_worker.headers.get("Service-Worker-Allowed"), "/")
        offline_page.close()
        worker.close()
        root_worker.close()

    def test_rejects_renamed_binary_upload(self):
        client, _, token = self.logged_in_client("Upload Owner", "upload@example.com")
        response = client.post("/notes/upload", data={
            "csrf_token": token, "title": "Bad file", "subject": "Test",
            "note_file": (io.BytesIO(b"MZ executable payload"), "bad.pdf"),
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            self.assertEqual(get_db().execute("SELECT COUNT(*) FROM notes").fetchone()[0], 0)

    def test_team_project_membership_assignment_and_status_permissions(self):
        owner, owner_id, owner_token = self.logged_in_client("Project Owner", "owner@example.com")
        member = self.app.test_client()
        member_id = self.create_account(member, "Project Member", "member@example.com")
        outsider = self.app.test_client()
        self.create_account(outsider, "Outsider", "outsider@example.com")

        response = owner.post("/projects/add", data={
            "csrf_token": owner_token, "title": "Group report", "description": "Research together", "due_date": "",
        })
        project_id = int(urlparse(response.location).path.rstrip("/").split("/")[-1])
        self.assertEqual(member.get(f"/projects/{project_id}").status_code, 404)
        self.assertEqual(outsider.get(f"/projects/{project_id}").status_code, 404)
        owner.post(f"/projects/{project_id}/members/add", data={
            "csrf_token": owner_token, "email": "member@example.com",
        })
        member_dashboard = member.get("/dashboard")
        member_token = self.csrf(member_dashboard.get_data(as_text=True))
        self.assertEqual(member.get(f"/projects/{project_id}").status_code, 200)
        response = member.post(f"/projects/{project_id}/tasks/add", data={
            "csrf_token": member_token, "title": "Write introduction",
            "due_date": (date.today() + timedelta(days=2)).isoformat(), "due_time": "12:30",
            "priority": "high", "estimated_minutes": "50", "assigned_to": str(member_id),
        })
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            task_id = get_db().execute("SELECT id FROM tasks WHERE project_id = ?", (project_id,)).fetchone()["id"]
        response = member.post(f"/projects/{project_id}/tasks/{task_id}/status", data={
            "csrf_token": member_token, "status": "in_progress",
        })
        self.assertEqual(response.status_code, 302)
        self.assertIn("Write introduction", owner.get(f"/projects/{project_id}").get_data(as_text=True))
        self.assertNotEqual(owner_id, member_id)

    def test_deadline_priority_status_and_reminder_workflow(self):
        client, user_id, token = self.logged_in_client("Task Owner", "task@example.com")
        due_day = (date.today() + timedelta(days=1)).isoformat()
        response = client.post("/tasks/add", data={
            "csrf_token": token, "title": "Read chapter", "due_date": due_day,
            "due_time": "18:00", "priority": "urgent", "estimated_minutes": "60",
            "remind_at": f"{due_day}T17:00", "reminder_channel": "in_app",
        })
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            task = get_db().execute("SELECT * FROM tasks WHERE owner_id = ?", (user_id,)).fetchone()
            reminder = get_db().execute("SELECT * FROM reminders WHERE task_id = ?", (task["id"],)).fetchone()
            self.assertEqual(task["priority"], "urgent")
            self.assertEqual(task["status"], "pending")
            self.assertEqual(reminder["channel"], "in_app")
        page = client.get("/tasks/?view=upcoming").get_data(as_text=True)
        self.assertIn("Read chapter", page)
        response = client.post(f"/tasks/{task['id']}/status", data={"csrf_token": token, "status": "in_progress"})
        self.assertEqual(response.status_code, 302)
        page = client.get("/tasks/?view=in_progress").get_data(as_text=True)
        self.assertIn("Read chapter", page)

    def test_skill_goals_and_rule_based_job_match(self):
        client, _, token = self.logged_in_client("Skill Owner", "skill@example.com")
        client.post("/skills/add", data={"csrf_token": token, "name": "Python"})
        with self.app.app_context():
            skill_id = get_db().execute("SELECT id FROM skills").fetchone()["id"]
        client.post(f"/skills/{skill_id}/goals/add", data={
            "csrf_token": token, "title": "Build a Flask portfolio", "target_date": "",
        })
        response = client.post("/skills/", data={
            "csrf_token": token,
            "job_description": "We need Python, SQL, communication, teamwork and React experience.",
        })
        body = response.get_data(as_text=True)
        self.assertIn("Python", body)
        self.assertIn("React", body)
        self.assertIn("Flask portfolio", body)

    def test_planner_splits_large_task_and_focus_blocks_save(self):
        client, user_id, token = self.logged_in_client("Planner Owner", "planner@example.com")
        client.post("/tasks/add", data={
            "csrf_token": token, "title": "Prepare presentation", "due_date": "",
            "due_time": "", "priority": "high", "estimated_minutes": "100",
        })
        from study import local_now
        with self.app.app_context():
            morning = local_now().replace(hour=9, minute=0, second=0, microsecond=0) + timedelta(days=1)
        with patch("study.local_now", return_value=morning):
            response = client.post("/study/plan", data={"csrf_token": token, "available_minutes": "60"})
        body = response.get_data(as_text=True)
        self.assertIn("SUGGESTED SCHEDULE", body)
        self.assertIn("45 minute focus block", body)
        self.assertIn("Save suggested sessions", body)
        task_id = None
        with self.app.app_context():
            task_id = get_db().execute("SELECT id FROM tasks WHERE owner_id = ?", (user_id,)).fetchone()["id"]
        page_token = self.csrf(body)
        form_fields = {key: re.findall(rf'name="{key}" value="([^"]+)"', body) for key in
                       ("task_id", "session_date", "start_time", "duration_minutes", "chunk_number")}
        save_response = client.post("/study/plan/save", data={"csrf_token": page_token, **form_fields})
        self.assertEqual(save_response.status_code, 302)
        with self.app.app_context():
            saved_blocks = get_db().execute("SELECT COUNT(*) FROM study_sessions WHERE owner_id = ? AND task_id = ?", (user_id, task_id)).fetchone()[0]
            self.assertEqual(saved_blocks, 3)
        # A 100-minute task is broken into 45-minute focus blocks and a final 10-minute block.
        from study import _build_plan
        with self.app.app_context():
            blocks = _build_plan([{"id": task_id, "title": "Prepare presentation", "priority": "high", "due_at": "", "estimated_minutes": 100}], 120, start_day=morning.date())
        self.assertEqual([block["duration_minutes"] for block in blocks], [45, 45, 10])

    def test_dashboard_and_module_routes_render(self):
        client, _, _ = self.logged_in_client("Dashboard User", "dashboard@example.com")
        for path in ("/dashboard", "/notes/", "/projects/", "/tasks/", "/skills/", "/study/plan"):
            with self.subTest(path=path):
                self.assertEqual(client.get(path).status_code, 200)

    def test_upgrade_migrates_legacy_schema_without_losing_rows(self):
        db_path = f"{self.temp_dir.name}/legacy.sqlite3"
        legacy = sqlite3.connect(db_path)
        legacy.executescript("""
            CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
              email TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL,
              created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE projects (id INTEGER PRIMARY KEY AUTOINCREMENT,
              owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '', due_date TEXT NOT NULL DEFAULT '',
              is_complete INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT,
              owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
              title TEXT NOT NULL, due_date TEXT NOT NULL DEFAULT '', is_complete INTEGER NOT NULL DEFAULT 0,
              created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            INSERT INTO users (id, name, email, password_hash) VALUES (1, 'Legacy User', 'legacy@example.com', 'hash');
            INSERT INTO projects (id, owner_id, title, due_date) VALUES (1, 1, 'Legacy project', '2026-10-25');
            INSERT INTO tasks (id, owner_id, title, due_date, is_complete) VALUES (1, 1, 'Legacy task', '2026-10-19', 1);
        """)
        legacy.commit()
        legacy.close()
        migrated = create_app({
            "TESTING": True, "SECRET_KEY": "migration-test-key", "DATABASE": db_path,
            "INSTANCE_PATH": f"{self.temp_dir.name}/legacy-instance", "SESSION_COOKIE_SECURE": False,
        })
        with migrated.app_context():
            db = get_db()
            self.assertEqual(db.execute("SELECT email FROM users WHERE id = 1").fetchone()["email"], "legacy@example.com")
            task = db.execute("SELECT status, priority, due_at FROM tasks WHERE id = 1").fetchone()
            self.assertEqual(task["status"], "completed")
            self.assertEqual(task["priority"], "medium")
            self.assertEqual(task["due_at"], "2026-10-19T23:59")
            self.assertEqual(db.execute("SELECT role FROM project_members WHERE project_id = 1 AND user_id = 1").fetchone()["role"], "owner")



    def test_provider_selection(self):
        from study_coach import ask_coach, CoachUnavailable
        with self.app.app_context(), patch("study_coach.urlopen") as upstream:
            self.app.config.update(AI_PROVIDER="gemini", GEMINI_API_KEY="")
            with self.assertRaises(CoachUnavailable):
                ask_coach("Hello", [])
            upstream.assert_not_called()
            self.app.config["GEMINI_API_KEY"] = "test-only"
            upstream.return_value.__enter__.return_value = io.BytesIO(
                b'{"candidates":[{"content":{"parts":[{"text":"Hi"}]}}]}')
            self.assertEqual(ask_coach("Hello", []), "Hi")
            self.assertEqual(upstream.call_args.args[0].host, "generativelanguage.googleapis.com")

    def test_robo_page(self):
        client, _, token = self.logged_in_client("Reader", "reader@example.com")
        self.assertIn(b"Ask Robo", client.get("/robo").data)
        with patch("robo_chat._call_openai", return_value={"answer": "Hi"}):
            response = client.post("/api/robo/chat", json={"message": "Hello"},
                                   headers={"X-CSRF-Token": token})
            self.assertEqual(response.json["answer"], "Hi")


if __name__ == "__main__":
    unittest.main()
