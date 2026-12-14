"""Background email reminder delivery process.

Run alongside the web app with: python reminder_worker.py
"""

import smtplib
import time
from email.message import EmailMessage

from app import create_app
from database import get_db
from time_utils import local_now


POLL_SECONDS = 30


def send_due_emails(app):
    """Deliver due email reminders and mark successful sends in SQLite."""
    with app.app_context():
        db = get_db()
        now = local_now().isoformat(timespec="minutes")
        due = db.execute(
            """SELECT r.id AS reminder_id, r.remind_at, t.title, t.due_at,
                      u.email, u.name
               FROM reminders r JOIN tasks t ON t.id = r.task_id
               JOIN users u ON u.id = r.owner_id
               WHERE r.channel = 'email' AND r.status = 'pending'
                 AND r.remind_at <= ? AND t.status != 'completed'
               ORDER BY r.remind_at LIMIT 100""",
            (now,),
        ).fetchall()
        config = app.config
        if due and (not config.get("MAIL_SERVER") or not config.get("MAIL_FROM")):
            app.logger.warning("Email reminders are due but BLOOM_MAIL_SERVER/FROM are not configured")
            return 0

        sent = 0
        for reminder in due:
            message = EmailMessage()
            message["Subject"] = f"BLOOM reminder: {reminder['title']}"
            message["From"] = config["MAIL_FROM"]
            message["To"] = reminder["email"]
            deadline = reminder["due_at"].replace("T", " ") if reminder["due_at"] else "No deadline set"
            message.set_content(
                f"Hi {reminder['name']},\n\nThis is your BLOOM reminder for: {reminder['title']}\n"
                f"Deadline: {deadline}\n"
            )
            try:
                with smtplib.SMTP(config["MAIL_SERVER"], config["MAIL_PORT"], timeout=15) as smtp:
                    if config["MAIL_USE_TLS"]:
                        smtp.starttls()
                    if config.get("MAIL_USERNAME"):
                        smtp.login(config["MAIL_USERNAME"], config.get("MAIL_PASSWORD", ""))
                    smtp.send_message(message)
            except (OSError, smtplib.SMTPException):
                app.logger.exception("Failed to deliver reminder %s", reminder["reminder_id"])
                continue
            db.execute(
                "UPDATE reminders SET status = 'sent', sent_at = ? WHERE id = ? AND status = 'pending'",
                (local_now().isoformat(timespec="seconds"), reminder["reminder_id"]),
            )
            sent += 1
        db.commit()
        return sent


def main():
    app = create_app()
    app.logger.info("BLOOM reminder worker started; polling every %s seconds", POLL_SECONDS)
    while True:
        try:
            send_due_emails(app)
        except Exception:
            app.logger.exception("Reminder worker iteration failed")
        time.sleep(POLL_SECONDS)


if __name__ == "__main__":
    main()
