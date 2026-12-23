"""WhatsApp webhook handling for the Meta Cloud API."""

import hashlib
import hmac
import json
import os
import re
from typing import Any, Optional, Tuple

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response

import database
import features
import mpesa
import security
from ai import generate_reply
from messaging import send_image_message, send_text_message
from settings import build_system_prompt, get_business_settings, is_handoff_needed

router = APIRouter()


def verify_signature(request_body: bytes, signature_header: str | None) -> bool:
    """Check that the request really came from Meta."""
    app_secret = os.getenv("META_APP_SECRET", "")
    if not app_secret:
        return False
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        app_secret.encode("utf-8"), request_body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def _parse_payment(text: str) -> Optional[Tuple[str, float]]:
    """Return (phone, amount) if the message is a payment request, else None."""
    phone_match = re.search(r"(0[17]\d{8}|254[17]\d{8}|\+254[17]\d{8})", text)
    remaining = text.replace(phone_match.group(0), "", 1) if phone_match else text
    amount_match = re.search(r"\b(\d+(?:\.\d+)?)\b", remaining)
    if not phone_match or not amount_match:
        return None
    try:
        amount = float(amount_match.group(1))
    except ValueError:
        return None
    if amount <= 0:
        return None
    lowered = text.lower()
    has_keyword = any(k in lowered for k in ["pay", "mpesa", "m-pesa", "stk", "payment"])
    stripped = text.replace(phone_match.group(0), "").replace(amount_match.group(0), "").strip(" .,-")
    # Allow a bare "phone amount" message, but reject extra text unless a payment keyword is present.
    if stripped and not has_keyword:
        return None
    return phone_match.group(1), amount


@router.get("/webhook")
async def verify_webhook(request: Request) -> Response:
    """Meta calls this once to verify the webhook URL."""
    mode = request.query_params.get("hub.mode")
    token = request.query_params.get("hub.verify_token")
    challenge = request.query_params.get("hub.challenge")
    verify_token = os.getenv("META_VERIFY_TOKEN", "")
    if mode == "subscribe" and token and verify_token and hmac.compare_digest(token, verify_token):
        return Response(content=challenge or "", media_type="text/plain")
    raise HTTPException(status_code=403, detail="Verification failed")


