# BLOOM

BLOOM is a student productivity workspace built with Flask, SQLite, HTML, CSS and vanilla JavaScript. It brings study notes, deadlines, group projects, skill goals and study planning into one responsive application.

## Run locally on Windows

From the project folder in VS Code PowerShell:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
py app.py
```

Open `http://127.0.0.1:5000`. Stop the server with `Ctrl+C`. The SQLite file and local session key are created under `instance/` automatically. Existing earlier BLOOM databases are upgraded additively at startup; user, note, task and project rows are kept.

If activation is blocked, use `.venv\Scripts\python.exe -m pip install -r requirements.txt` and `.venv\Scripts\python.exe app.py`.

## Features

- **Account access:** registration, login, logout, hashed passwords, session-bound CSRF tokens, expiring single-use password reset links.
- **LearnSpace:** private uploads and downloads, file-content checks, search, semester/subject filters, bookmarks and recently accessed notes.
- **My Offline Notes:** explicitly save selected note files and metadata in this browser profile using IndexedDB. The root-scoped Service Worker caches only public shell assets and the offline page; private authenticated responses are not cached.
- **TeamSpace:** create projects, add registered BLOOM users as members, assign project tasks, track pending/in-progress/completed work and view contributions. Membership is checked on project and task operations.
- **Deadline Tracker:** add/edit/delete tasks with due date/time, priority, estimated duration, pending/in-progress/completed states, and Today/Upcoming/Overdue/Completed views.
- **Reminders:** in-app reminders and browser notifications while BLOOM is open; optional email reminders are delivered by a separate worker process.
- **SkillPath:** record proficiency, set dated learning goals and compare entered skills to a job description using a built-in rule-based skill list. No paid AI service is used.
- **Dashboard and My Day:** task/deadline counts, recent notes, bookmarks, project progress, skill progress and study sessions with quick actions.
- **Smart Study Planner:** schedules unfinished tasks by priority and deadline, splits long work into up-to-45-minute focus blocks with breaks, and can replace existing unfinished blocks when a new plan is saved. Focus timer and 5-minute break controls run in the browser.
- **Security basics:** parameterized SQL, foreign keys, ownership/membership checks, file size/type checks, safe storage keys, secure cookie defaults and no-store headers for authenticated responses.

Offline note files live only in the current browser profile and device; browser storage can be cleared. Push notifications while the browser is closed are not configured. Email reminders work while the app page is closed when the email worker and SMTP settings are running.

## Account recovery and email reminders

Copy `.env.example` as a reference and set environment variables in your shell or hosting provider. Configure `BLOOM_MAIL_SERVER`, `BLOOM_MAIL_PORT`, `BLOOM_MAIL_USERNAME`, `BLOOM_MAIL_PASSWORD`, `BLOOM_MAIL_FROM` and `BLOOM_MAIL_USE_TLS` for password recovery and email reminders. Set `BLOOM_PUBLIC_BASE_URL` to the public HTTPS site URL for reset links. Without a mail provider, the request form remains generic but email cannot be delivered.

Run the web app and the reminder worker as separate processes:

```powershell
py app.py
```

In a second terminal:

```powershell
py reminder_worker.py
```

Set `BLOOM_SECRET_KEY` to a long random value in production. If absent, local development stores and reuses a generated key in `instance/secret_key`. Set `BLOOM_DATABASE` to persistent storage when needed, `BLOOM_TIMEZONE` to the app's IANA timezone (defaults to `Asia/Kolkata`), `BLOOM_HTTPS=1` behind HTTPS, and keep `BLOOM_DEBUG` unset in production. Never commit `.env`, SQLite files, uploads or credentials.

## Bloomie study coach

### Local Ollama option (no OpenAI API key)

Install Ollama from https://ollama.com/download/windows and keep the Ollama app running.
Run `ollama pull qwen3:4b` once (about 2.5 GB), then `python setup_ollama.py`.
The setup command checks a real local reply before selecting Ollama in your private
`instance/ai_config.json`. Restart BLOOM with `python app.py` afterward.
Chat, goal plans and text revision use `http://127.0.0.1:11434/api/chat`; no OpenAI
credential is forwarded. Qwen3 is a text model: paste notes, use TXT/Markdown, or a
public text link for revision. Photo/PDF inputs show a text-only explanation.
Local generation, especially a 30-question revision pack, can take several minutes.
The model must run on the same computer as the Flask server.

