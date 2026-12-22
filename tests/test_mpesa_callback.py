import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import main


class TestMpesaCallback(unittest.TestCase):
    def setUp(self):
        os.environ["MPESA_CALLBACK_TOKEN"] = "secret-token"
        self.client = TestClient(main.app)

    def _post(self, token=None, payload=None):
        url = "/mpesa/callback"
        if token is not None:
            url = f"/mpesa/callback?token={token}"
        return self.client.post(url, json=payload or {})

    def test_missing_token_rejected(self):
        response = self._post(token=None)
        self.assertEqual(response.status_code, 403)

    def test_wrong_token_rejected(self):
        response = self._post(token="wrong")
        self.assertEqual(response.status_code, 403)

    def test_unknown_checkout_ignored(self):
        payload = {"Body": {"stkCallback": {"CheckoutRequestID": "abc", "ResultCode": 0}}}
        with patch("webhook.database.get_order_by_checkout", return_value=None):
            response = self._post(token="secret-token", payload=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("status"), "unknown order")

    def test_duplicate_callback_ignored(self):
        order = {"id": "1", "status": "paid", "customer_phone": "254700000000", "business_id": "pid", "amount": 100}
        payload = {"Body": {"stkCallback": {"CheckoutRequestID": "abc", "ResultCode": 0}}}
        with patch("webhook.database.get_order_by_checkout", return_value=order):
            response = self._post(token="secret-token", payload=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("status"), "duplicate")

    def test_amount_mismatch_rejected(self):
        order = {"id": "1", "status": "pending", "customer_phone": "254700000000", "business_id": "pid", "amount": 100}
        payload = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "abc",
                    "ResultCode": 0,
                    "CallbackMetadata": {"Item": [{"Name": "Amount", "Value": 50}, {"Name": "MpesaReceiptNumber", "Value": "R1"}]},
                }
            }
        }
        with patch("webhook.database.get_order_by_checkout", return_value=order), \
             patch("webhook.database.update_order_payment") as upd:
            response = self._post(token="secret-token", payload=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("status"), "amount mismatch")
        upd.assert_called()


    def test_success_confirms_order(self):
        order = {"id": "1", "status": "pending", "customer_phone": "254700000000", "business_id": "pid", "amount": 100}
        payload = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "abc",
                    "ResultCode": 0,
                    "ResultDesc": "Success",
                    "CallbackMetadata": {
                        "Item": [
                            {"Name": "Amount", "Value": 100},
                            {"Name": "MpesaReceiptNumber", "Value": "R123"},
                            {"Name": "PhoneNumber", "Value": 254700000000},
                        ]
                    },
                }
            }
        }
        with patch("webhook.database.get_order_by_checkout", return_value=order), \
             patch("webhook.database.update_order_payment") as upd, \
             patch("webhook.send_text_message", new_callable=AsyncMock):
            response = self._post(token="secret-token", payload=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("status"), "ok")
        upd.assert_called_with("abc", "paid", "R123", 100.0)

    def test_failure_marks_failed(self):
        order = {"id": "1", "status": "pending", "customer_phone": "254700000000", "business_id": "pid", "amount": 100}
        payload = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "abc",
                    "ResultCode": 1,
                    "ResultDesc": "Insufficient funds",
                }
            }
        }
        with patch("webhook.database.get_order_by_checkout", return_value=order), \
             patch("webhook.database.update_order_payment") as upd, \
             patch("webhook.send_text_message", new_callable=AsyncMock):
            response = self._post(token="secret-token", payload=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("status"), "failed")
        upd.assert_called_with("abc", "failed", None, None)

if __name__ == "__main__":
    unittest.main()
