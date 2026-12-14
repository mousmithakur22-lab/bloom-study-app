"""Extractive revision for readable documents without a model call."""
import base64
from collections import Counter
from pathlib import Path
import subprocess
import sys
import random
import re


def local_pack(material):
    if material["type"] == "input_text":
        text = material["text"]
    elif material["type"] in {"input_file", "input_image"}:
        pdf = material["type"] == "input_file"
        value = material["file_data" if pdf else "image_url"]
        from flask import has_app_context, current_app
        if has_app_context() and current_app.config.get("DEVICE_READER"):
            text = current_app.config["DEVICE_READER"](base64.b64decode(value.split(",", 1)[1]), pdf)
            return local_pack({"type": "input_text", "text": text}) if text.strip() else None
        try:
            process = subprocess.run(
                [sys.executable, "-B", str(Path(__file__).with_name("study_reader.py")), "pdf" if pdf else "image"],
                input=base64.b64decode(value.split(",", 1)[1]), capture_output=True,
                timeout=45, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            text = process.stdout.decode("utf8")
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
    else:
        return None
    text = text[:60000]
    lines = list(dict.fromkeys(" ".join(s.split()) for s in
                 re.split(r"(?<=[.!?\u0964])\s+|\n\s*\n|\f", text)))
    lines = [s for s in lines if len(s) >= 15]
    if not lines:
        lines = [" ".join(text.split())]
    lines = [s[i:i+400] for s in lines for i in range(0, len(s), 400) if len(s[i:]) >= 12]
    if not lines:
        return None
    stop = set("this that their these those from into with which when have will also they each your about more than what there were where been some other through between using only then such while".split())
    def words(line):
        return [w for w in re.findall(r"(?:[^\W\d_]|[\u0900-\u0903\u093a-\u094f\u0962-\u0963]){4,}", line.lower()) if w not in stop]
    freq = Counter(w for line in lines for w in words(line))
    def score(line):
        return sum(freq[w] for w in set(words(line))) / max(len(line), 1)**0.5
    ranked = sorted(lines, key=score, reverse=True)
    highlights = sorted(ranked[:8], key=lines.index)
    terms = [w for w, _ in freq.most_common(60)]
    questions = []
    rng = random.Random(42)
    used = set()
    for line in ranked:
        tokens = set(words(line))
        choices = [w for w in terms if w not in tokens]
        if len(terms) < 4:
            continue
        for word in sorted(tokens, key=lambda w: (-freq[w], w)):
            if word in used:
                continue
            used.add(word)
            options = rng.sample(choices if len(choices) >= 3 else [w for w in terms if w != word], 3) + [word]
            rng.shuffle(options)
            blank = re.sub(r"(?<![\w\u0900-\u094f])" + re.escape(word) + r"(?![\w\u0900-\u094f])", "_____", line, flags=re.I)
            if blank == line:
                continue
            questions.append(dict(question=blank, answer=line, options=options, correct=options.index(word)))
            if len(questions) >= 30:
                break
        if len(questions) >= 30:
            break
    questions.sort(key=lambda q: -freq[q["options"][q["correct"]]])
    for i, q in enumerate(questions):
        q["difficulty"] = ("easy", "medium", "hard")[i * 3 // len(questions)]
    title = " / ".join(terms[:3]) or "Source notes"
    return dict(local=True, title=title, summary=" ".join(highlights[:2]), key_points=highlights,
                flowchart=["Read the selected passages.", "Recall the main terms without looking.",
                           "Check your answers against the original text."],
                diagram=dict(center=title, branches=terms[:6]), questions=questions)