`BLOOM_AI_PROVIDER=ollama` overrides the saved provider, and `BLOOM_OLLAMA_MODEL`
selects another installed text model. Set `BLOOM_AI_PROVIDER=openai` to use the
existing OpenAI setup again. No automatic fallback to a paid service is performed.

### OpenAI option

For a one-time local setup, create a key in your own account at https://platform.openai.com/api-keys, then run `python setup_ai.py`. Paste the key into the hidden terminal prompt. It is saved in `instance/ai_config.json`, which is excluded from Git. This file contains a plaintext credential: keep it private and do not share it with project downloads. Restart with `python app.py`. An explicitly configured nonempty `OPENAI_API_KEY` takes priority over this local file. The setup command tests the key and configured model with one short API request before saving; API usage may be billed. Failed checks leave the saved key unchanged. Run `python setup_ai.py --check` to test the configuration again without changing it. Incomplete keys are rejected locally. If OPENAI_API_KEY is already set, setup asks you to remove that override first.

The Study Planner includes a small animated robot that opens an AI chat for company/role preparation, study plans, notes and practice questions. It replies in the requested language. This first version suggests plans in chat; it does not save them automatically, browse live resources, or play voice explanations. Conversation context stays in page memory and clears on navigation or New chat. Messages are sent to OpenAI with response storage disabled; no private planner records are automatically shared.

Set `OPENAI_API_KEY` in the server environment before starting the app. Optionally set `BLOOM_AI_MODEL` (default `gpt-5.5`) to a Responses-compatible model available to your API account. API usage requires your own API account and billing. The key is never exposed to the browser. `.env.example` is a reference only; this app does not automatically load `.env` files. Restart the app after changing environment variables. If no key is configured, Bloomie shows an explicit setup message instead of simulated AI answers.

The planner also includes a goal-to-plan form: enter a goal, start date, 1–14 days and 15–120 minutes per day. Bloomie generates one flexible session per day. Review the preview and click **Add to my planner** to save. Existing sessions are preserved; repeated saves of the same preview are idempotent. Previews expire after 24 hours or when the start date passes. Saved sessions use the existing dashboard completion controls. Goal text is sent to OpenAI, while validated previews are stored privately in SQLite.

The adapter uses the [OpenAI Responses API](https://developers.openai.com/api/docs/guides/text). Tests mock the upstream service; a live response requires configured credentials.

## Revision with Bloomie

Open **Revision session** in the sidebar or **Revise a photo, PDF or study link** in Bloomie's chat. Choose one source: a PDF/photo (PNG, JPG or WebP), UTF-8 TXT/Markdown file, public HTTPS link, or pasted notes. Files are limited to 8 MB and text to 40,000 characters. Other document formats can be exported to PDF; for videos, paste a transcript. Login-protected pages and pages that require JavaScript may need an upload or pasted text instead.

Bloomie generates a summary, key points, an ordered flowchart, a concept map and questions with revealable answers in your preferred language. **Download notes** exports the pack as a text file. Results and uploaded material are not saved by BLOOM and clear when you leave; submitted material is sent to OpenAI with response storage disabled. The configured model must support image/PDF inputs and JSON output. A working API key and API billing are required, using the same setup as the existing coach.

Public-link retrieval permits HTTPS on port 443, checks every redirect, rejects non-public IP addresses and pins the connection to the checked address. Revision tests mock the AI and network calls; they do not send private material or incur API charges.

## Running tests

Run the integration suite with:

```powershell
py -m unittest discover -s tests -v
```

The suite covers CSRF/authentication, password recovery, upload validation and private access, TeamSpace membership permissions, deadlines/reminders, SkillPath matching, study-plan splitting/saving, page rendering and upgrading a legacy database without losing rows.

## Deployment preparation

`wsgi.py` exposes the application for a production WSGI server. Choose a host that provides persistent storage for both the SQLite database and `instance/uploads/`, configure the environment variables above, and run `reminder_worker.py` as a background process if email reminders are needed. The exact production server and startup commands depend on the hosting provider; no cloud host or email account is configured in this repository.
