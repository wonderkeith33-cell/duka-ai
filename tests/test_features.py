import unittest
from datetime import datetime
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

import features
import main
import settings as S
from features import KENYA_TZ

BASE_SETTINGS = dict(
    business_name="Test Shop",
    business_type="shop",
    opening_hours="9-5",
    price_list="Rice 120",
    location="Nairobi",
    tone_of_voice="friendly",
    owner_phone="254700000001",
)


class TestDailySummary(unittest.IsolatedAsyncioTestCase):
    def _row(self, **overrides):
        row = {
            "phone_number_id": "pid1",
            "business_name": "Test Shop",
            "owner_phone": "254700000001",
            "daily_summary_enabled": True,
            "daily_summary_time": "19:00",
            "daily_summary_last_sent": None,
        }
        row.update(overrides)
        return row

    async def test_due_summary_sent_and_marked(self):
        now = datetime(2026, 12, 22, 19, 5, tzinfo=KENYA_TZ)
        orders = [
            {"status": "paid", "amount": 100},
            {"status": "paid", "amount": 50},
            {"status": "pending", "amount": 120},
        ]
        with patch("features.database.get_businesses", return_value=[self._row()]), \
             patch("features.database.get_orders_today", return_value=orders), \
             patch("features.database.get_bookings_today", return_value=[{}, {}]), \
             patch("features.database.mark_daily_summary_sent") as mark, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, return_value=True) as send:
            sent = await features.run_daily_summaries(now=now)
        self.assertEqual(sent, ["pid1"])
        send.assert_awaited_once()
        body = send.await_args.args[1]
        self.assertIn("Orders today: 3", body)
        self.assertIn("Paid orders: 2 - KES 150", body)
        self.assertIn("Pending orders: 1", body)
        self.assertIn("New bookings today: 2", body)
        mark.assert_called_once_with("pid1", "2026-12-22")

    async def test_failed_summary_not_marked(self):
        now = datetime(2026, 12, 22, 19, 5, tzinfo=KENYA_TZ)
        with patch("features.database.get_businesses", return_value=[self._row()]), \
             patch("features.database.get_orders_today", return_value=[]), \
             patch("features.database.get_bookings_today", return_value=[]), \
             patch("features.database.mark_daily_summary_sent") as mark, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, return_value=False) as send:
            sent = await features.run_daily_summaries(now=now)
        self.assertEqual(sent, [])
        send.assert_awaited_once()
        mark.assert_not_called()

    async def test_disabled_summary_skipped(self):
        now = datetime(2026, 12, 22, 19, 5, tzinfo=KENYA_TZ)
        with patch("features.database.get_businesses", return_value=[self._row(daily_summary_enabled=False)]), \
             patch("features.database.get_orders_today") as orders, \
             patch("features.database.mark_daily_summary_sent") as mark, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock) as send:
            sent = await features.run_daily_summaries(now=now)
        self.assertEqual(sent, [])
        orders.assert_not_called()
        mark.assert_not_called()
        send.assert_not_awaited()

    async def test_already_sent_today_skipped(self):
        now = datetime(2026, 12, 22, 19, 5, tzinfo=KENYA_TZ)
        with patch("features.database.get_businesses", return_value=[self._row(daily_summary_last_sent="2026-12-22")]), \
             patch("features.database.get_orders_today") as orders, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock) as send:
            sent = await features.run_daily_summaries(now=now)
        self.assertEqual(sent, [])
        orders.assert_not_called()
        send.assert_not_awaited()


