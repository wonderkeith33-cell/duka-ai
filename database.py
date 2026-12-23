"""Supabase (Postgres) database access.

Step 4: save orders and bookings. Other steps build on these helpers.
"""

import os
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from supabase import create_client, Client

_client: Optional[Client] = None


def get_client() -> Optional[Client]:
    """Return a Supabase client, or None if not configured."""
    global _client
    if _client is not None:
        return _client
    url = os.getenv("SUPABASE_URL", "")
    key = os.getenv("SUPABASE_KEY", "")
    if not url or not key:
        return None
    try:
        _client = create_client(url, key)
    except Exception as error:  # noqa: BLE001
        print(f"Supabase client error: {type(error).__name__}")
        _client = None
    return _client


KENYA_TZ = timezone(timedelta(hours=3))


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _day_bounds_utc(day=None) -> tuple[str, str]:
    """Return start and end UTC timestamps for one day in Kenya time."""
    local_day = day or datetime.now(KENYA_TZ).date()
    start_local = datetime(local_day.year, local_day.month, local_day.day, tzinfo=KENYA_TZ)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(timezone.utc).isoformat(), end_local.astimezone(timezone.utc).isoformat()


def claim_message_id(business_id: str, message_id: str) -> bool:
    """Return True if this Meta message ID is new, False if it was already handled."""
    client = get_client()
    if client is None:
        return True
    try:
        client.table("processed_messages").insert(
            {"message_id": message_id, "business_id": business_id, "created_at": _now()}
        ).execute()
        return True
    except Exception as error:  # noqa: BLE001
        if getattr(error, "code", "") == "23505":
            return False
        print(f"claim_message_id error: {type(error).__name__}")
        return True


def _recent_duplicate(table: str, business_id: str, customer_phone: str, details: str) -> bool:
    """True if the same pending record was saved in the last 5 minutes."""
    client = get_client()
    if client is None:
        return False
    try:
        cutoff = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
        result = (
            client.table(table)
            .select("id")
            .eq("business_id", business_id)
            .eq("customer_phone", customer_phone)
            .eq("details" if table == "orders" else "service", details)
            .eq("status", "pending")
            .gte("created_at", cutoff)
            .limit(1)
            .execute()
        )
        return bool(result.data)
    except Exception:  # noqa: BLE001
        return False


def save_order(
    business_id: str,
    customer_phone: str,
    details: str,
    amount: Optional[float] = None,
    status: str = "pending",
    checkout_request_id: Optional[str] = None,
) -> Optional[dict]:
    client = get_client()
    if client is None:
        print("Supabase not configured; order not saved.")
        return None
    if _recent_duplicate("orders", business_id, customer_phone, details):
        return None  # idempotent: do not create a duplicate
    row = {
        "business_id": business_id,
        "customer_phone": customer_phone,
        "details": details,
        "amount": amount,
        "status": status,
        "checkout_request_id": checkout_request_id,
        "created_at": _now(),
    }
    try:
        result = client.table("orders").insert(row).execute()
        return result.data[0] if result.data else None
    except Exception as error:  # noqa: BLE001
        print(f"save_order error: {type(error).__name__}")
        return None


def save_booking(
    business_id: str,
    customer_phone: str,
    service: str,
    booking_time: str,
    status: str = "pending",
) -> Optional[dict]:
    client = get_client()
    if client is None:
        print("Supabase not configured; booking not saved.")
        return None
    if _recent_duplicate("bookings", business_id, customer_phone, service):
        return None  # idempotent: do not create a duplicate
    row = {
        "business_id": business_id,
        "customer_phone": customer_phone,
        "service": service,
        "booking_time": booking_time,
        "status": status,
        "created_at": _now(),
    }
    try:
        result = client.table("bookings").insert(row).execute()
        return result.data[0] if result.data else None
    except Exception as error:  # noqa: BLE001
        print(f"save_booking error: {type(error).__name__}")
        return None


def get_business_row(business_id: str) -> Optional[dict]:
    client = get_client()
    if client is None:
        return None
    try:
        result = (
            client.table("businesses")
            .select("*")
            .eq("phone_number_id", business_id)
            .limit(1)
            .execute()
        )
        if result.data:
            return result.data[0]
    except Exception as error:  # noqa: BLE001
        print(f"get_business_row error: {type(error).__name__}")
    return None


def get_pending_order(business_id: str, customer_phone: str) -> Optional[dict]:
    """Latest pending order for a customer without a checkout request yet."""
    client = get_client()
    if client is None:
        return None
    try:
        result = (
            client.table("orders")
            .select("*")
            .eq("business_id", business_id)
            .eq("customer_phone", customer_phone)
            .eq("status", "pending")
            .is_("checkout_request_id", "null")
            .order("created_at", desc=True)
            .limit(1)
            .execute()
        )
        return result.data[0] if result.data else None
    except Exception as error:  # noqa: BLE001
        print(f"get_pending_order error: {type(error).__name__}")
        return None


