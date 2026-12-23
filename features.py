"""Four optional features, each switched on per business."""

import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import database
import messaging
from settings import BusinessSettings, settings_from_row

KENYA_TZ = timezone(timedelta(hours=3))

PRICE_QUERY_WORDS = (
    "price", "prices", "price list", "menu", "products",
    "how much", "bei", "gharama",
)
OPT_IN_PHRASES = (
    "send me offers", "yes to offers", "subscribe to offers", "join offers", "start offers",
)
OPT_OUT_PHRASES = ("stop offers", "no offers", "unsubscribe offers", "unsubscribe")


def now_eat(now: Optional[datetime] = None) -> datetime:
    if now is None:
        return datetime.now(KENYA_TZ)
    if now.tzinfo is None:
        return now.replace(tzinfo=KENYA_TZ)
    return now.astimezone(KENYA_TZ)


def _time_is_due(now: datetime, scheduled: str) -> bool:
    try:
        hour, minute = (int(part) for part in scheduled.strip().split(":", 1))
    except (ValueError, AttributeError):
        return False
    return (now.hour, now.minute) >= (hour, minute)


def parse_booking_time(text: str, now: Optional[datetime] = None) -> Optional[datetime]:
    """Find a booking date and time in a message."""
    local_now = now_eat(now)
    iso_match = re.search(
        r"(\d{4})-(\d{2})-(\d{2})(?:[ T]| at )(\d{1,2}):(\d{2})", text, re.IGNORECASE
    )
    if iso_match:
        year, month, day, hour, minute = (int(g) for g in iso_match.groups())
        try:
            return datetime(year, month, day, hour, minute, tzinfo=KENYA_TZ)
        except ValueError:
            return None

    relative_match = re.search(
        r"\b(today|tomorrow)\b(?:\s+at)?\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?",
        text,
        re.IGNORECASE,
    )
    if not relative_match:
        return None
    day_word, hour_text, minute_text, meridiem = relative_match.groups()
    hour = int(hour_text)
    minute = int(minute_text or 0)
    if meridiem:
        meridiem = meridiem.lower()
        if hour < 1 or hour > 12:
            return None
        if meridiem == "pm" and hour < 12:
            hour += 12
        elif meridiem == "am" and hour == 12:
            hour = 0
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    base = local_now.date()
    if day_word.lower() == "tomorrow":
        base = base + timedelta(days=1)
    return datetime(base.year, base.month, base.day, hour, minute, tzinfo=KENYA_TZ)


def booking_time_iso(text: str, now: Optional[datetime] = None) -> str:
    parsed = parse_booking_time(text, now)
    return parsed.isoformat() if parsed else "to be confirmed"


def _parse_stored_booking_time(value) -> Optional[datetime]:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=KENYA_TZ)
    return parsed.astimezone(KENYA_TZ)


async def send_daily_summary(
    business_id: str, settings: BusinessSettings, now: Optional[datetime] = None
) -> bool:
    """Send one business's daily sales summary to the owner and report success."""
    local_now = now_eat(now)
    orders = database.get_orders_today(business_id)
    bookings = database.get_bookings_today(business_id)

    paid_orders = [o for o in orders if str(o.get("status", "")).lower() == "paid"]
    pending_orders = [o for o in orders if str(o.get("status", "")).lower() == "pending"]
    paid_total = sum(float(o.get("amount") or 0) for o in paid_orders)

    lines = [
        f"Daily sales summary for {settings.business_name} ({local_now.date().isoformat()}):",
        f"Orders today: {len(orders)}",
        f"Paid orders: {len(paid_orders)} - KES {paid_total:,.0f}",
        f"Pending orders: {len(pending_orders)}",
        f"New bookings today: {len(bookings)}",
    ]
    body = "\n".join(lines)
    return await messaging.send_text_message(settings.owner_phone, body, business_id)


async def run_daily_summaries(now: Optional[datetime] = None) -> list:
    """Send daily summaries for all businesses that are due."""
    local_now = now_eat(now)
    today = local_now.date().isoformat()
    sent = []
    for row in database.get_businesses():
        business_id = row.get("phone_number_id")
        if not business_id:
            continue
        settings = settings_from_row(row)
        if not settings.daily_summary_enabled or not settings.owner_phone:
            continue
        if row.get("daily_summary_last_sent") == today:
            continue
        if not _time_is_due(local_now, settings.daily_summary_time):
            continue
        if not await send_daily_summary(business_id, settings, local_now):
            continue
        database.mark_daily_summary_sent(business_id, today)
        sent.append(business_id)
    return sent


