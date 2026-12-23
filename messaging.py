"""WhatsApp message sending helpers."""

import asyncio
import os

import httpx

RETRY_DELAYS = (1.0, 2.0)
MAX_SEND_ATTEMPTS = len(RETRY_DELAYS) + 1


def _is_retryable_status(status_code: int) -> bool:
    return status_code == 429 or status_code >= 500


async def _send_message(payload: dict, phone_number_id: str = "") -> bool:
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
        else:
            if 200 <= response.status_code < 300:
                return True
            print(f"WhatsApp send failed: {response.status_code}")
            if not _is_retryable_status(response.status_code):
                return False
        if attempt == MAX_SEND_ATTEMPTS - 1:
            return False
        await asyncio.sleep(RETRY_DELAYS[attempt])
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
