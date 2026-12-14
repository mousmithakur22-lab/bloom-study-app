import io
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import test_bloom
import test_revision
from time_utils import local_now


class GeminiStudyTests(unittest.TestCase):
    setUp = test_bloom.BloomIntegrationTests.setUp
    tearDown = test_bloom.BloomIntegrationTests.tearDown
    csrf = staticmethod(test_bloom.BloomIntegrationTests.csrf)
    create_account = test_bloom.BloomIntegrationTests.create_account
    logged_in_client = test_bloom.BloomIntegrationTests.logged_in_client

    def learner(self):
        self.app.config.update(AI_PROVIDER="gemini", GEMINI_API_KEY="test-only")
        client, _, token = self.logged_in_client("Student", "learn@example.com")
        return client, token

    def test_busy_plan_is_savable(self):
        client, token = self.learner()
        with self.app.app_context():
            today = local_now().date().isoformat()
        def unavailable(*args, **kwargs):
            raise HTTPError("https://example.com", 503, "busy", {}, io.BytesIO())
        with patch("study_coach.urlopen", side_effect=unavailable) as api, patch("study_coach.time.sleep"):
            plan = client.post("/study/coach/plan", data=dict(csrf_token=token, goal="Vectors", start=today)).json
        self.assertEqual(api.call_count, 3)
        self.assertTrue(plan["basic"])
        result = client.post("/study/coach/plan/save", data=dict(csrf_token=token, draft_id=plan["draft_id"]))
        self.assertIn(b"Upcoming study sessions (7)", client.get(result.json["url"]).data)

    def test_pdf_difficulty_groups(self):
        client, token = self.learner()
        pack = test_revision.PACK.copy()
        questions = pack.pop("questions")
        for level in ("easy", "medium", "hard"):
            pack[level] = [q for q in questions if q["difficulty"] == level]
        with patch("revision.request_response", return_value=json.dumps(pack)):
            result = client.post("/revision/generate", data=dict(csrf_token=token,
                material=(io.BytesIO(b"%PDF-1.7"), "sample.pdf")))
        self.assertEqual(result.json["pack"], test_revision.PACK)

    def test_level_selection(self):
        client, token = self.learner()
        with patch("study.ask_coach", return_value="Hi") as coach:
            client.post("/study/coach", data=dict(csrf_token=token, message="Algebra", level="progressive"))
            self.assertIn("easy, then medium, then hard", coach.call_args.args[0])

    def test_local_preview(self):
        client, token = self.learner()
        def preview(raw, filename):
            return client.post("/revision/preview", data=dict(csrf_token=token,
                material=(io.BytesIO(raw), filename)))
        stream = b"BT /F1 12 Tf 50 700 Td (Evaporation turns water into vapor.) Tj ET"
        objects = [b"<< /Type /Catalog /Pages 2 0 R >>",
                   b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                   b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
                   b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
                   b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream)]
        pdf = b"%PDF-1.4\n"
        table = b"xref\n0 6\n0000000000 65535 f \n"
        for index, obj in enumerate(objects, 1):
            table += b"%010d 00000 n \n" % len(pdf)
            pdf += b"%d 0 obj\n%s\nendobj\n" % (index, obj)
        pdf += table + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % len(pdf)
        with patch("revision.request_response") as ai:
            self.assertIn("Evaporation", preview(pdf, "water.pdf").json["excerpt"])
            self.assertEqual(preview(b"Revision notes", "test.txt").json["excerpt"], "Revision notes")
            self.assertEqual(preview(b"bad", "wrong.pdf").status_code, 400)
            local = client.post("/revision/generate", data=dict(csrf_token=token, mode="local",
                material=(io.BytesIO(pdf), "water.pdf")))
            self.assertTrue(local.json["pack"]["local"])
            self.assertIn("Evaporation", local.json["pack"]["summary"])
            ai.assert_not_called()

    def test_busy_revision_returns_local_quiz(self):
        from study_coach import CoachUnavailable
        client, token = self.learner()
        notes = "Sunlight drives evaporation from rivers. Condensation forms clouds. Precipitation returns water to lakes."
        with patch("revision.request_response", side_effect=CoachUnavailable(reason="busy")):
            result = client.post("/revision/generate", data=dict(csrf_token=token, notes=notes))
        self.assertTrue(result.json["fallback"])
        quiz = result.json["pack"]["questions"]
        self.assertEqual({q["difficulty"] for q in quiz}, {"easy", "medium", "hard"})
        for q in quiz:
            self.assertIn(q["options"][q["correct"]], q["answer"].lower())
            self.assertEqual(len(set(q["options"])), 4)

    def test_local_document_types(self):
        from PIL import Image, ImageDraw, ImageFont
        import zipfile
        client, token = self.learner()
        line = "Sunlight causes evaporation of water."
        def check(data, name):
            data.seek(0)
            result = client.post("/revision/generate", data=dict(csrf_token=token, mode="local",
                                 material=(data, name)))
            self.assertEqual(result.status_code, 200, result.json.get("error"))
            self.assertIn("evaporation", result.json["pack"]["summary"].lower())
        with patch("revision.request_response") as ai:
            for ext, path in [("docx", "word/document.xml"), ("pptx", "ppt/slides/slide1.xml")]:
                data = io.BytesIO()
                with zipfile.ZipFile(data, "w") as office:
                    office.writestr(path, "<w:p xmlns:w='urn:test'><w:t>" + line + "</w:t></w:p>")
                check(data, "lesson." + ext)
            image = Image.new("RGB", (1100, 250), "white")
            try:
                font = ImageFont.truetype("arial.ttf", 40)
            except OSError:
                font = ImageFont.load_default(size=40)
            ImageDraw.Draw(image).text((30,40), line, font=font, fill="black")
            for fmt in ("JPEG", "PNG", "WEBP", "PDF"):
                data = io.BytesIO()
                image.save(data, fmt)
                check(data, "lesson." + fmt.lower())
            ai.assert_not_called()