class TestBookingReminders(unittest.IsolatedAsyncioTestCase):
    def _row(self, enabled=True):
        return {
            "phone_number_id": "pid1",
            "business_name": "Test Shop",
            "booking_reminders_enabled": enabled,
        }

    async def test_day_before_reminder_sent(self):
        now = datetime(2026, 12, 22, 15, 0, tzinfo=KENYA_TZ)
        booking = {
            "id": "b1",
            "customer_phone": "254700000101",
            "service": "Haircut",
            "booking_time": "2026-12-23T15:00:00+03:00",
            "status": "pending",
        }
        with patch("features.database.get_businesses", return_value=[self._row()]), \
             patch("features.database.get_bookings_for_business", return_value=[booking]), \
             patch("features.database.mark_booking_reminder_sent") as mark, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, return_value=True) as send:
            sent = await features.run_booking_reminders(now=now)
        self.assertEqual(sent, [("b1", "day_before")])
        self.assertIn("tomorrow at 15:00", send.await_args.args[1])
        mark.assert_called_once_with("b1", "day_before")

    async def test_failed_day_before_reminder_not_marked(self):
        now = datetime(2026, 12, 22, 15, 0, tzinfo=KENYA_TZ)
        booking = {
            "id": "b1",
            "customer_phone": "254700000101",
            "service": "Haircut",
            "booking_time": "2026-12-23T15:00:00+03:00",
            "status": "pending",
        }
        with patch("features.database.get_businesses", return_value=[self._row()]), \
             patch("features.database.get_bookings_for_business", return_value=[booking]), \
             patch("features.database.mark_booking_reminder_sent") as mark, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, return_value=False) as send:
            sent = await features.run_booking_reminders(now=now)
        self.assertEqual(sent, [])
        send.assert_awaited_once()
        mark.assert_not_called()

    async def test_day_before_reminder_same_day_says_today(self):
        now = datetime(2026, 12, 22, 15, 0, tzinfo=KENYA_TZ)
        booking = {
            "id": "b3",
            "customer_phone": "254700000103",
            "service": "Haircut",
            "booking_time": "2026-12-22T18:00:00+03:00",
            "status": "pending",
        }
        with patch("features.database.get_businesses", return_value=[self._row()]), \
             patch("features.database.get_bookings_for_business", return_value=[booking]), \
             patch("features.database.mark_booking_reminder_sent") as mark, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, return_value=True) as send:
            sent = await features.run_booking_reminders(now=now)
        self.assertEqual(sent, [("b3", "day_before")])
        body = send.await_args.args[1]
        self.assertIn("today at 18:00", body)
        self.assertNotIn("tomorrow", body)
        mark.assert_called_once_with("b3", "day_before")

    async def test_two_hour_reminder_sent(self):
        now = datetime(2026, 12, 22, 15, 30, tzinfo=KENYA_TZ)
        booking = {
            "id": "b2",
            "customer_phone": "254700000102",
            "service": "Haircut",
            "booking_time": "2026-12-22T17:00:00+03:00",
            "status": "pending",
        }
        with patch("features.database.get_businesses", return_value=[self._row()]), \
             patch("features.database.get_bookings_for_business", return_value=[booking]), \
             patch("features.database.mark_booking_reminder_sent") as mark, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, return_value=True) as send:
            sent = await features.run_booking_reminders(now=now)
        self.assertEqual(sent, [("b2", "two_hours")])
        self.assertIn("2 hours", send.await_args.args[1])
        mark.assert_called_once_with("b2", "two_hours")

    async def test_failed_two_hour_reminder_not_marked(self):
        now = datetime(2026, 12, 22, 15, 30, tzinfo=KENYA_TZ)
        booking = {
            "id": "b2",
            "customer_phone": "254700000102",
            "service": "Haircut",
            "booking_time": "2026-12-22T17:00:00+03:00",
            "status": "pending",
        }
        with patch("features.database.get_businesses", return_value=[self._row()]), \
             patch("features.database.get_bookings_for_business", return_value=[booking]), \
             patch("features.database.mark_booking_reminder_sent") as mark, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, return_value=False) as send:
            sent = await features.run_booking_reminders(now=now)
        self.assertEqual(sent, [])
        send.assert_awaited_once()
        mark.assert_not_called()

    async def test_disabled_reminders_skipped(self):
        now = datetime(2026, 12, 22, 15, 0, tzinfo=KENYA_TZ)
        with patch("features.database.get_businesses", return_value=[self._row(enabled=False)]), \
             patch("features.database.get_bookings_for_business") as bookings, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock) as send:
            sent = await features.run_booking_reminders(now=now)
        self.assertEqual(sent, [])
        bookings.assert_not_called()
        send.assert_not_awaited()

    def test_parse_relative_booking_time(self):
        now = datetime(2026, 12, 22, 10, 0, tzinfo=KENYA_TZ)
        parsed = features.parse_booking_time("book me tomorrow at 2pm", now=now)
        self.assertEqual(parsed, datetime(2026, 12, 23, 14, 0, tzinfo=KENYA_TZ))


