import contextlib
import io
import unittest
from unittest.mock import AsyncMock, patch

import database
import webhook
from types import SimpleNamespace


class FakeError(Exception):
    def __init__(self, code=""):
        super().__init__("db error")
        self.code = code


class FakeTable:
    def __init__(self, rows, error=None):
        self.rows = rows
        self.error = error

    def insert(self, row):
        self.rows.append(row)
        return self

    def execute(self):
        if self.error:
            raise self.error
        return type("Result", (), {"data": self.rows})()


class FakeClient:
    def __init__(self, error=None):
        self.rows = []
        self.error = error

    def table(self, name):
        assert name == "processed_messages"
        return FakeTable(self.rows, self.error)


class TestClaimMessageId(unittest.TestCase):
    def test_new_id_claimed_once_then_duplicate_rejected(self):
        client = FakeClient()
        with patch("database.get_client", return_value=client):
            self.assertTrue(database.claim_message_id("pid", "wamid.1"))
            self.assertTrue(database.claim_message_id("pid", "wamid.2"))
        self.assertEqual(client.rows[0]["message_id"], "wamid.1")
        self.assertEqual(client.rows[0]["business_id"], "pid")
        self.assertIn("created_at", client.rows[0])

        duplicate = FakeClient(error=FakeError("23505"))
        with patch("database.get_client", return_value=duplicate):
            self.assertFalse(database.claim_message_id("pid", "wamid.1"))

    def test_missing_client_does_not_block(self):
        with patch("database.get_client", return_value=None):
            self.assertTrue(database.claim_message_id("pid", "wamid.1"))

    def test_other_db_error_logs_and_does_not_block(self):
        output = io.StringIO()
        client = FakeClient(error=FakeError("500"))
        with patch("database.get_client", return_value=client), \
             contextlib.redirect_stdout(output):
            self.assertTrue(database.claim_message_id("pid", "wamid.1"))
        self.assertIn("claim_message_id error: FakeError", output.getvalue())


OWNER = "254700000001"
SETTINGS = SimpleNamespace(owner_phone=OWNER, offers_enabled=False)


class TestWebhookDedupe(unittest.IsolatedAsyncioTestCase):
    def _payload(self, message_id="wamid.1", text="I want to order rice"):
        message = {"from": "254700000101", "type": "text", "text": {"body": text}}
        if message_id is not None:
            message["id"] = message_id
        return {"entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": "pid1"},
            "messages": [message],
        }}]}]}

    async def test_repeated_delivery_does_not_reply_or_save_order_twice(self):
        claimed = set()

        def claim(business_id, message_id):
            if message_id in claimed:
                return False
            claimed.add(message_id)
            return True

        payload = self._payload()
        with patch("webhook.get_business_settings", return_value=SETTINGS), \
             patch("webhook.build_system_prompt", return_value="prompt"), \
             patch("webhook.security.rate_limit_ok", return_value=True), \
             patch("webhook.database.save_order") as save_order, \
             patch("webhook.database.upsert_customer"), \
             patch("webhook.database.claim_message_id", side_effect=claim) as claim_mock, \
             patch("webhook.features.send_price_list_with_photos", new_callable=AsyncMock, return_value=False), \
             patch("webhook.generate_reply", return_value="Hello") as reply, \
             patch("webhook.is_handoff_needed", return_value=False), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            await webhook._process_webhook(payload)
            await webhook._process_webhook(payload)

        self.assertEqual(claim_mock.call_count, 2)
        claim_mock.assert_any_call("pid1", "wamid.1")
        save_order.assert_called_once()
        reply.assert_called_once()
        customer_sends = [c for c in send.await_args_list if c.args[0] == "254700000101"]
        owner_sends = [c for c in send.await_args_list if c.args[0] == OWNER]
        self.assertEqual(len(customer_sends), 1)
        self.assertEqual(len(owner_sends), 1)

    async def test_duplicate_message_skipped_but_next_message_processed(self):
        payload = {"entry": [{"changes": [{"value": {
            "metadata": {"phone_number_id": "pid1"},
            "messages": [
                {"id": "wamid.dup", "from": "254700000101", "type": "text", "text": {"body": "first"}},
                {"id": "wamid.new", "from": "254700000102", "type": "text", "text": {"body": "second"}},
            ],
        }}]}]}

        def claim(business_id, message_id):
            return message_id != "wamid.dup"

        with patch("webhook.get_business_settings"), \
             patch("webhook.build_system_prompt", return_value="prompt"), \
             patch("webhook.security.rate_limit_ok", return_value=True), \
             patch("webhook.database.claim_message_id", side_effect=claim), \
             patch("webhook.features.send_price_list_with_photos", new_callable=AsyncMock, return_value=False), \
             patch("webhook.generate_reply", return_value="Hello"), \
             patch("webhook.is_handoff_needed", return_value=False), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            await webhook._process_webhook(payload)

        send.assert_awaited_once()
        self.assertEqual(send.await_args.args[0], "254700000102")

    async def test_message_without_id_is_still_processed(self):
        payload = self._payload(message_id=None, text="hello")
        with patch("webhook.get_business_settings", return_value=SETTINGS), \
             patch("webhook.build_system_prompt", return_value="prompt"), \
             patch("webhook.security.rate_limit_ok", return_value=True), \
             patch("webhook.database.claim_message_id") as claim, \
             patch("webhook.features.send_price_list_with_photos", new_callable=AsyncMock, return_value=False), \
             patch("webhook.generate_reply", return_value="Hello"), \
             patch("webhook.is_handoff_needed", return_value=False), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            await webhook._process_webhook(payload)

        claim.assert_not_called()
        send.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
