"""Unified Server-only AI adapter for BLOOM (supports Gemini multimodal, Bloomie Robo API, OpenAI, and Ollama)."""

import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from flask import current_app


INSTRUCTIONS = """You are Bloomie, BLOOM's small, friendly robot study coach.
Be warm, encouraging and concise, with occasional playful phrases or an emoji.
Avoid baby talk. Respond in the user's requested language, including Hinglish.
Teach academic and practical topics across subjects. For topic explanations, default to
a progression from easy to hard unless the student specifies a level. Start with
intuition, then a worked example, then a challenging application with reasoning.
Define unfamiliar terms, point out a common mistake and end with a practice question.
For a quick factual question answer directly. Follow the requested language and
level, and adapt follow-ups to the conversation. Be honest about uncertainty.
Help with target-company and role preparation, study roadmaps, daily planning,
clear topic notes, practice questions and revision. When a goal is unclear, ask
one or two useful questions about role, skills, deadline or daily available time.
Give practical next steps and adapt to the conversation. Use readable plain text.
You have no live browsing or access to the student's records. Never invent current
company hiring details, verified video links or claim to save tasks or schedules.
For YouTube resources suggest specific search phrases, clearly labelled as searches.
Plans in chat are suggestions. To save a plan, direct the student to the
"Create a plan I can save" link or "Your goal, one day at a time" form on this page.
That form generates a preview; the student must click "Add to my planner" to save.
Do not claim to provide voice playback. Never ask for passwords or API keys.
"""


class CoachUnavailable(Exception):
    """The upstream service did not return a usable answer."""

    def __init__(self, *args, reason=None):
        super().__init__(*args)
        self.reason = reason


def ai_configured():
    provider = current_app.config.get("AI_PROVIDER", "robo")
    if provider == "disabled":
        return False
    if provider == "ollama":
        return True
    setting = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY", "robo": "ROBO_API_URL"}[provider]
    return bool((current_app.config.get(setting) or "").strip())


def ask_coach(message, history):
    payload = {
        "model": current_app.config.get("OPENAI_MODEL", "gpt-4o-mini"),
        "instructions": INSTRUCTIONS,
        "input": history + [{"role": "user", "content": message}],
        "max_output_tokens": 3600,
        "store": False,
    }
    return request_response(payload)[:12000]


def request_response(payload):
    """Route AI requests cleanly across Gemini, Bloomie Robo API, OpenAI, or Ollama."""
    provider = current_app.config.get("AI_PROVIDER", "robo")
    if not ai_configured():
        raise CoachUnavailable(reason="disabled")
    if provider == "ollama":
        return request_ollama(payload)
    if provider == "gemini":
        return request_gemini(payload)
    if provider == "robo":
        return request_robo_api(payload)
    return request_openai(payload)


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _data_uri_to_inline_part(data_uri: str, fallback_mime: str):
    if not isinstance(data_uri, str) or ";base64," not in data_uri:
        return None
    header, b64 = data_uri.split(";base64,", 1)
    mime = header.replace("data:", "").strip() or fallback_mime
    return {"inlineData": {"mimeType": mime, "data": b64}}


def request_gemini(payload):
    """Call Google Gemini REST API directly using GEMINI_API_KEY (supports text, images, and PDFs)."""
    api_key = (current_app.config.get("GEMINI_API_KEY") or os.environ.get("GEMINI_API_KEY", "")).strip()
    if not api_key:
        raise CoachUnavailable(reason="authentication")

    model = current_app.config.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    contents = []
    for item in payload.get("input", []):
        role = "model" if str(item.get("role", "")).lower() in {"assistant", "model", "robo"} else "user"
        raw_content = item.get("content", "")
        parts = []
        if isinstance(raw_content, list):
            for part in raw_content:
                if not isinstance(part, dict):
                    continue
                ptype = part.get("type")
                if ptype == "input_text" and part.get("text"):
                    parts.append({"text": str(part["text"])})
                elif ptype == "input_image" and part.get("image_url"):
                    inline = _data_uri_to_inline_part(part["image_url"], "image/png")
                    if inline:
                        parts.append(inline)
                elif ptype == "input_file" and part.get("file_data"):
                    inline = _data_uri_to_inline_part(part["file_data"], "application/pdf")
                    if inline:
                        parts.append(inline)
        elif str(raw_content).strip():
            parts.append({"text": str(raw_content)})

        if parts:
            contents.append({"role": role, "parts": parts})

    gen_config = {
        "maxOutputTokens": int(payload.get("max_output_tokens", 1200)),
    }
    wants_json = payload.get("text", {}).get("format", {}).get("type") == "json_object"
    if payload.get("gemini_schema"):
        wants_json = True
        gen_config["responseJsonSchema"] = payload["gemini_schema"]
    if wants_json:
        gen_config["responseMimeType"] = "application/json"

    body = {
        "contents": contents,
        "generationConfig": gen_config,
    }
    instructions = payload.get("instructions", "").strip()
    if instructions:
        body["systemInstruction"] = {"parts": [{"text": instructions}]}

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    req = Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        deadline = time.monotonic() + 88
        for attempt in range(3):
            try:
                with urlopen(req, timeout=max(1, deadline - time.monotonic())) as response:
                    result = json.load(response)
                break
            except HTTPError as error:
                if error.code not in {500, 502, 503, 504}:
                    raise
                error.close()
                if attempt == 2 or time.monotonic() + 8 >= deadline:
                    raise CoachUnavailable(reason="busy") from error
                # Keep JSON mode and the same prompt if schema processing is unavailable.
                gen_config.pop("responseJsonSchema", None)
                req.data = json.dumps(body).encode("utf-8")
                time.sleep(2 ** attempt)
        candidates = result.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        reply = "\n".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
        if not reply:
            raise CoachUnavailable()
        return _strip_json_fences(reply) if (wants_json or reply.startswith("```")) else reply
    except HTTPError as exc:
        reason = {400: "invalid_request", 401: "authentication", 403: "access", 429: "rate_limit"}.get(exc.code)
        exc.close()
        raise CoachUnavailable(reason=reason) from exc
    except (URLError, TimeoutError, OSError, ValueError, TypeError, AttributeError) as exc:
        raise CoachUnavailable(reason="connection") from exc


