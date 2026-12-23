"""WhatsApp message sending helpers."""

import os

import httpx


async def _send_message(payload: dict, phone_number_id: str = "") -> None:
    if not phone_number_id:
        phone_number_id = os.getenv("META_PHONE_NUMBER_ID", "")
    access_token = os.getenv("META_ACCESS_TOKEN", "")
    if not phone_number_id or not access_token:
        print("WhatsApp send skipped: missing META_PHONE_NUMBER_ID or META_ACCESS_TOKEN")
        return
    url = f"https://graph.facebook.com/v19.0/{phone_number_id}/messages"
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(url, headers=headers, json=payload)
    except httpx.HTTPError as error:
        print(f"WhatsApp send error: {type(error).__name__}")
        return
    if response.status_code >= 400:
        print(f"WhatsApp send failed: {response.status_code}")


async def send_text_message(to: str, body: str, phone_number_id: str = "") -> None:
    """Send a plain text WhatsApp message."""
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "text",
        "text": {"body": body},
    }
    await _send_message(payload, phone_number_id)


async def send_image_message(to: str, image_url: str, caption: str, phone_number_id: str = "") -> None:
    """Send an image with a caption on WhatsApp."""
    payload = {
        "messaging_product": "whatsapp",
        "to": to,
        "type": "image",
        "image": {"link": image_url, "caption": caption},
    }
    await _send_message(payload, phone_number_id)
