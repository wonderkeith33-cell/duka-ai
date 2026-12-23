import os
import unittest
from unittest.mock import AsyncMock, patch

import httpx

import messaging


class FakeResponse:
    def __init__(self, status_code):
        self.status_code = status_code


class FakeAsyncClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url, headers=None, json=None):
        self.calls.append({"url": url, "headers": headers, "json": json})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return FakeResponse(item)


class TestSendMessage(unittest.IsolatedAsyncioTestCase):
    def _env(self):
        return patch.dict(
            os.environ,
            {"META_PHONE_NUMBER_ID": "pid1", "META_ACCESS_TOKEN": "token"},
            clear=False,
        )

    async def test_success_returns_true_without_retry(self):
        client = FakeAsyncClient([200])
        with self._env(), \
             patch("messaging.httpx.AsyncClient", return_value=client), \
             patch("messaging.asyncio.sleep", new_callable=AsyncMock) as sleep:
            ok = await messaging._send_message({"hello": "world"}, "pid1")
        self.assertTrue(ok)
        self.assertEqual(len(client.calls), 1)
        sleep.assert_not_awaited()

    async def test_server_error_retries_then_succeeds(self):
        client = FakeAsyncClient([503, 200])
        with self._env(), \
             patch("messaging.httpx.AsyncClient", return_value=client), \
             patch("messaging.asyncio.sleep", new_callable=AsyncMock) as sleep:
            ok = await messaging._send_message({"hello": "world"}, "pid1")
        self.assertTrue(ok)
        self.assertEqual(len(client.calls), 2)
        sleep.assert_awaited_once_with(1.0)

    async def test_rate_limit_retries_then_succeeds(self):
        client = FakeAsyncClient([429, 200])
        with self._env(), \
             patch("messaging.httpx.AsyncClient", return_value=client), \
             patch("messaging.asyncio.sleep", new_callable=AsyncMock) as sleep:
            ok = await messaging._send_message({"hello": "world"}, "pid1")
        self.assertTrue(ok)
        self.assertEqual(len(client.calls), 2)
        sleep.assert_awaited_once_with(1.0)

    async def test_network_error_retries_then_succeeds(self):
        client = FakeAsyncClient([httpx.ConnectError("down"), 200])
        with self._env(), \
             patch("messaging.httpx.AsyncClient", return_value=client), \
             patch("messaging.asyncio.sleep", new_callable=AsyncMock) as sleep:
            ok = await messaging._send_message({"hello": "world"}, "pid1")
        self.assertTrue(ok)
        self.assertEqual(len(client.calls), 2)
        sleep.assert_awaited_once_with(1.0)

    async def test_gives_up_after_max_attempts(self):
        client = FakeAsyncClient([500, 500, 500])
        with self._env(), \
             patch("messaging.httpx.AsyncClient", return_value=client), \
             patch("messaging.asyncio.sleep", new_callable=AsyncMock) as sleep:
            ok = await messaging._send_message({"hello": "world"}, "pid1")
        self.assertFalse(ok)
        self.assertEqual(len(client.calls), messaging.MAX_SEND_ATTEMPTS)
        self.assertEqual(sleep.await_count, messaging.MAX_SEND_ATTEMPTS - 1)

    async def test_client_error_does_not_retry(self):
        client = FakeAsyncClient([400])
        with self._env(), \
             patch("messaging.httpx.AsyncClient", return_value=client), \
             patch("messaging.asyncio.sleep", new_callable=AsyncMock) as sleep:
            ok = await messaging._send_message({"hello": "world"}, "pid1")
        self.assertFalse(ok)
        self.assertEqual(len(client.calls), 1)
        sleep.assert_not_awaited()

    async def test_missing_config_returns_false(self):
        with patch.dict(os.environ, {"META_PHONE_NUMBER_ID": "", "META_ACCESS_TOKEN": ""}, clear=False):
            ok = await messaging._send_message({"hello": "world"}, "")
        self.assertFalse(ok)

    async def test_text_send_returns_result(self):
        with patch("messaging._send_message", new_callable=AsyncMock, return_value=False) as send:
            ok = await messaging.send_text_message("254700000101", "Hi", "pid1")
        self.assertFalse(ok)
        send.assert_awaited_once()
        self.assertEqual(send.await_args.args[0]["type"], "text")

    async def test_image_send_returns_result(self):
        with patch("messaging._send_message", new_callable=AsyncMock, return_value=True) as send:
            ok = await messaging.send_image_message("254700000101", "https://x/a.jpg", "Rice", "pid1")
        self.assertTrue(ok)
        send.assert_awaited_once()
        self.assertEqual(send.await_args.args[0]["type"], "image")


if __name__ == "__main__":
    unittest.main()
