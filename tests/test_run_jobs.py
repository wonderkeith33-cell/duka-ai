import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch

import run_jobs


class _Handler(BaseHTTPRequestHandler):
    calls = []
    status = 200

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length)
        type(self).calls.append((self.path, self.headers.get("X-Jobs-Token"), body))
        self.send_response(type(self).status)
        self.end_headers()
        self.wfile.write(b'{"daily_summaries": [], "booking_reminders": [], "errors": []}')

    def log_message(self, format, *args):
        pass


class TestRunJobs(unittest.TestCase):
    def setUp(self):
        _Handler.calls = []
        _Handler.status = 200
        self.server = HTTPServer(("127.0.0.1", 0), _Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}"
        self.env = {"APP_BASE_URL": self.base_url, "JOBS_RUN_TOKEN": "jobs-secret"}

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_posts_jobs_run_with_token_header(self):
        with patch.dict("os.environ", self.env, clear=False):
            code = run_jobs.main()
        self.assertEqual(code, 0)
        self.assertEqual(_Handler.calls, [("/jobs/run", "jobs-secret", b"")])

    def test_returns_error_when_endpoint_rejects_token(self):
        _Handler.status = 403
        with patch.dict("os.environ", self.env, clear=False):
            code = run_jobs.main()
        self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
