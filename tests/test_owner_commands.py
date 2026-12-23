import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import webhook

OWNER = "254700000001"
CUSTOMER = "254700000101"
SETTINGS = SimpleNamespace(
    owner_phone=OWNER,
    offers_enabled=False,
    price_list_photos_enabled=False,
)

ORDERS = [
    {
        "id": "aaaaaaaa-1111-2222-3333-444444444444",
        "customer_phone": CUSTOMER,
        "details": "2 kg rice",
        "amount": 240,
        "status": "pending",
    },
    {
        "id": "bbbbbbbb-1111-2222-3333-444444444444",
        "customer_phone": "254700000102",
        "details": "1 kg sugar",
        "amount": None,
        "status": "paid",
    },
]

FAILURES = [
    {
        "id": "cccccccc-1111-2222-3333-444444444444",
        "to_phone": CUSTOMER,
        "reason": "HTTP 500",
        "created_at": "2026-12-23T07:00:00+00:00",
    }
]


class TestOwnerOrderCommands(unittest.IsolatedAsyncioTestCase):
    async def _handle(self, text, sender=OWNER, orders=(), failures=()):
        message = {"from": sender, "type": "text", "text": {"body": text}}
        order_rows = None if orders is None else list(orders)
        failure_rows = None if failures is None else list(failures)
        with patch("webhook.get_business_settings", return_value=SETTINGS), \
             patch("webhook.security.rate_limit_ok", return_value=True), \
             patch("webhook.database.get_recent_orders", return_value=order_rows) as recent, \
             patch("webhook.database.get_recent_failed_messages", return_value=failure_rows) as failed, \
             patch("webhook.database.update_order_status", return_value=True) as update, \
             patch("webhook.features.send_price_list_with_photos", new_callable=AsyncMock, return_value=False), \
             patch("webhook.generate_reply", return_value="AI reply") as reply, \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            await webhook._handle_message(message, "pid1", SETTINGS, "prompt")
        return send, recent, failed, update, reply

    async def test_orders_lists_recent_orders(self):
        send, _, _, _, reply = await self._handle("ORDERS", orders=ORDERS)
        send.assert_awaited_once()
        body = send.await_args.args[1]
        self.assertIn("#aaaaaaaa", body)
        self.assertIn("pending", body)
        self.assertIn("2 kg rice", body)
        self.assertIn("KES 240", body)
        self.assertIn("KES -", body)
        reply.assert_not_called()

    async def test_orders_when_empty(self):
        send, _, _, _, _ = await self._handle("orders")
        self.assertEqual(send.await_args.args[1], "No orders yet.")

    async def test_paid_marks_order_paid(self):
        send, _, _, update, _ = await self._handle("PAID aaaaaaaa", orders=ORDERS)
        update.assert_called_once_with(ORDERS[0]["id"], "paid")
        self.assertIn("marked paid", send.await_args.args[1])

    async def test_cancel_marks_order_cancelled(self):
        send, _, _, update, _ = await self._handle("CANCEL aaaaaaaa", orders=ORDERS)
        update.assert_called_once_with(ORDERS[0]["id"], "cancelled")
        self.assertIn("marked cancelled", send.await_args.args[1])

    async def test_paid_on_paid_order_does_not_update(self):
        send, _, _, update, _ = await self._handle("PAID bbbbbbbb", orders=ORDERS)
        update.assert_not_called()
        self.assertIn("already paid", send.await_args.args[1])

    async def test_paid_with_unknown_id(self):
        send, _, _, update, _ = await self._handle("PAID zzzzzzzz", orders=ORDERS)
        update.assert_not_called()
        self.assertEqual(send.await_args.args[1], "Order not found.")

    async def test_paid_with_ambiguous_id(self):
        orders = [ORDERS[0], {**ORDERS[1], "id": "aaaaaaaa-9999-2222-3333-444444444444"}]
        send, _, _, update, _ = await self._handle("PAID aaaaaaaa", orders=orders)
        update.assert_not_called()
        self.assertIn("More than one order", send.await_args.args[1])

    async def test_paid_without_id_shows_example(self):
        send, _, _, update, _ = await self._handle("PAID")
        update.assert_not_called()
        self.assertIn("PAID <order id>", send.await_args.args[1])

    async def test_failures_lists_failed_sends(self):
        send, _, failed, _, _ = await self._handle("FAILURES", failures=FAILURES)
        failed.assert_called_once_with("pid1", 10)
        body = send.await_args.args[1]
        self.assertIn("#cccccccc", body)
        self.assertIn(CUSTOMER, body)
        self.assertIn("HTTP 500", body)

    async def test_failures_when_empty(self):
        send, _, _, _, _ = await self._handle("FAILURES")
        self.assertEqual(send.await_args.args[1], "No failed WhatsApp messages.")

    async def test_orders_database_error_shows_message(self):
        send, _, _, _, _ = await self._handle("ORDERS", orders=None)
        self.assertEqual(send.await_args.args[1], "Could not load orders. Try again later.")

    async def test_failures_database_error_shows_message(self):
        send, _, _, _, _ = await self._handle("FAILURES", failures=None)
        self.assertEqual(send.await_args.args[1], "Could not load failures. Try again later.")

    async def test_paid_database_error_shows_message(self):
        send, _, _, update, _ = await self._handle("PAID aaaaaaaa", orders=None)
        update.assert_not_called()
        self.assertEqual(send.await_args.args[1], "Could not load orders. Try again later.")

    async def test_customer_cannot_use_owner_commands(self):
        send, recent, failed, update, reply = await self._handle("ORDERS", sender=CUSTOMER)
        recent.assert_not_called()
        failed.assert_not_called()
        update.assert_not_called()
        self.assertEqual(send.await_args.args[0], CUSTOMER)
        self.assertEqual(send.await_args.args[1], "AI reply")


if __name__ == "__main__":
    unittest.main()