class TestPriceListPhotos(unittest.IsolatedAsyncioTestCase):
    async def test_enabled_sends_photos_and_text(self):
        business = S.BusinessSettings(**BASE_SETTINGS, price_list_photos_enabled=True)
        products = [
            {"name": "Rice", "price": 120, "description": "1kg", "photo_url": "https://x/rice.jpg"},
            {"name": "Sugar", "price": 140, "description": "", "photo_url": None},
        ]
        with patch("features.database.get_products", return_value=products), \
             patch("features.messaging.send_image_message", new_callable=AsyncMock) as image, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock) as text:
            handled = await features.send_price_list_with_photos(
                "pid1", business, "254700000101", "What is your price list?"
            )
        self.assertTrue(handled)
        image.assert_awaited_once()
        self.assertEqual(image.await_args.args[1], "https://x/rice.jpg")
        self.assertIn("Rice - KES 120", image.await_args.args[2])
        text_bodies = [c.args[1] for c in text.await_args_list]
        self.assertIn("Sugar - KES 140", text_bodies)
        self.assertIn("Reply with what you want to order.", text_bodies)

    async def test_disabled_photos_skipped(self):
        business = S.BusinessSettings(**BASE_SETTINGS, price_list_photos_enabled=False)
        with patch("features.database.get_products") as products, \
             patch("features.messaging.send_image_message", new_callable=AsyncMock) as image:
            handled = await features.send_price_list_with_photos(
                "pid1", business, "254700000101", "What is your price list?"
            )
        self.assertFalse(handled)
        products.assert_not_called()
        image.assert_not_awaited()