async def run_booking_reminders(now: Optional[datetime] = None) -> list:
    """Send day-before and two-hour booking reminders where enabled."""
    local_now = now_eat(now)
    sent = []
    for row in database.get_businesses():
        business_id = row.get("phone_number_id")
        if not business_id:
            continue
        settings = settings_from_row(row)
        if not settings.booking_reminders_enabled:
            continue
        for booking in database.get_bookings_for_business(business_id):
            if str(booking.get("status", "pending")).lower() in ("cancelled", "canceled", "done"):
                continue
            booking_at = _parse_stored_booking_time(booking.get("booking_time"))
            if not booking_at:
                continue
            time_left = booking_at - local_now
            if time_left.total_seconds() <= 0:
                continue

            service = booking.get("service") or "booking"
            customer = booking.get("customer_phone")
            if not customer:
                continue
            booking_id = booking.get("id")

            if (
                not booking.get("reminder_day_before_sent")
                and timedelta(hours=2) < time_left <= timedelta(hours=24)
            ):
                day_word = "today" if booking_at.date() == local_now.date() else "tomorrow"
                body = (
                    f"Reminder from {settings.business_name}: your booking "
                    f"({service}) is {day_word} at {booking_at.strftime('%H:%M')}."
                )
                if not await messaging.send_text_message(customer, body, business_id):
                    continue
                database.mark_booking_reminder_sent(booking_id, "day_before")
                sent.append((booking_id, "day_before"))
            elif (
                not booking.get("reminder_two_hours_sent")
                and time_left <= timedelta(hours=2)
            ):
                body = (
                    f"Reminder from {settings.business_name}: your booking "
                    f"({service}) is in about 2 hours at {booking_at.strftime('%H:%M')}."
                )
                if not await messaging.send_text_message(customer, body, business_id):
                    continue
                database.mark_booking_reminder_sent(booking_id, "two_hours")
                sent.append((booking_id, "two_hours"))
    return sent


def is_price_query(text: str) -> bool:
    lowered = text.lower()
    return any(word in lowered for word in PRICE_QUERY_WORDS)


async def send_price_list_with_photos(
    business_id: str, settings: BusinessSettings, to: str, text: str
) -> bool:
    """Send products with photos when the customer asks for prices."""
    if not settings.price_list_photos_enabled or not is_price_query(text):
        return False
    products = database.get_products(business_id)
    if not products:
        return False

    for product in products:
        name = product.get("name") or "Product"
        try:
            price = float(product.get("price") or 0)
        except (TypeError, ValueError):
            price = 0.0
        description = product.get("description") or ""
        caption = f"{name} - KES {price:,.0f}"
        if description:
            caption += f"\n{description}"
        photo_url = product.get("photo_url")
        if photo_url:
            await messaging.send_image_message(to, photo_url, caption, business_id)
        else:
            await messaging.send_text_message(to, caption, business_id)

    await messaging.send_text_message(to, "Reply with what you want to order.", business_id)
    return True


async def send_offer_to_customers(
    business_id: str, settings: BusinessSettings, message: str
) -> tuple:
    """Send an offer to opted-in customers, respecting the monthly limit."""
    if not settings.offers_enabled:
        return False, "Offers are turned off for this business."
    used = database.count_offers_this_month(business_id)
    if used >= settings.offers_monthly_limit:
        return False, f"Monthly offer limit reached ({settings.offers_monthly_limit})."
    customers = database.get_opted_in_customers(business_id)
    if not customers:
        return False, "No customers have opted in to offers."

    body = f"Offer from {settings.business_name}: {message}"
    delivered = []
    for customer in customers:
        phone = customer.get("phone")
        if not phone:
            continue
        if await messaging.send_text_message(phone, body, business_id):
            delivered.append(phone)
    if not delivered:
        return False, "Offer was not sent. Please try again."

    offer = database.create_offer(business_id, message, settings.offers_monthly_limit)
    if not offer:
        return False, "Offer was sent, but could not be saved."
    offer_id = offer.get("id")
    if offer_id:
        for phone in delivered:
            database.add_offer_recipient(offer_id, phone)
        database.update_offer_sent_count(offer_id, len(delivered))
    return True, f"Offer sent to {len(delivered)} customer(s)."
