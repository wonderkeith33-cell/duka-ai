import unittest

from webhook import _parse_payment


class TestPaymentParsing(unittest.TestCase):
    def test_phone_and_amount_with_keyword(self):
        self.assertEqual(_parse_payment("0712345678 120 pay"), ("0712345678", 120.0))

    def test_bare_phone_and_amount(self):
        self.assertEqual(_parse_payment("0712345678 500"), ("0712345678", 500.0))

    def test_no_payment_info(self):
        self.assertIsNone(_parse_payment("I want to order rice"))

    def test_phone_only(self):
        self.assertIsNone(_parse_payment("0712345678"))

    def test_amount_only(self):
        self.assertIsNone(_parse_payment("100"))

    def test_zero_amount_rejected(self):
        self.assertIsNone(_parse_payment("0712345678 0 pay"))


if __name__ == "__main__":
    unittest.main()
