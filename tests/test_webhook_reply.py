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

    async def test_failed_message_does_not_drop_next_message(self):
        payload = {
            "entry": [{"changes": [{"value": {
                "metadata": {"phone_number_id": "pid1"},
                "messages": [
                    {"from": "254700000101", "type": "text", "text": {"body": "first"}},
                    {"from": "254700000102", "type": "text", "text": {"body": "second"}},
                ],
            }}]}]
        }

        def rate_limit(phone):
            if phone == "254700000101":
                raise RuntimeError("boom")
            return True

        output = io.StringIO()
        with patch("webhook.get_business_settings"), \
             patch("webhook.build_system_prompt", return_value="prompt"), \
             patch("webhook.security.rate_limit_ok", side_effect=rate_limit), \
             patch("webhook.features.send_price_list_with_photos", new_callable=AsyncMock, return_value=False), \
             patch("webhook.generate_reply", return_value="Hello"), \
             patch("webhook.is_handoff_needed", return_value=False), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send, \
             contextlib.redirect_stdout(output):
            await webhook._process_webhook(payload)
        self.assertIn("Webhook message error: RuntimeError", output.getvalue())
        send.assert_awaited_once()
        self.assertEqual(send.await_args.args[0], "254700000102")
        self.assertEqual(send.await_args.args[1], "Hello")


if __name__ == "__main__":
    unittest.main()