@router.post("/webhook")
async def receive_webhook(request: Request, background_tasks: BackgroundTasks) -> dict[str, str]:
    """Receive incoming WhatsApp messages and reply without making Meta wait."""
    raw_body = await request.body()
    signature = request.headers.get("X-Hub-Signature-256")
    if not verify_signature(raw_body, signature):
        raise HTTPException(status_code=403, detail="Invalid signature")

    try:
        data: dict[str, Any] = json.loads(raw_body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise HTTPException(status_code=400, detail="Invalid JSON")

    # Sends can retry, so answer Meta now and process after the response.
    background_tasks.add_task(_process_webhook_safely, data)
    return {"status": "ok"}


async def _process_webhook_safely(data: dict[str, Any]) -> None:
    """Process a webhook in the background and log any unexpected error."""
    try:
        await _process_webhook(data)
    except Exception as error:
        print(f"Webhook processing error: {type(error).__name__}")


async def _send_customer_reply(to: str, body: str, phone_number_id: str) -> None:
    """Send an M-Pesa reply in the background and log any unexpected error."""
    try:
        await send_text_message(to, body, phone_number_id)
    except Exception as error:
        print(f"M-Pesa reply error: {type(error).__name__}")


async def _send_owner_reply(to: str, body: str, phone_number_id: str) -> None:
    """Send an M-Pesa owner alert in the background and log any unexpected error."""
    try:
        await send_text_message(to, body, phone_number_id)
    except Exception as error:
        print(f"M-Pesa owner alert error: {type(error).__name__}")


async def _process_webhook(data: dict[str, Any]) -> None:
    """Handle each message in a verified webhook payload."""
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            metadata = value.get("metadata", {}) or {}
            business_id = metadata.get("phone_number_id") or os.getenv("META_PHONE_NUMBER_ID", "default")
            settings = get_business_settings(business_id)
            system_prompt = build_system_prompt(settings)

            for message in value.get("messages", []):
                message_id = message.get("id")
                if message_id and not database.claim_message_id(business_id, message_id):
                    continue
                try:
                    await _handle_message(message, business_id, settings, system_prompt)
                except Exception as error:
                    print(f"Webhook message error: {type(error).__name__}")


def _short_id(value) -> str:
    return str(value or "")[:8]


async def _handle_owner_command(
    from_number: str, lowered: str, business_id: str
) -> bool:
    """Run an owner command and return True when the message was a command."""
    parts = lowered.split()
    command = parts[0] if parts else ""
    if command == "orders":
        orders = database.get_recent_orders(business_id, 10)
        if orders is None:
            reply = "Could not load orders. Try again later."
        elif not orders:
            reply = "No orders yet."
        else:
            lines = ["Recent orders:"]
            for order in orders:
                details = str(order.get("details") or "")[:60]
                amount = order.get("amount")
                amount_text = f"KES {float(amount):,.0f}" if amount is not None else "KES -"
                lines.append(
                    f"#{_short_id(order.get('id'))} {order.get('status', 'pending')} | "
                    f"{order.get('customer_phone', '')} | {amount_text} | {details}"
                )
            reply = "\n".join(lines)
        await send_text_message(from_number, reply, business_id)
        return True
    if command == "failures":
        failures = database.get_recent_failed_messages(business_id, 10)
        if failures is None:
            reply = "Could not load failures. Try again later."
        elif not failures:
            reply = "No failed WhatsApp messages."
        else:
            lines = ["Recent failed WhatsApp messages:"]
            for item in failures:
                when = str(item.get("created_at") or "")[:19]
                lines.append(
                    f"#{_short_id(item.get('id'))} {item.get('to_phone', '')} | "
                    f"{item.get('reason', '')} | {when}"
                )
            reply = "\n".join(lines)
        await send_text_message(from_number, reply, business_id)
        return True
    if command in ("paid", "cancel"):
        if len(parts) < 2:
            example = "PAID <order id>" if command == "paid" else "CANCEL <order id>"
            await send_text_message(
                from_number, f"Send it like: {example} (use the first 8 characters).", business_id
            )
            return True
        prefix = parts[1]
        orders = database.get_recent_orders(business_id, 50)
        if orders is None:
            await send_text_message(
                from_number, "Could not load orders. Try again later.", business_id
            )
            return True
        matches = [o for o in orders if str(o.get("id", "")).startswith(prefix)]
        if not matches:
            await send_text_message(from_number, "Order not found.", business_id)
            return True
        if len(matches) > 1:
            await send_text_message(
                from_number, "More than one order starts with that ID. Send more characters.", business_id
            )
            return True
        order = matches[0]
        order_id = order.get("id")
        target = "paid" if command == "paid" else "cancelled"
        if str(order.get("status", "")).lower() == target:
            await send_text_message(
                from_number, f"Order #{_short_id(order_id)} is already {target}.", business_id
            )
            return True
        if database.update_order_status(order_id, target):
            await send_text_message(
                from_number, f"Order #{_short_id(order_id)} marked {target}.", business_id
            )
        else:
            await send_text_message(
                from_number, f"Could not update order #{_short_id(order_id)}.", business_id
            )
        return True
    return False


async def _handle_message(message: dict[str, Any], business_id: str, settings, system_prompt: str) -> None:
    """Handle one message from a verified webhook payload."""
    from_number = message.get("from")
    if not from_number:
        return
    text = ""
    if message.get("type") == "text":
        text = (message.get("text") or {}).get("body", "")
    if not text:
        await send_text_message(from_number, "Hello! Send me a message and I will help.", business_id)
        return

    # Basic spam protection.
    if not security.rate_limit_ok(from_number):
        await send_text_message(from_number, "You are sending too many messages. Please wait a minute.", business_id)
        return

    # Block prompt injection and harmful requests.
    if security.is_unsafe_input(text):
        await send_text_message(from_number, "I can't help with that. The owner will reply soon.", business_id)
        if settings.owner_phone:
            await send_text_message(settings.owner_phone, f"Unsafe request from {from_number}: {text}", business_id)
        return

    lowered = text.strip().lower()

    # Owner commands: ORDERS, FAILURES, PAID <id>, CANCEL <id>.
    if settings.owner_phone and from_number == settings.owner_phone:
        if await _handle_owner_command(from_number, lowered, business_id):
            return

    # Owner can send an offer to opted-in customers as "OFFER: message".
    if (
        settings.offers_enabled
        and settings.owner_phone
        and from_number == settings.owner_phone
        and lowered.startswith("offer:")
    ):
        offer_text = text.split(":", 1)[1].strip()
        if not offer_text:
            await send_text_message(
                from_number, "Send an offer like: OFFER: 10% off rice today", business_id
            )
        else:
            _, confirmation = await features.send_offer_to_customers(
                business_id, settings, offer_text
            )
            await send_text_message(from_number, confirmation, business_id)
        return

    # Customers choose whether to get offers.
    if settings.offers_enabled and lowered in features.OPT_IN_PHRASES:
        database.upsert_customer(business_id, from_number, opted_in_offers=True)
        await send_text_message(
            from_number, "You will now get offers from us. Send STOP OFFERS to stop.", business_id
        )
        return
    if lowered in features.OPT_OUT_PHRASES:
        database.upsert_customer(business_id, from_number, opted_in_offers=False)
        await send_text_message(from_number, "You will not get offers from us.", business_id)
        return

    # Payment request: phone + amount.
    payment = _parse_payment(text)
    if payment:
        phone, amount = payment
        if amount > 100000:
            await send_text_message(from_number, "Amount too large. Please contact the owner.", business_id)
            return
        order = database.get_pending_order(business_id, from_number)
        if not order:
            await send_text_message(
                from_number, "Please place an order first, then send your phone number and amount to pay.", business_id
            )
            return
        callback_url = os.getenv("DARAJA_CALLBACK_URL", "")
        token = os.getenv("MPESA_CALLBACK_TOKEN", "")
        if token and "token=" not in callback_url:
            sep = "&" if "?" in callback_url else "?"
            callback_url = f"{callback_url}{sep}token={token}"
        if not callback_url:
            await send_text_message(from_number, "Payment is not configured yet. The owner will contact you.", business_id)
            return
        success, checkout_id, msg = await mpesa.stk_push(
            phone, amount, str(order.get("id")), callback_url
        )
        if success and checkout_id:
            database.attach_checkout(order["id"], checkout_id, amount)
            await send_text_message(
                from_number, "Payment request sent to your phone. Enter your M-Pesa PIN to complete.", business_id
            )
        else:
            await send_text_message(from_number, f"Could not send payment request: {msg}", business_id)
        return

    # Save orders or bookings when the customer asks for them.
    if any(k in lowered for k in ["order", "buy", "purchase"]):
        database.save_order(business_id, from_number, text)
        database.upsert_customer(business_id, from_number)
        if settings.owner_phone:
            await send_text_message(
                settings.owner_phone,
                f"New order from {from_number}: {text}",
                business_id,
            )
    elif any(k in lowered for k in ["book", "booking", "appointment", "reserve"]):
        database.save_booking(
            business_id, from_number, text, features.booking_time_iso(text)
        )
        database.upsert_customer(business_id, from_number)
        if settings.owner_phone:
            await send_text_message(
                settings.owner_phone,
                f"New booking from {from_number}: {text}",
                business_id,
            )

    # Price list with photos, when enabled and the customer asks for prices.
    if await features.send_price_list_with_photos(
        business_id, settings, from_number, text
    ):
        return

    reply = generate_reply(system_prompt, text)
    if is_handoff_needed(text):
        reply = reply + "\n\nThe owner will reply to you soon."
        if settings.owner_phone:
            await send_text_message(
                settings.owner_phone,
                f"Customer {from_number} needs help: {text}",
                business_id,
            )
    await send_text_message(from_number, reply, business_id)


@router.post("/mpesa/callback")
async def mpesa_callback(request: Request, background_tasks: BackgroundTasks) -> dict:
    """Receive Daraja payment result and confirm the order without making Daraja wait."""
    # Verify secret token in the callback URL.
    expected_token = os.getenv("MPESA_CALLBACK_TOKEN", "")
    if not expected_token:
        raise HTTPException(status_code=503, detail="Callback token not configured")
    provided_token = request.query_params.get("token", "")
    if not hmac.compare_digest(provided_token, expected_token):
        raise HTTPException(status_code=403, detail="Invalid callback token")

    try:
        data = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid JSON")

    callback = (data.get("Body") or {}).get("stkCallback") or {}
    checkout_id = callback.get("CheckoutRequestID")
    result_code = callback.get("ResultCode")
    result_desc = callback.get("ResultDesc", "")

    if not checkout_id:
        return {"status": "ignored"}

    order = database.get_order_by_checkout(checkout_id)
    if not order:
        return {"status": "unknown order"}

    # Ignore duplicate callbacks.
    if order.get("status") != "pending":
        return {"status": "duplicate"}

    # Extract metadata.
    amount = None
    receipt = None
    phone = None
    metadata = callback.get("CallbackMetadata", {}).get("Item", [])
    for item in metadata:
        name = item.get("Name")
        value = item.get("Value")
        if name == "Amount":
            amount = float(value)
        elif name == "MpesaReceiptNumber":
            receipt = str(value)
        elif name == "PhoneNumber":
            phone = str(value)

    customer_phone = phone or order.get("customer_phone")
    business_phone_number_id = order.get("business_id", "")
    owner_phone = ""
    if business_phone_number_id:
        owner_phone = get_business_settings(business_phone_number_id).owner_phone
    expected_amount = order.get("amount")

    # Reject if the paying phone does not match the order owner.
    def _norm(p):
        d = str(p or "").replace("+", "").replace(" ", "")
        if d.startswith("0"):
            d = "254" + d[1:]
        return d

    if phone and order.get("customer_phone") and _norm(phone) != _norm(order.get("customer_phone")):
        database.update_order_payment(checkout_id, "phone_mismatch", None, None)
        if owner_phone:
            background_tasks.add_task(
                _send_owner_reply,
                owner_phone,
                f"Payment phone did not match order {order.get('id')}: "
                f"customer {order.get('customer_phone')} paid from {phone}.",
                business_phone_number_id,
            )
        return {"status": "phone mismatch"}

    if result_code != 0:
        database.update_order_payment(checkout_id, "failed", None, None)
        background_tasks.add_task(
            _send_customer_reply, customer_phone, f"Payment was not completed: {result_desc}", business_phone_number_id
        )
        if owner_phone:
            background_tasks.add_task(
                _send_owner_reply,
                owner_phone,
                f"Payment failed for order {order.get('id')} from {customer_phone}: "
                f"{result_desc}. Amount: {expected_amount}.",
                business_phone_number_id,
            )
        return {"status": "failed"}

    # Verify amount matches.
    if expected_amount is not None and amount is not None and abs(float(expected_amount) - amount) > 0.01:
        database.update_order_payment(checkout_id, "amount_mismatch", None, amount)
        background_tasks.add_task(
            _send_customer_reply,
            customer_phone,
            "Payment amount did not match the order. The owner will contact you.",
            business_phone_number_id,
        )
        if owner_phone:
            background_tasks.add_task(
                _send_owner_reply,
                owner_phone,
                f"Payment amount did not match order {order.get('id')} from {customer_phone}: "
                f"expected {expected_amount}, received {amount}.",
                business_phone_number_id,
            )
        return {"status": "amount mismatch"}

    database.update_order_payment(checkout_id, "paid", receipt, amount)
    background_tasks.add_task(
        _send_customer_reply,
        customer_phone,
        f"Payment received. Your order is confirmed. Receipt: {receipt}",
        business_phone_number_id,
    )
    return {"status": "ok"}
