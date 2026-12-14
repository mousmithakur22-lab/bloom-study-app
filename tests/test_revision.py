import io
import json
import socket
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import test_bloom
from revision import file_part, fetch_public_link, MaterialError, validate_pack
from study_coach import CoachUnavailable, request_response


PACK = {
    "title": "Water cycle", "summary": "Water moves through the environment.",
    "key_points": ["Heat causes evaporation."],
    "flowchart": ["Evaporation", "Condensation", "Precipitation"],
    "diagram": {"center": "Water", "branches": ["Vapour", "Liquid"]},
    "questions": [{"question": "What causes evaporation?", "answer": "Heat.",
                   "options": ["Heat", "Cold", "Ice", "Snow"], "correct": 0}],
}

PACK["questions"] = [{**PACK["questions"][0], "difficulty": level} for level in ("easy", "medium", "hard") for _ in range(10)]

class RevisionTests(unittest.TestCase):
    setUp = test_bloom.BloomIntegrationTests.setUp
    tearDown = test_bloom.BloomIntegrationTests.tearDown
    csrf = staticmethod(test_bloom.BloomIntegrationTests.csrf)
    create_account = test_bloom.BloomIntegrationTests.create_account
    logged_in_client = test_bloom.BloomIntegrationTests.logged_in_client

    def test_revision_auth_validation_and_generation(self):
        self.assertEqual(self.client.get('/revision').status_code, 302)
        client, _, token = self.logged_in_client('Revision', 'revision@example.com')
        self.assertIn(b'Revision with Bloomie', client.get('/revision').data)
        self.assertEqual(client.post('/revision/generate', data={'notes': 'Water'}).status_code, 400)
        data = {'csrf_token': token, 'notes': 'Water evaporates with heat.'}
        self.app.config['OPENAI_API_KEY'] = ''
        self.assertEqual(client.post('/revision/generate', data=data).status_code, 503)
        self.app.config['OPENAI_API_KEY'] = 'fake-test-key'
        with patch('revision.request_response', return_value=json.dumps(PACK)) as ai:
            response = client.post('/revision/generate', data=data)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json['pack'], PACK)
            payload = ai.call_args.args[0]
            self.assertFalse(payload['store'])
            self.assertEqual(payload['input'][0]['content'][1]['text'], data['notes'])
            self.assertEqual(client.post('/revision/generate', data={**data, 'link': 'https://example.com'}).status_code, 400)
            self.assertEqual(client.post('/revision/generate', data={**data, 'notes': 'x' * 40001}).status_code, 400)
        for reply in ('not json', '{}', json.dumps({**PACK, 'diagram': None})):
            with patch('revision.request_response', return_value=reply):
                self.assertEqual(client.post('/revision/generate', data=data).status_code, 502)
        with patch('revision.request_response', return_value='{"error":"unreadable"}'):
            self.assertEqual(client.post('/revision/generate', data=data).status_code, 422)
        with patch('revision.request_response', side_effect=CoachUnavailable('secret')):
            response = client.post('/revision/generate', data=data)
            self.assertEqual(response.status_code, 502)
            self.assertNotIn(b'secret', response.data)

    def test_upload_and_link_routes(self):
        client, _, token = self.logged_in_client('Files', 'files@example.com')
        self.app.config['OPENAI_API_KEY'] = 'fake-test-key'
        with patch('revision.request_response', return_value=json.dumps(PACK)) as ai:
            response = client.post('/revision/generate', data={
                'csrf_token': token, 'material': (io.BytesIO(b'%PDF-1.7\nexample'), 'lesson.pdf')})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(ai.call_args.args[0]['input'][0]['content'][1]['type'], 'input_file')
            response = client.post('/revision/generate', data={
                'csrf_token': token, 'material': (io.BytesIO(b'fake photo'), 'lesson.png')})
            self.assertEqual(response.status_code, 400)
            with patch('revision.fetch_public_link', return_value={'type': 'input_text', 'text': 'Lesson'}) as fetch:
                response = client.post('/revision/generate', data={'csrf_token': token, 'link': 'https://example.com/lesson'})
                self.assertEqual(response.status_code, 200)
                fetch.assert_called_once_with('https://example.com/lesson')
        self.assertEqual(file_part('notes.txt', b'Water')['type'], 'input_text')
        self.assertEqual(file_part('photo.jpg', b'\xff\xd8\xfftest')['type'], 'input_image')
        for name, data in [('x.exe', b'hi'), ('x.pdf', b'not pdf'), ('x.txt', b'\xff'), ('x.txt', b'')]:
            with self.assertRaises(MaterialError):
                file_part(name, data)

    def test_invalid_api_key_is_actionable_for_every_source(self):
        client, _, token = self.logged_in_client('Key', 'key@example.com')
        self.app.config['OPENAI_API_KEY'] = 'fake-test-key'
        sources = [
            {'notes': 'Water evaporates.'},
            {'material': (io.BytesIO(b'%PDF-1.7\nexample'), 'lesson.pdf')},
            {'material': (io.BytesIO(b'\xff\xd8\xfftest'), 'photo.jpg')},
            {'link': 'https://example.com/lesson'},
        ]
        for source in sources:
            upstream_error = HTTPError('https://api.openai.com/v1/responses', 401,
                                       'private provider details', {}, io.BytesIO(b'private key'))
            with patch('study_coach.urlopen', side_effect=upstream_error), patch(
                    'revision.fetch_public_link', return_value={'type': 'input_text', 'text': 'Water'}):
                response = client.post('/revision/generate', data={'csrf_token': token, **source})
            self.assertEqual(response.status_code, 502)
            self.assertIn('rejected the configured API key', response.json['error'])
            self.assertIn('python setup_ai.py', response.json['error'])
            self.assertNotIn(b'private', response.data)

    def test_quota_and_rate_limit_are_distinguished(self):
        for code, reason in [('insufficient_quota', 'quota'), ('rate_limit_exceeded', 'rate_limit')]:
            body = io.BytesIO(json.dumps({'error': {'code': code}}).encode())
            error = HTTPError('https://api.openai.com/v1/responses', 429, 'private', {}, body)
            with self.app.app_context(), patch('study_coach.urlopen', side_effect=error):
                with self.assertRaises(CoachUnavailable) as raised:
                    request_response({'input': 'Test'})
                self.assertEqual(raised.exception.reason, reason)

    def test_public_links_reject_private_addresses_and_redirects(self):
        for url in ('file:///etc/passwd', 'http://example.com', 'https://user:pass@example.com', 'https://example.com:8080'):
            with self.assertRaises(MaterialError):
                fetch_public_link(url)
        for ip in ('127.0.0.1', '10.0.0.1', '169.254.169.254', '::1'):
            with patch('revision.socket.getaddrinfo', return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 443))]), self.assertRaises(MaterialError):
                fetch_public_link('https://example.com')
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]
        private = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))]
        with patch('revision.socket.getaddrinfo', side_effect=[public, private]), patch('revision.socket.create_connection') as connect, patch('revision.ssl.create_default_context'), patch('revision.http.client.HTTPSConnection') as http:
            response = http.return_value.getresponse.return_value
            response.status = 302
            response.getheader.return_value = 'https://localhost/private'
            with self.assertRaises(MaterialError):
                fetch_public_link('https://example.com')
            connect.assert_called_once_with(('93.184.216.34', 443), timeout=15)

    def test_public_page_extraction(self):
        public = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]
        with patch('revision.socket.getaddrinfo', return_value=public), patch('revision.socket.create_connection'), patch('revision.ssl.create_default_context'), patch('revision.http.client.HTTPSConnection') as http:
            response = http.return_value.getresponse.return_value
            response.status = 200
            response.getheader.return_value = 'text/html; charset=utf-8'
            response.read.return_value = b'<h1>Water cycle</h1><script>ignore this</script><p>Evaporation</p>'
            part = fetch_public_link('https://example.com/lesson')
            self.assertIn('Evaporation', part['text'])
            self.assertNotIn('ignore this', part['text'])
            http.return_value.close.assert_called_once()

    def test_pack_rejects_oversized_or_invalid_diagrams(self):
        for update in ({'flowchart': []}, {'summary': 'x' * 4001}, {'questions': [None]}, {'diagram': {'center': 'A', 'branches': ['x'] * 7}}):
            with self.assertRaises(ValueError):
                validate_pack({**PACK, **update})

    def test_game_rejects_invalid_choices_and_answer_indices(self):
        for update in ({'options': ['A']}, {'options': ['A'] * 4},
                       {'correct': -1}, {'correct': 4}, {'correct': True}, {'correct': '0'}):
            with self.assertRaises(ValueError):
                validate_pack({**PACK, 'questions': [{**PACK['questions'][0], **update}]})

    def test_practice_is_a_separate_authenticated_page(self):
        self.assertEqual(self.client.get('/revision/practice').status_code, 302)
        client, _, _ = self.logged_in_client('Player', 'player@example.com')
        revision = client.get('/revision').data
        self.assertIn(b'Start quiz', revision)
        self.assertNotIn(b'id="bloom-adventure"', revision)
        practice = client.get('/revision/practice')
        self.assertEqual(practice.status_code, 200)
        self.assertIn(b'Practice with Bloomie', practice.data)
        self.assertIn(b'id="bloom-adventure"', practice.data)
        self.assertNotIn(b'id="revision-form"', practice.data)


if __name__ == '__main__':
    unittest.main()
