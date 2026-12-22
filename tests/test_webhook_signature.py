import hashlib
import hmac
import os
import unittest

from webhook import verify_signature


class TestWebhookSignature(unittest.TestCase):
    def setUp(self):
        os.environ.pop("META_APP_SECRET", None)

    def test_missing_secret_fails_closed(self):
        self.assertFalse(verify_signature(b"{}", None))

    def test_wrong_signature_rejected(self):
        os.environ["META_APP_SECRET"] = "secret"
        self.assertFalse(verify_signature(b"{}", "sha256=deadbeef"))

    def test_correct_signature_accepted(self):
        secret = "secret"
        os.environ["META_APP_SECRET"] = secret
        body = b'{"hello":true}'
        sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        self.assertTrue(verify_signature(body, sig))

    def test_missing_header_rejected(self):
        os.environ["META_APP_SECRET"] = "secret"
        self.assertFalse(verify_signature(b"{}", None))


if __name__ == "__main__":
    unittest.main()
