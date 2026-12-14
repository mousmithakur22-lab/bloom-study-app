"""Robo Visual Chat & Flowchart/2D/3D Learning Assistant Blueprint (Deployment-ready)."""

import json
import urllib.error
import urllib.request
from flask import Blueprint, current_app, g, jsonify, redirect, render_template, request, url_for

robo_bp = Blueprint("robo", __name__)

SYSTEM_PROMPT = """
You are Robo, an expert visual AI tutor inside the BLOOM workspace.
Teach the requested topic from easy intuition to a worked example and a hard application, unless the learner specifies another level.
For the animated lesson give 3 to 5 diagram nodes in teaching order.
Use concise labels of up to 4 words and a self-contained spoken explanation
of about 15 words per detail. Each step should build on the previous one.
Use a worked example when useful. Use network for topics without a fitting model.
Mirror the user's language (English, Hindi, or Hinglish).
For every user question, respond ONLY with valid JSON matching this exact structure:
{
  "answer": "Clear, structured Markdown explanation with step-by-step points and key takeaways.",
  "summary": "One crisp takeaway sentence.",
  "flowchart": "Valid Mermaid.js flowchart syntax starting with 'graph TD' that explains the concept step-by-step. Use simple alphanumeric node IDs like A[Step 1] --> B[Step 2]. Do NOT wrap in markdown fences.",
  "visual_mode": "2d or 3d or none (choose '2d' or '3d' whenever helpful or when the user asks for 2D or 3D)",
  "visual_scene": "solar_system | atom | wave | network | cell | pyramid_cycle",
  "labels": ["Key Part 1", "Key Part 2", "Key Part 3", "Key Part 4"],
  "diagram": {
    "title": "Topic Flowchart",
    "layoutType": "flowchart",
    "nodes": [{"id": "n1", "label": "Step 1", "detail": "Explanation", "kind": "start"}],
    "edges": [{"from": "n1", "to": "n2", "label": "Next"}]
  },
  "scene2d": {
    "title": "2D Visualization",
    "subtitle": "Interactive model",
    "archetype": "system_flow",
    "primaryParamLabel": "Speed",
    "primaryParamUnit": "%",
    "primaryParamMin": 10,
    "primaryParamMax": 100,
    "primaryParamDefault": 60,
    "elements": [{"id": "e1", "label": "Input", "role": "source", "colorHex": "#0284C7", "description": "Details"}]
  },
  "scene3d": {
    "title": "3D Spatial Model",
    "subtitle": "Interactive 3D view",
    "archetype": "mechanical_assembly",
    "accentColor": "#1D4ED8",
    "parts": [{"id": "p1", "name": "Core", "role": "Primary", "description": "Details", "colorHex": "#1D4ED8"}]
  }
}
"""


def _diagram_to_mermaid(diagram: dict) -> str:
    nodes = diagram.get("nodes") or []
    edges = diagram.get("edges") or []
    if not nodes:
        return "graph TD\nA[Topic] --> B[Explanation]"
    lines = ["graph TD"]
    id_map = {}
    for idx, n in enumerate(nodes):
        safe_id = f"N{idx + 1}"
        id_map[str(n.get("id", safe_id))] = safe_id
        label = str(n.get("label", "Step")).replace('"', "'").replace("[", "(").replace("]", ")")
        if n.get("kind") == "decision":
            lines.append(f'{safe_id}{{"{label}"}}')
        else:
            lines.append(f'{safe_id}["{label}"]')
    for e in edges:
        f_id = id_map.get(str(e.get("from", "")))
        t_id = id_map.get(str(e.get("to", "")))
        if f_id and t_id:
            elabel = str(e.get("label") or "").strip().replace('"', "'")
            if elabel:
                lines.append(f'{f_id} -->|"{elabel}"| {t_id}')
            else:
                lines.append(f"{f_id} --> {t_id}")
    return "\n".join(lines)


