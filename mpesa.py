"""M-Pesa STK Push using the Safaricom Daraja API.

Step 5: send a payment request and let the callback confirm it.
"""

import base64
import datetime
import os
from typing import Optional, Tuple

import httpx


def _base_url() -> str:
    return os.getenv("DARAJA_BASE_URL", "https://sandbox.safaricom.co.ke")


async def get_access_token() -> Optional[str]:
    consumer_key = os.getenv("DARAJA_CONSUMER_KEY", "")
    consumer_secret = os.getenv("DARAJA_CONSUMER_SECRET", "")
    if not consumer_key or not consumer_secret:
        return None
    url = f"{_base_url()}/oauth/v1/generate?grant_type=client_credentials"
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(url, auth=(consumer_key, consumer_secret))
        if response.status_code != 200:
            print(f"Daraja token error: {response.status_code}")
            return None
        return response.json().get("access_token")
    except Exception as error:  # noqa: BLE001
        print(f"Daraja token exception: {type(error).__name__}")
        return None


def _timestamp() -> str:
    return datetime.datetime.now().strftime("%Y%m%d%H%M%S")


def _password(shortcode: str, passkey: str, timestamp: str) -> str:
    raw = f"{shortcode}{passkey}{timestamp}"
    return base64.b64encode(raw.encode("utf-8")).decode("utf-8")


async def stk_push(
    phone: str,
    amount: float,
    account_reference: str,
    callback_url: str,
) -> Tuple[bool, Optional[str], str]:
    """Send an STK Push. Returns (success, checkout_request_id, message)."""
    shortcode = os.getenv("DARAJA_SHORTCODE", "")
    passkey = os.getenv("DARAJA_PASSKEY", "")
    if not shortcode or not passkey:
        return False, None, "Missing Daraja shortcode or passkey."

    token = await get_access_token()
    if not token:
        return False, None, "Could not get Daraja access token."

    timestamp = _timestamp()
    password = _password(shortcode, passkey, timestamp)
    # Normalize phone to 2547XXXXXXXX
    digits = phone.strip().replace("+", "").replace(" ", "")
    if digits.startswith("0"):
        digits = "254" + digits[1:]
    if digits.startswith("7") or digits.startswith("1"):
        digits = "254" + digits

    url = f"{_base_url()}/mpesa/stkpush/v1/processrequest"
    headers = {"Authorization": f"Bearer {token}"}
    payload = {
        "BusinessShortCode": shortcode,
        "Password": password,
        "Timestamp": timestamp,
        "TransactionType": "CustomerPayBillOnline",
        "Amount": int(round(amount)),
        "PartyA": digits,
        "PartyB": shortcode,
        "PhoneNumber": digits,
        "CallBackURL": callback_url,
        "AccountReference": account_reference[:12],
        "TransactionDesc": "Payment",
    }
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(url, headers=headers, json=payload)
        data = response.json()
        if response.status_code == 200 and data.get("ResponseCode") == "0":
            return True, data.get("CheckoutRequestID"), data.get("CustomerMessage", "Sent")
        return False, None, data.get("errorMessage") or data.get("ResponseDescription") or "STK push failed."
    except Exception as error:  # noqa: BLE001
        print(f"STK push exception: {type(error).__name__}")
        return False, None, "STK push failed."
