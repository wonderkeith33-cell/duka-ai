"""WhatsApp message sending helpers."""

import asyncio
import os

import httpx

import database
from settings import get_business_settings

RETRY_DELAYS = (1.0, 2.0)
MAX_SEND_ATTEMPTS = len(RETRY_DELAYS) + 1


def _is_retryable_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


def _record_failed_send(phone_number_id: str, to: str, reason: str) -> None:
    """Save a failed WhatsApp send in the database. Never stop the send flow."""
    try:
        database.save_failed_message(phone_number_id, to, reason)
    except Exception as error:
        print(f"Failed message save error: {type(error).__name__}")


def _same_phone(first: str, second: str) -> bool:
    """True when two phone numbers are the same after simple cleanup."""
    def norm(value: str) -> str:
        digits = str(value or "").replace("+", "").replace(" ", "")
        if digits.startswith("0"):
            digits = "254" + digits[1:]
        return digits

    return bool(first) and norm(first) == norm(second)


async def _notify_owner_of_failure(
    to: str, phone_number_id: str, reason: str
) -> bool:
    """Tell the business owner that a WhatsApp message could not be sent."""
    settings = get_business_settings(phone_number_id)
    owner_phone = settings.owner_phone
    if not owner_phone or _same_phone(owner_phone, to):
        return False
    body = (
        f"WhatsApp message to {to or 'unknown number'} failed. "
        f"Reason: {reason}."
    )
    payload = {
        "messaging_product": "whatsapp",
        "to": owner_phone,
        "type": "text",
        "text": {"body": body},
    }
    return await _send_message(payload, phone_number_id, notify_owner=False)


async def _send_message(
    payload: dict, phone_number_id: str = "", notify_owner: bool = True
) -> bool:
    """Send a payload to Meta and return True only when it is accepted."""
    if not phone_number_id:
        phone_number_id = os.getenv("META_PHONE_NUMBER_ID", "")
    access_token = os.getenv("META_ACCESS_TOKEN", "")
    if not phone_number_id or not access_token:
        print("WhatsApp send skipped: missing META_PHONE_NUMBER_ID or META_ACCESS_TOKEN")
        return False
    url = f"https://graph.facebook.com/v19.0/{phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    for attempt in range(MAX_SEND_ATTEMPTS):
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                response = await client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as error:
            print(f"WhatsApp send error: {type(error).__name__}")
            failure_reason = type(error).__name__
        else:
            if 200 <= response.status_code < 300:
                return True
            print(f"WhatsApp send failed: {response.status_code}")
            failure_reason = f"HTTP {response.status_code}"
            if not _is_retryable_status(response.status_code):
                _record_failed_send(phone_number_id, payload.get("to", ""), failure_reason)
                return False
        if attempt < MAX_SEND_ATTEMPTS - 1:
            await asyncio.sleep(RETRY_DELAYS[attempt])
    _record_failed_send(phone_number_id, payload.get("to", ""), failure_reason)
    if notify_owner:
        try:
            await _notify_owner_of_failure(
                payload.get("to", ""), phone_number_id, failure_reason
            )
        except Exception as error:
            print(f"Owner alert error: {type(error).__name__}")
    return False


async def send_text_message(to: str, body: str, phone_number_id: str = "") -> bool:
    """Send a plain text WhatsApp message and report whether it was accepted."""
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body},
    }
    return await _send_message(payload, phone_number_id)


async def send_image_message(to: str, image_url: str, caption: str, phone_number_id: str = "") -> bool:
    """Send an image with a caption on WhatsApp and report whether it was accepted."""
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "image",
        "image": {"link": image_url, "caption": caption},
    }
    return await _send_message(payload, phone_number_id)
