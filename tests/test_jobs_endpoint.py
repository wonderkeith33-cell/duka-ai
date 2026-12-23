import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import main


class TestJobsEndpoint(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        os.environ["JOBS_RUN_TOKEN"] = "jobs-secret"

    def tearDown(self):
        os.environ.pop("JOBS_RUN_TOKEN", None)

    def test_missing_token_rejected(self):
        with patch("main.jobs.run_due_jobs", new_callable=AsyncMock) as run:
            response = self.client.post("/jobs/run")
        self.assertEqual(response.status_code, 403)
        run.assert_not_awaited()

    def test_wrong_token_rejected(self):
        with patch("main.jobs.run_due_jobs", new_callable=AsyncMock) as run:
            response = self.client.post("/jobs/run", headers={"X-Jobs-Token": "wrong"})
        self.assertEqual(response.status_code, 403)
        run.assert_not_awaited()

    def test_missing_config_returns_503(self):
        os.environ.pop("JOBS_RUN_TOKEN", None)
        with patch("main.jobs.run_due_jobs", new_callable=AsyncMock) as run:
            response = self.client.post("/jobs/run", headers={"X-Jobs-Token": "jobs-secret"})
        self.assertEqual(response.status_code, 503)
        run.assert_not_awaited()

    def test_correct_token_runs_jobs(self):
        report = {"daily_summaries": ["pid1"], "booking_reminders": [["b1", "day_before"]], "errors": []}
        with patch("main.jobs.run_due_jobs", new_callable=AsyncMock, return_value=report) as run:
            response = self.client.post("/jobs/run", headers={"X-Jobs-Token": "jobs-secret"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), report)
        run.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