def _enrich_for_template(parsed: dict) -> dict:
    """Ensure both legacy (flowchart/visual_scene) and rich (diagram/scene2d/scene3d) fields exist."""
    if "diagram" in parsed and not parsed.get("flowchart"):
        parsed["flowchart"] = _diagram_to_mermaid(parsed["diagram"])
    if not parsed.get("visual_mode"):
        pref = parsed.get("preferredView", "diagram")
        parsed["visual_mode"] = pref if pref in {"2d", "3d"} else "none"
    if not parsed.get("visual_scene"):
        arch = (parsed.get("scene3d") or {}).get("archetype", "")
        mapping = {
            "solar_orbital": "solar_system",
            "molecular_lattice": "atom",
            "terrain_wave": "wave",
            "mechanical_assembly": "cell",
            "geometric_polyhedra": "pyramid_cycle",
        }
        parsed["visual_scene"] = mapping.get(arch, "network")
    if not parsed.get("labels"):
        parts = (parsed.get("scene3d") or {}).get("parts") or []
        parsed["labels"] = [str(p.get("name", "")) for p in parts[:6] if p.get("name")] or ["Core", "Process", "Output"]
    return parsed


def _strip_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


def _call_gemini(api_key: str, message: str, mode: str) -> dict:
    model = current_app.config.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_PROMPT}]},
        "contents": [
            {
                "role": "user",
                "parts": [{"text": f"Preferred Visual Mode: {mode}\nUser Question: {message}"}],
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.4,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    parts = raw.get("candidates", [{}])[0].get("content", {}).get("parts", [])
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict)).strip()
    return _enrich_for_template(json.loads(_strip_fences(text)))


def _call_robo_proxy(endpoint: str, message: str, mode: str) -> dict:
    req = urllib.request.Request(
        endpoint,
        data=json.dumps({"message": message, "preferredMode": mode}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "BloomFlaskClient/1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    data = raw.get("data") or {}
    merged = {
        "answer": raw.get("reply") or data.get("answer") or "",
        "summary": data.get("summary") or "",
        "preferredView": data.get("preferredView") or "diagram",
        "diagram": data.get("diagram") or {},
        "scene2d": data.get("scene2d") or {},
        "scene3d": data.get("scene3d") or {},
        "keyPoints": data.get("keyPoints") or [],
        "followUpQuestions": data.get("followUpQuestions") or [],
    }
    return _enrich_for_template(merged)


def _call_openai(api_key: str, message: str, mode: str) -> dict:
    model = current_app.config.get("OPENAI_MODEL", "gpt-4o-mini")
    if model == "gpt-5.5":
        model = "gpt-4o-mini"
    payload = {
        "model": model,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Preferred Visual Mode: {mode}\nUser Question: {message}"},
        ],
        "temperature": 0.4,
    }
    req = urllib.request.Request(
        "https://api.openai.com/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    content = raw["choices"][0]["message"]["content"]
    return _enrich_for_template(json.loads(content))


@robo_bp.route("/robo")
def index():
    if getattr(g, "user", None) is None:
        return redirect(url_for("auth.login"))
    return render_template("robo_chat.html")


@robo_bp.route("/api/robo/chat", methods=["POST"])
def chat():
    if getattr(g, "user", None) is None:
        return jsonify({"error": "Please log in first."}), 401

    data = request.get_json(silent=True) or {}
    message = (data.get("message") or "").strip()
    mode = (data.get("mode") or data.get("preferredMode") or "auto").strip().lower()

    if not message:
        return jsonify({"error": "Question cannot be empty."}), 400

    provider = current_app.config["AI_PROVIDER"]
    try:
        if provider == "gemini" and current_app.config.get("GEMINI_API_KEY"):
            return jsonify(_call_gemini(current_app.config["GEMINI_API_KEY"], message, mode))
        if provider == "openai" and current_app.config.get("OPENAI_API_KEY"):
            return jsonify(_call_openai(current_app.config["OPENAI_API_KEY"], message, mode))
        if provider == "robo" and current_app.config.get("ROBO_API_URL"):
            return jsonify(_call_robo_proxy(current_app.config["ROBO_API_URL"], message, mode))
        if provider == "ollama":
            from study_coach import ask_coach, CoachUnavailable
            try:
                return jsonify(answer=ask_coach(message, []))
            except CoachUnavailable:
                return jsonify(error="Check that Ollama is running and the model is installed."), 502
        return jsonify(error="AI is not connected. Configure a provider and restart BLOOM."), 503
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return jsonify(error="AI endpoint or model not found. Check the provider settings."), 502
        return jsonify({"error": f"AI service rejected the request (HTTP {e.code}). Verify your API key and quota."}), 502
    except Exception:
        current_app.logger.exception("Robo visual generation error")
        return jsonify({"error": "Failed to generate visual answer. Please try again."}), 500
