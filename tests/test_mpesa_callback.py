import contextlib
import io
import json
import os
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from starlette.background import BackgroundTasks
from starlette.requests import Request

import main
import webhook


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
             patch("webhook.database.update_order_payment") as upd, \
             patch("webhook.get_business_settings"), \
             patch("webhook.send_text_message", new_callable=AsyncMock):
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
             patch("webhook.get_business_settings"), \
             patch("webhook.send_text_message", new_callable=AsyncMock):
            response = self._post(token="secret-token", payload=payload)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json().get("status"), "failed")
        upd.assert_called_with("abc", "failed", None, None)

    def test_failed_payment_notifies_owner(self):
        order = {"id": "ord-1", "status": "pending", "customer_phone": "254700000000", "business_id": "pid", "amount": 100}
        payload = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "abc",
                    "ResultCode": 1,
                    "ResultDesc": "Insufficient funds",
                }
            }
        }
        owner = type("Settings", (), {"owner_phone": "254700000001"})()
        with patch("webhook.database.get_order_by_checkout", return_value=order), \
             patch("webhook.database.update_order_payment"), \
             patch("webhook.get_business_settings", return_value=owner), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            response = self._post(token="secret-token", payload=payload)
        self.assertEqual(response.json().get("status"), "failed")
        owner_calls = [c for c in send.await_args_list if c.args[0] == "254700000001"]
        self.assertEqual(len(owner_calls), 1)
        self.assertIn("Payment failed", owner_calls[0].args[1])
        self.assertIn("ord-1", owner_calls[0].args[1])
        self.assertIn("Insufficient funds", owner_calls[0].args[1])

    def test_amount_mismatch_notifies_owner(self):
        order = {"id": "ord-2", "status": "pending", "customer_phone": "254700000000", "business_id": "pid", "amount": 100}
        payload = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "abc",
                    "ResultCode": 0,
                    "CallbackMetadata": {"Item": [{"Name": "Amount", "Value": 50}]},
                }
            }
        }
        owner = type("Settings", (), {"owner_phone": "254700000001"})()
        with patch("webhook.database.get_order_by_checkout", return_value=order), \
             patch("webhook.database.update_order_payment"), \
             patch("webhook.get_business_settings", return_value=owner), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            response = self._post(token="secret-token", payload=payload)
        self.assertEqual(response.json().get("status"), "amount mismatch")
        owner_calls = [c for c in send.await_args_list if c.args[0] == "254700000001"]
        self.assertEqual(len(owner_calls), 1)
        self.assertIn("did not match", owner_calls[0].args[1])
        self.assertIn("ord-2", owner_calls[0].args[1])
        self.assertIn("expected 100", owner_calls[0].args[1])
        self.assertIn("received 50.0", owner_calls[0].args[1])

    def test_phone_mismatch_notifies_owner(self):
        order = {"id": "ord-3", "status": "pending", "customer_phone": "254700000000", "business_id": "pid", "amount": 100}
        payload = {
            "Body": {
                "stkCallback": {
                    "CheckoutRequestID": "abc",
                    "ResultCode": 0,
                    "CallbackMetadata": {
                        "Item": [
                            {"Name": "Amount", "Value": 100},
                            {"Name": "MpesaReceiptNumber", "Value": "R1"},
                            {"Name": "PhoneNumber", "Value": 254711111111},
                        ]
                    },
                }
            }
        }
        owner = type("Settings", (), {"owner_phone": "254700000001"})()
        with patch("webhook.database.get_order_by_checkout", return_value=order), \
             patch("webhook.database.update_order_payment") as upd, \
             patch("webhook.get_business_settings", return_value=owner), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            response = self._post(token="secret-token", payload=payload)
        self.assertEqual(response.json().get("status"), "phone mismatch")
        upd.assert_called_with("abc", "phone_mismatch", None, None)
        send.assert_awaited_once()
        self.assertEqual(send.await_args.args[0], "254700000001")
        self.assertIn("phone did not match", send.await_args.args[1])
        self.assertIn("ord-3", send.await_args.args[1])
        self.assertIn("254711111111", send.await_args.args[1])

class TestMpesaCallbackReplyTime(unittest.IsolatedAsyncioTestCase):
    async def test_reply_sent_after_answer(self):
        os.environ["MPESA_CALLBACK_TOKEN"] = "secret-token"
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
        body = json.dumps(payload).encode("utf-8")

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        request = Request(
            {"type": "http", "method": "POST", "query_string": b"token=secret-token", "headers": []},
            receive,
        )
        tasks = BackgroundTasks()
        with patch("webhook.database.get_order_by_checkout", return_value=order), \
             patch("webhook.database.update_order_payment"), \
             patch("webhook.get_business_settings"), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            result = await webhook.mpesa_callback(request, tasks)
            send.assert_not_awaited()
            self.assertEqual(len(tasks.tasks), 1)
            await tasks()
            send.assert_awaited_once()
            self.assertEqual(send.await_args.args[0], "254700000000")
            self.assertIn("Payment received", send.await_args.args[1])
        self.assertEqual(result, {"status": "ok"})

    async def test_reply_error_is_logged(self):
        tasks = BackgroundTasks()
        tasks.add_task(webhook._send_customer_reply, "254700000000", "Hi", "pid")
        output = io.StringIO()
        with patch("webhook.send_text_message", new_callable=AsyncMock, side_effect=RuntimeError("boom")), \
             contextlib.redirect_stdout(output):
            await tasks()
        self.assertIn("M-Pesa reply error: RuntimeError", output.getvalue())


if __name__ == "__main__":
    unittest.main()