def get_order_by_checkout(checkout_request_id: str) -> Optional[dict]:
    client = get_client()
    if client is None:
        return None
    try:
        result = (
            client.table("orders")
            .select("*")
            .eq("checkout_request_id", checkout_request_id)
            .limit(1)
            .execute()
        )
        return result.data[0] if result.data else None
    except Exception as error:  # noqa: BLE001
        print(f"get_order_by_checkout error: {type(error).__name__}")
        return None


def attach_checkout(order_id: str, checkout_request_id: str, amount: float) -> None:
    client = get_client()
    if client is None:
        return
    try:
        client.table("orders").update(
            {"checkout_request_id": checkout_request_id, "amount": amount}
        ).eq("id", order_id).execute()
    except Exception as error:  # noqa: BLE001
        print(f"attach_checkout error: {type(error).__name__}")


def update_order_payment(
    checkout_request_id: str, status: str, receipt: Optional[str] = None, amount: Optional[float] = None
) -> None:
    client = get_client()
    if client is None:
        return
    update = {"status": status}
    if receipt:
        update["mpesa_receipt"] = receipt
    if amount is not None:
        update["amount"] = amount
    try:
        client.table("orders").update(update).eq("checkout_request_id", checkout_request_id).execute()
    except Exception as error:  # noqa: BLE001
        print(f"update_order_payment error: {type(error).__name__}")


def update_order_status(order_id: str, status: str) -> bool:
    """Set an order status by order ID. Return True when the update ran."""
    client = get_client()
    if client is None:
        return False
    try:
        client.table("orders").update({"status": status}).eq("id", order_id).execute()
        return True
    except Exception as error:  # noqa: BLE001
        print(f"update_order_status error: {type(error).__name__}")
        return False


