import os
import unittest

from ai import generate_reply
from settings import DEFAULT_SETTINGS, build_system_prompt


class TestAiFallback(unittest.TestCase):
    def setUp(self):
        os.environ.pop("GEMINI_API_KEY", None)

    def test_missing_key_returns_fallback(self):
        prompt = build_system_prompt(DEFAULT_SETTINGS)
        reply = generate_reply(prompt, "hello")
        self.assertIn("owner will reply soon", reply)

    def test_empty_user_message_does_not_crash(self):
        prompt = build_system_prompt(DEFAULT_SETTINGS)
        reply = generate_reply(prompt, "")
        self.assertTrue(isinstance(reply, str) and len(reply) > 0)


if __name__ == "__main__":
    unittest.main()
