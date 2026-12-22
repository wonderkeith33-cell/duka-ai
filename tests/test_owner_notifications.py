import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import main
import settings as S


class TestOwnerNotifications(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        self.settings = S.BusinessSettings(
            business_name="Test Shop",
            business_type="shop",
            opening_hours="9-5",
            price_list="Rice 120",
            location="Nairobi",
            tone_of_voice="friendly",
            owner_phone="254700000001",
        )

    def _send(self, sender, text):
        payload = {
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "metadata": {"phone_number_id": "pid123"},
                                "messages": [
                                    {
                                        "from": sender,
                                        "type": "text",
                                        "text": {"body": text},
                                    }
                                ],
                            }
                        }
                    ]
                }
            ]
        }
        with patch("webhook.verify_signature", return_value=True), \
             patch("webhook.get_business_settings", return_value=self.settings), \
             patch("webhook.generate_reply", return_value="Okay"), \
             patch("webhook.database.save_order") as save_order, \
             patch("webhook.database.save_booking") as save_booking, \
             patch("webhook.database.upsert_customer"), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            response = self.client.post("/webhook", json=payload)
        return response, send, save_order, save_booking

    def test_handoff_notifies_owner(self):
        response, send, _, _ = self._send("254700000101", "I want to speak to a human")
        self.assertEqual(response.status_code, 200)
        owner_calls = [c for c in send.call_args_list if c.args[0] == "254700000001"]
        self.assertEqual(len(owner_calls), 1)
        self.assertIn("needs help", owner_calls[0].args[1])
        customer_calls = [c for c in send.call_args_list if c.args[0] == "254700000101"]
        self.assertIn("owner will reply", customer_calls[0].args[1])

    def test_new_order_notifies_owner(self):
        response, send, save_order, _ = self._send("254700000102", "I want to order rice")
        self.assertEqual(response.status_code, 200)
        save_order.assert_called_once()
        owner_calls = [c for c in send.call_args_list if c.args[0] == "254700000001"]
        self.assertEqual(len(owner_calls), 1)
        self.assertIn("New order", owner_calls[0].args[1])

    def test_new_booking_notifies_owner(self):
        response, send, _, save_booking = self._send("254700000103", "I want to book an appointment")
        self.assertEqual(response.status_code, 200)
        save_booking.assert_called_once()
        owner_calls = [c for c in send.call_args_list if c.args[0] == "254700000001"]
        self.assertEqual(len(owner_calls), 1)
        self.assertIn("New booking", owner_calls[0].args[1])


if __name__ == "__main__":
    unittest.main()
