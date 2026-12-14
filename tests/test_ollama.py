import io
import json
import unittest
from unittest.mock import patch
from urllib.error import URLError

from flask import Flask
from study_coach import ai_configured, ask_coach, request_response, CoachUnavailable
import test_bloom


class OllamaTests(unittest.TestCase):
    def test_disabled_provider_never_contacts_ai_even_with_key(self):
        self.app.config["AI_PROVIDER"] = "disabled"
        with self.app.app_context(), patch("study_coach.urlopen") as upstream:
            self.assertFalse(ai_configured())
            with self.assertRaises(CoachUnavailable) as caught:
                ask_coach("Hello", [])
            self.assertEqual(caught.exception.reason, "disabled")
            upstream.assert_not_called()

    def setUp(self):
        self.app = Flask(__name__)
        self.app.config.update(AI_PROVIDER="ollama", OLLAMA_MODEL="qwen3:4b",
                               OPENAI_MODEL="unused", OPENAI_API_KEY="never-forward-this")

    def test_local_chat_preserves_history_without_credentials(self):
        with self.app.app_context(), patch("study_coach.urlopen") as upstream:
            upstream.return_value.__enter__.return_value = io.BytesIO(
                json.dumps({"done": True, "message": {"content": "Hello"}}).encode())
            self.assertTrue(ai_configured())
            self.assertEqual(ask_coach("Hi", [{"role": "assistant", "content": "Welcome"}]), "Hello")
            req = upstream.call_args.args[0]
            self.assertEqual(req.full_url, "http://127.0.0.1:11434/api/chat")
            self.assertIsNone(req.get_header("Authorization"))
            body = json.loads(req.data)
            self.assertEqual(body["model"], "qwen3:4b")
            self.assertEqual(body["messages"][1]["content"], "Welcome")
            self.assertFalse(body["think"])

    def test_revision_text_uses_json_and_files_are_rejected_before_network(self):
        payload = {"input": [{"role": "user", "content": [{"type": "input_text", "text": "Notes"}]}],
                   "text": {"format": {"type": "json_object"}}}
        with self.app.app_context(), patch("study_coach.urlopen") as upstream:
            upstream.return_value.__enter__.return_value = io.BytesIO(
                b'{"done":true,"message":{"content":"{}"}}')
            self.assertEqual(request_response(payload), "{}")
            self.assertEqual(json.loads(upstream.call_args.args[0].data)["format"], "json")
            upstream.reset_mock()
            payload["input"][0]["content"] = [{"type": "input_file", "file_data": "private"}]
            with self.assertRaises(CoachUnavailable) as caught:
                request_response(payload)
            self.assertEqual(caught.exception.reason, "unsupported_material")
            upstream.assert_not_called()

    def test_local_connection_failure_is_private(self):
        with self.app.app_context(), patch("study_coach.urlopen", side_effect=URLError("private details")):
            with self.assertRaises(CoachUnavailable) as caught:
                ask_coach("Hello", [])
            self.assertEqual(caught.exception.reason, "local_connection")
            self.assertNotIn("private details", str(caught.exception))

    def test_truncated_response_is_not_returned_as_success(self):
        with self.app.app_context(), patch("study_coach.urlopen") as upstream:
            upstream.return_value.__enter__.return_value = io.BytesIO(
                b'{"done":true,"done_reason":"length","message":{"content":"partial"}}')
            with self.assertRaises(CoachUnavailable):
                ask_coach("Hello", [])


class OllamaRouteTests(unittest.TestCase):
    setUp = test_bloom.BloomIntegrationTests.setUp
    tearDown = test_bloom.BloomIntegrationTests.tearDown
    csrf = staticmethod(test_bloom.BloomIntegrationTests.csrf)
    create_account = test_bloom.BloomIntegrationTests.create_account
    logged_in_client = test_bloom.BloomIntegrationTests.logged_in_client

    def test_local_provider_works_without_api_key(self):
        self.app.config.update(AI_PROVIDER="ollama", OPENAI_API_KEY="")
        client, _, token = self.logged_in_client("Local", "local@example.com")
        with patch("study.ask_coach", return_value="Local answer"):
            result = client.post("/study/coach", data={"csrf_token": token, "message": "Hello"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json["reply"], "Local answer")
        page = client.get("/study/plan").get_data(as_text=True)
        self.assertIn("Chat runs locally with Ollama", page)
        self.assertIn('data-timeout="610000"', page)
        self.assertNotIn("Chat is sent to OpenAI", page)
