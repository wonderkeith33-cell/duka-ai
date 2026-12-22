"""Supabase (Postgres) database access.

Step 4: save orders and bookings. Other steps build on these helpers.
"""

import os
from datetime import datetime, timezone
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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _recent_duplicate(table: str, business_id: str, customer_phone: str, details: str) -> bool:
    """True if the same pending record was saved in the last 5 minutes."""
    client = get_client()
    if client is None:
        return False
    try:
        from datetime import datetime, timedelta, timezone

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


def get_orders_today(business_id: str) -> list:
    client = get_client()
    if client is None:
        return []
    try:
        today = datetime.now(timezone.utc).date().isoformat()
        result = (
            client.table("orders")
            .select("*")
            .eq("business_id", business_id)
            .gte("created_at", today)
            .execute()
        )
        return result.data or []
    except Exception as error:  # noqa: BLE001
        print(f"get_orders_today error: {type(error).__name__}")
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


def upsert_customer(business_id: str, phone: str, opted_in_offers: bool = False) -> None:
    client = get_client()
    if client is None:
        return
    try:
        client.table("customers").upsert(
            {
                "business_id": business_id,
                "phone": phone,
                "opted_in_offers": opted_in_offers,
            },
            on_conflict="business_id,phone",
        ).execute()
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
