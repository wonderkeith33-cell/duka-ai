import contextlib
import io
import json
import unittest
from unittest.mock import AsyncMock, patch

from starlette.background import BackgroundTasks
from starlette.requests import Request

import webhook


class TestWebhookReplyTime(unittest.IsolatedAsyncioTestCase):
    async def test_messages_are_handled_after_reply(self):
        payload = {"entry": [{"changes": [{"value": {"messages": []}}]}]}
        body = json.dumps(payload).encode("utf-8")

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request({"type": "http", "method": "POST", "headers": []}, receive)
        tasks = BackgroundTasks()
        with patch("webhook.verify_signature", return_value=True), \
             patch("webhook._process_webhook", new_callable=AsyncMock) as process:
            result = await webhook.receive_webhook(request, tasks)
            process.assert_not_awaited()
            self.assertEqual(len(tasks.tasks), 1)
            await tasks()
            process.assert_awaited_once_with(payload)
        self.assertEqual(result, {"status": "ok"})

    async def test_background_error_is_logged(self):
        tasks = BackgroundTasks()
        tasks.add_task(webhook._process_webhook_safely, {})
        output = io.StringIO()
        with patch("webhook._process_webhook", new_callable=AsyncMock, side_effect=RuntimeError("boom")), \
             contextlib.redirect_stdout(output):
            await tasks()
        self.assertIn("Webhook processing error: RuntimeError", output.getvalue())


if __name__ == "__main__":
    unittest.main()
