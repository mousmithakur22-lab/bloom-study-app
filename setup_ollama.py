"""Check local Ollama, then select it for Bloomie without an API key."""

import json
from pathlib import Path
from flask import Flask
from study_coach import request_response, CoachUnavailable


def main():
    app = Flask(__name__)
    app.config.update(AI_PROVIDER="ollama", OLLAMA_MODEL="qwen3:4b")
    print("Testing local Ollama (the first reply can take a few minutes)...", flush=True)
    try:
        with app.app_context():
            reply = request_response({"input": [{"role": "user", "content": "Reply only with OK."}],
                                      "max_output_tokens": 512})
    except CoachUnavailable:
        print("No local reply. Open Ollama and run: ollama pull qwen3:4b")
        return 1
    target = Path(__file__).resolve().parent / "instance" / "ai_config.json"
    config = json.loads(target.read_text(encoding="utf-8")) if target.exists() else {}
    if not isinstance(config, dict):
        raise ValueError("Local AI configuration must be an object")
    config.update(provider="ollama", ollama_model="qwen3:4b")
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(config), encoding="utf-8")
    temporary.replace(target)
    print("Local reply:", reply)
    print("Bloomie now uses Ollama. Restart BLOOM to apply the change.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
