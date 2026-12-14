"""Run once to configure Bloomie locally (supports Gemini or OpenAI keys without displaying them)."""

import argparse
import getpass
import json
import os
from pathlib import Path
from urllib.error import HTTPError

from flask import Flask
from study_coach import CoachUnavailable, ask_coach


def check_connection(key, model, provider, report=print):
    """Test the same adapter as the app without exposing provider error bodies."""
    if provider == "openai" and (not key.startswith("sk-") or len(key) < 30 or any(c.isspace() for c in key)):
        report("The OpenAI key looks incomplete. Copy the full secret key.")
        return False
    if provider == "gemini" and (key.startswith("sk-") or len(key) < 30 or any(c.isspace() for c in key)):
        report("The Gemini key looks incomplete. Copy the full API key.")
        return False

    app = Flask(__name__)
    if provider == "gemini":
        app.config.update(AI_PROVIDER="gemini", GEMINI_API_KEY=key, GEMINI_MODEL=model)
    else:
        app.config.update(AI_PROVIDER="openai", OPENAI_API_KEY=key, OPENAI_MODEL=model)

    report(f"Testing {provider} ({model}) with one short API request...")
    try:
        with app.app_context():
            ask_coach("Reply only with OK.", [])
    except CoachUnavailable as exc:
        cause = exc.__cause__
        status = cause.code if isinstance(cause, HTTPError) else None
        messages = {
            401: "API rejected this key. Create and copy a new complete secret key.",
            403: "Access denied. Check your API project's permissions and model access.",
            404: "Model unavailable. Check your model setting and account access.",
            429: "API quota or rate limit reached. Check billing/credits and retry.",
        }
        report(messages.get(status, "The API could not return a reply. Check your connection and try again. " + str(status or type(cause).__name__)))
        return False
    report("Connection successful: Bloomie received an AI reply.")
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Test existing configuration without changing it")
    parser.add_argument("--gemini", action="store_true")
    args = parser.parse_args()
    target = Path(__file__).resolve().parent / "instance" / "ai_config.json"

    if args.check:
        try:
            config = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
            gem_key = os.environ.get("GEMINI_API_KEY", "").strip()
            oai_key = os.environ.get("OPENAI_API_KEY", "").strip()
            key = gem_key or oai_key or str(config.get("api_key", "")).strip()
            provider = "gemini" if (gem_key or key.startswith("AIza") or config.get("provider") == "gemini") else "openai"
            model = os.environ.get("BLOOM_GEMINI_MODEL", "gemini-3.5-flash-lite") if provider == "gemini" else os.environ.get("BLOOM_AI_MODEL", "gpt-4o-mini")
        except (OSError, ValueError, AttributeError):
            print("Local configuration cannot be read. Run setup_ai.py again.")
            return 1
        return 0 if check_connection(key, model, provider) else 1

    target.parent.mkdir(parents=True, exist_ok=True)
    (target.parent / "setup.log").write_text("Waiting for key", encoding="utf-8")
    print("Gemini setup - paste your Google AI Studio API key. One test request will be sent to Google." if args.gemini else "Paste a Gemini or OpenAI API key.")
    key = getpass.getpass("Paste your API key (hidden), then press Enter: ").strip()
    provider = "gemini" if args.gemini or not key.startswith("sk-") else "openai"
    model = os.environ.get("BLOOM_GEMINI_MODEL", "gemini-3.5-flash-lite") if provider == "gemini" else os.environ.get("BLOOM_AI_MODEL", "gpt-4o-mini")

    status = target.parent / "setup.log"
    status.parent.mkdir(parents=True, exist_ok=True)
    def report(message):
        status.write_text(message, encoding="utf-8")
        print(message)
    if not check_connection(key, model, provider, report):
        print("Nothing was saved. Existing configuration is unchanged.")
        return 1

    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    try:
        temporary.write_text(json.dumps({"provider": provider, "api_key": key}), encoding="utf-8")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    print(f"Key saved locally ({provider}). Run python app.py and try Bloomie.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