def get_recent_orders(business_id: str, limit: int = 10) -> Optional[list]:
    """Return the newest orders for one business, or None when loading fails."""
    client = get_client()
    if client is None:
        return None
    try:
        result = (
            client.table("orders")
            .select("*")
            .eq("business_id", business_id)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return result.data or []
    except Exception as error:  # noqa: BLE001
        print(f"get_recent_orders error: {type(error).__name__}")
        return None


def save_failed_message(business_id: str, to_phone: str, reason: str) -> None:
    """Save a failed WhatsApp send so the owner can see it."""
    client = get_client()
    if client is None:
        return
    row = {
        "business_id": business_id,
        "to_phone": to_phone,
        "reason": reason,
        "created_at": _now(),
    }
    try:
        client.table("failed_messages").insert(row).execute()
    except Exception as error:  # noqa: BLE001
        print(f"save_failed_message error: {type(error).__name__}")


def get_recent_failed_messages(business_id: str, limit: int = 10) -> Optional[list]:
    """Return the newest failed WhatsApp sends, or None when loading fails."""
    client = get_client()
    if client is None:
        return None
    try:
        result = (
            client.table("failed_messages")
            .select("*")
            .eq("business_id", business_id)
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
        )
        return result.data or []
    except Exception as error:  # noqa: BLE001
        print(f"get_recent_failed_messages error: {type(error).__name__}")
        return None


def get_orders_today(business_id: str) -> list:
    client = get_client()
    if client is None:
        return []
    try:
        start, end = _day_bounds_utc()
        result = (
            client.table("orders")
            .select("*")
            .eq("business_id", business_id)
            .gte("created_at", start)
            .lt("created_at", end)
            .execute()
        )
        return result.data or []
    except Exception as error:  # noqa: BLE001
        print(f"get_orders_today error: {type(error).__name__}")
        return []


def get_bookings_today(business_id: str) -> list:
    client = get_client()
    if client is None:
        return []
    try:
        start, end = _day_bounds_utc()
        result = (
            client.table("bookings")
            .select("*")
            .eq("business_id", business_id)
            .gte("created_at", start)
            .lt("created_at", end)
            .execute()
        )
        return result.data or []
    except Exception as error:  # noqa: BLE001
        print(f"get_bookings_today error: {type(error).__name__}")
        return []


def get_bookings_for_business(business_id: str) -> list:
    client = get_client()
    if client is None:
        return []
    try:
        result = (
            client.table("bookings")
            .select("*")
            .eq("business_id", business_id)
            .execute()
        )
        return result.data or []
    except Exception as error:  # noqa: BLE001
        print(f"get_bookings error: {type(error).__name__}")
        return []


def upsert_customer(business_id: str, phone: str, opted_in_offers: Optional[bool] = None) -> None:
    client = get_client()
    if client is None:
        return
    try:
        row = {"business_id": business_id, "phone": phone}
        if opted_in_offers is not None:
            row["opted_in_offers"] = opted_in_offers
        client.table("customers").upsert(row, on_conflict="business_id,phone").execute()
    except Exception as error:  # noqa: BLE001
        print(f"upsert_customer error: {type(error).__name__}")


def delete_customer_data(business_id: str, phone: str) -> None:
    """Delete a customer's data (privacy)."""
    client = get_client()
    if client is None:
        return
    try:
        client.table("orders").delete().eq("business_id", business_id).eq("customer_phone", phone).execute()
        client.table("bookings").delete().eq("business_id", business_id).eq("customer_phone", phone).execute()
        client.table("customers").delete().eq("business_id", business_id).eq("phone", phone).execute()
    except Exception as error:  # noqa: BLE001
        print(f"delete_customer_data error: {type(error).__name__}")


def get_businesses() -> list:
    client = get_client()
    if client is None:
        return []
    try:
        result = client.table("businesses").select("*").execute()
        return result.data or []
    except Exception as error:  # noqa: BLE001
        print(f"get_businesses error: {type(error).__name__}")
        return []


def mark_daily_summary_sent(business_id: str, sent_date: str) -> None:
    client = get_client()
    if client is None:
        return
    try:
        client.table("businesses").update(
            {"daily_summary_last_sent": sent_date}
        ).eq("phone_number_id", business_id).execute()
    except Exception as error:  # noqa: BLE001
        print(f"mark_daily_summary_sent error: {type(error).__name__}")


def mark_booking_reminder_sent(booking_id: str, kind: str) -> None:
    client = get_client()
    if client is None:
        return
    field = "reminder_day_before_sent" if kind == "day_before" else "reminder_two_hours_sent"
    try:
        client.table("bookings").update({field: True}).eq("id", booking_id).execute()
    except Exception as error:  # noqa: BLE001
        print(f"mark_booking_reminder_sent error: {type(error).__name__}")


def get_products(business_id: str) -> list:
    client = get_client()
    if client is None:
        return []
    try:
        result = (
            client.table("products")
            .select("*")
            .eq("business_id", business_id)
            .order("name")
            .execute()
        )
        return result.data or []
    except Exception as error:  # noqa: BLE001
        print(f"get_products error: {type(error).__name__}")
        return []


def count_offers_this_month(business_id: str) -> int:
    client = get_client()
    if client is None:
        return 0
    try:
        local_now = datetime.now(KENYA_TZ)
        month_start = (
            datetime(local_now.year, local_now.month, 1, tzinfo=KENYA_TZ)
            .astimezone(timezone.utc)
            .isoformat()
        )
        result = (
            client.table("offers")
            .select("id")
            .eq("business_id", business_id)
            .gte("created_at", month_start)
            .execute()
        )
        return len(result.data or [])
    except Exception as error:  # noqa: BLE001
        print(f"count_offers_this_month error: {type(error).__name__}")
        return 0


def create_offer(business_id: str, message: str, monthly_limit: int = 1) -> Optional[dict]:
    client = get_client()
    if client is None:
        return None
    row = {
        "business_id": business_id,
        "message": message,
        "monthly_limit": monthly_limit,
        "sent_count": 0,
        "created_at": _now(),
    }
    try:
        result = client.table("offers").insert(row).execute()
        return result.data[0] if result.data else None
    except Exception as error:  # noqa: BLE001
        print(f"create_offer error: {type(error).__name__}")
        return None


def get_opted_in_customers(business_id: str) -> list:
    client = get_client()
    if client is None:
        return []
    try:
        result = (
            client.table("customers")
            .select("phone")
            .eq("business_id", business_id)
            .eq("opted_in_offers", True)
            .execute()
        )
        return result.data or []
    except Exception as error:  # noqa: BLE001
        print(f"get_opted_in_customers error: {type(error).__name__}")
        return []


def add_offer_recipient(offer_id: str, phone: str) -> None:
    client = get_client()
    if client is None:
        return
    try:
        client.table("offer_recipients").insert(
            {"offer_id": offer_id, "customer_phone": phone}
        ).execute()
    except Exception as error:  # noqa: BLE001
        print(f"add_offer_recipient error: {type(error).__name__}")


def update_offer_sent_count(offer_id: str, sent_count: int) -> None:
    client = get_client()
    if client is None:
        return
    try:
        client.table("offers").update({"sent_count": sent_count}).eq("id", offer_id).execute()
    except Exception as error:  # noqa: BLE001
        print(f"update_offer_sent_count error: {type(error).__name__}")