def request_robo_api(payload):
    """Fallback adapter that calls the Bloomie Robo API endpoint."""
    endpoint = (current_app.config.get("ROBO_API_URL") or "").strip()
    if not endpoint:
        raise CoachUnavailable(reason="connection")

    items = payload.get("input", [])
    last_message = ""
    history = []
    if items:
        raw_last = items[-1].get("content", "")
        if isinstance(raw_last, list):
            if any(p.get("type") != "input_text" for p in raw_last if isinstance(p, dict)):
                raise CoachUnavailable(reason="unsupported_material")
            last_message = "\n".join(str(p.get("text", "")) for p in raw_last if isinstance(p, dict))
        else:
            last_message = str(raw_last)
        for item in items[:-1][-8:]:
            role = "robo" if str(item.get("role", "")).lower() in {"assistant", "model", "robo"} else "user"
            history.append({"role": role, "content": str(item.get("content", ""))})

    req = Request(
        endpoint,
        data=json.dumps({"message": last_message, "history": history, "preferredMode": "auto"}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "BloomFlaskClient/1.0"},
        method="POST",
    )
    for attempt in range(2):
        try:
            with urlopen(req, timeout=45) as resp:
                data = json.load(resp)
            reply = (data.get("reply") or "").strip()
            if reply:
                return reply
        except HTTPError as exc:
            exc.close()
            if exc.code in {400, 401, 403, 404}:
                raise CoachUnavailable(reason="access") from exc
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            if attempt == 1:
                raise CoachUnavailable(reason="connection") from exc
        time.sleep(0.5)
    raise CoachUnavailable()


def request_openai(payload):
    """Send a server-owned OpenAI Responses payload without leaking provider errors."""
    model = payload.get("model") or current_app.config.get("OPENAI_MODEL", "gpt-4o-mini")
    if model == "gpt-5.5":
        model = "gpt-4o-mini"
    payload = dict(payload, model=model)

    req = Request(
        "https://api.openai.com/v1/responses",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": "Bearer " + current_app.config["OPENAI_API_KEY"],
                 "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=90) as response:
            result = json.load(response)
        if result.get("status") == "incomplete":
            raise CoachUnavailable()
        reply = "\n".join(
            part.get("text", "") for item in result.get("output", [])
            if item.get("type") == "message"
            for part in item.get("content", []) if part.get("type") == "output_text"
        ).strip()
        if not reply:
            raise CoachUnavailable()
        return reply
    except HTTPError as exc:
        reason = {401: "authentication", 403: "access", 429: "rate_limit"}.get(exc.code)
        if exc.code == 429:
            try:
                error = json.loads(exc.read(65536)).get("error", {})
                if error.get("code") == "insufficient_quota":
                    reason = "quota"
            except (OSError, ValueError, TypeError, AttributeError):
                pass
        exc.close()
        raise CoachUnavailable(reason=reason) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise CoachUnavailable(reason="connection") from exc
    except (ValueError, TypeError, AttributeError) as exc:
        raise CoachUnavailable() from exc


def request_ollama(payload):
    """Translate text requests to the local Ollama API; never forward API keys."""
    messages = [{"role": "system", "content": payload.get("instructions", "")}]
    for item in payload["input"]:
        content = item["content"]
        if isinstance(content, list):
            if any(part.get("type") != "input_text" for part in content):
                raise CoachUnavailable(reason="unsupported_material")
            content = "\n\n".join(part["text"] for part in content)
        messages.append({"role": item["role"], "content": content})
    body = {
        "model": current_app.config.get("OLLAMA_MODEL", "qwen3:4b"),
        "messages": messages, "stream": False, "think": False,
        "options": {"num_predict": payload.get("max_output_tokens", 1200), "num_ctx": 16384},
    }
    if payload.get("text", {}).get("format", {}).get("type") == "json_object":
        body["format"] = "json"
    req = Request("http://127.0.0.1:11434/api/chat", data=json.dumps(body).encode("utf-8"),
                  headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=600) as response:
            result = json.load(response)
        reply = result.get("message", {}).get("content", "")
        if not isinstance(reply, str) or not reply.strip() or result.get("done") is not True or result.get("done_reason") == "length":
            raise CoachUnavailable()
        return reply.strip()
    except HTTPError as exc:
        reason = "model_missing" if exc.code == 404 else "local_service"
        exc.close()
        raise CoachUnavailable(reason=reason) from exc
    except (URLError, TimeoutError, OSError) as exc:
        raise CoachUnavailable(reason="local_connection") from exc
    except (ValueError, TypeError, AttributeError) as exc:
        raise CoachUnavailable() from exc