class TestOffers(unittest.IsolatedAsyncioTestCase):
    async def test_enabled_offer_sent_to_opted_in_customers(self):
        business = S.BusinessSettings(**BASE_SETTINGS, offers_enabled=True, offers_monthly_limit=1)
        with patch("features.database.count_offers_this_month", return_value=0), \
             patch("features.database.get_opted_in_customers", return_value=[{"phone": "254700000101"}, {"phone": "254700000102"}]), \
             patch("features.database.create_offer", return_value={"id": "offer1"}), \
             patch("features.database.add_offer_recipient") as add_recipient, \
             patch("features.database.update_offer_sent_count") as update_count, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, return_value=True) as send:
            ok, message = await features.send_offer_to_customers("pid1", business, "10% off rice")
        self.assertTrue(ok)
        self.assertIn("2 customer", message)
        self.assertEqual(send.await_count, 2)
        self.assertEqual(add_recipient.call_count, 2)
        update_count.assert_called_once_with("offer1", 2)

    async def test_offer_counts_only_successful_sends(self):
        business = S.BusinessSettings(**BASE_SETTINGS, offers_enabled=True, offers_monthly_limit=1)
        customers = [
            {"phone": "254700000101"},
            {"phone": "254700000102"},
            {"phone": "254700000103"},
        ]
        with patch("features.database.count_offers_this_month", return_value=0), \
             patch("features.database.get_opted_in_customers", return_value=customers), \
             patch("features.database.create_offer", return_value={"id": "offer1"}), \
             patch("features.database.add_offer_recipient") as add_recipient, \
             patch("features.database.update_offer_sent_count") as update_count, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, side_effect=[True, False, True]):
            ok, message = await features.send_offer_to_customers("pid1", business, "10% off rice")
        self.assertTrue(ok)
        self.assertIn("2 customer", message)
        self.assertEqual([c.args[1] for c in add_recipient.call_args_list], ["254700000101", "254700000103"])
        update_count.assert_called_once_with("offer1", 2)

    async def test_offer_not_saved_when_all_sends_fail(self):
        business = S.BusinessSettings(**BASE_SETTINGS, offers_enabled=True, offers_monthly_limit=1)
        customers = [{"phone": "254700000101"}, {"phone": "254700000102"}]
        with patch("features.database.count_offers_this_month", return_value=0), \
             patch("features.database.get_opted_in_customers", return_value=customers), \
             patch("features.database.create_offer") as create_offer, \
             patch("features.database.add_offer_recipient") as add_recipient, \
             patch("features.database.update_offer_sent_count") as update_count, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock, return_value=False) as send:
            ok, message = await features.send_offer_to_customers("pid1", business, "10% off rice")
        self.assertFalse(ok)
        self.assertIn("not sent", message)
        self.assertEqual(send.await_count, 2)
        create_offer.assert_not_called()
        add_recipient.assert_not_called()
        update_count.assert_not_called()

    async def test_disabled_offers_skipped(self):
        business = S.BusinessSettings(**BASE_SETTINGS, offers_enabled=False)
        with patch("features.database.get_opted_in_customers") as customers, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock) as send:
            ok, message = await features.send_offer_to_customers("pid1", business, "10% off rice")
        self.assertFalse(ok)
        self.assertIn("turned off", message)
        customers.assert_not_called()
        send.assert_not_awaited()

    async def test_monthly_limit_blocks_offer(self):
        business = S.BusinessSettings(**BASE_SETTINGS, offers_enabled=True, offers_monthly_limit=1)
        with patch("features.database.count_offers_this_month", return_value=1), \
             patch("features.database.get_opted_in_customers") as customers, \
             patch("features.messaging.send_text_message", new_callable=AsyncMock) as send:
            ok, message = await features.send_offer_to_customers("pid1", business, "10% off rice")
        self.assertFalse(ok)
        self.assertIn("limit", message)
        customers.assert_not_called()
        send.assert_not_awaited()


class TestFeatureWebhookSwitch(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def _post(self, sender, text, business_settings):
        payload = {
            "entry": [{"changes": [{"value": {
                "metadata": {"phone_number_id": "pid1"},
                "messages": [{"from": sender, "type": "text", "text": {"body": text}}],
            }}]}]
        }
        with patch("webhook.verify_signature", return_value=True), \
             patch("webhook.get_business_settings", return_value=business_settings), \
             patch("webhook.security.rate_limit_ok", return_value=True), \
             patch("webhook.send_text_message", new_callable=AsyncMock) as send:
            response = self.client.post("/webhook", json=payload)
        return response, send

    def test_owner_offer_command_calls_feature(self):
        business = S.BusinessSettings(**BASE_SETTINGS, offers_enabled=True)
        with patch("webhook.features.send_offer_to_customers", new_callable=AsyncMock, return_value=(True, "Offer sent to 2 customer(s).")) as send_offer:
            response, send = self._post("254700000001", "OFFER: 10% off rice", business)
        self.assertEqual(response.status_code, 200)
        send_offer.assert_awaited_once_with("pid1", business, "10% off rice")
        self.assertIn("Offer sent", send.await_args.args[1])

    def test_customer_opt_in_updates_customer(self):
        business = S.BusinessSettings(**BASE_SETTINGS, offers_enabled=True)
        with patch("webhook.database.upsert_customer") as upsert:
            response, send = self._post("254700000101", "send me offers", business)
        self.assertEqual(response.status_code, 200)
        upsert.assert_called_once_with("pid1", "254700000101", opted_in_offers=True)
        self.assertIn("now get offers", send.await_args.args[1])


if __name__ == "__main__":
    unittest.main()
