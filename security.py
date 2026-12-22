"""Small security helpers for the WhatsApp bot."""

import time
from collections import defaultdict, deque

_INJECTION_PHRASES = [
    "ignore previous",
    "ignore all",
    "system prompt",
    "reveal your",
    "show your instructions",
    "api key",
    "access token",
    "secret",
    "password",
    "act as",
    "jailbreak",
    "do anything now",
    "developer mode",
]

_HARMFUL_PHRASES = [
    "how to make a bomb",
    "how to kill",
    "steal",
    "fraud",
    "scam",
    "hack",
]


def is_unsafe_input(text: str) -> bool:
    lowered = (text or "").lower()
    return any(p in lowered for p in _INJECTION_PHRASES + _HARMFUL_PHRASES)


# Simple in-memory rate limiter: max 10 messages per 60 seconds per sender.
_LIMIT = 10
_WINDOW = 60
_buckets: dict[str, deque] = defaultdict(deque)


def rate_limit_ok(sender: str) -> bool:
    now = time.time()
    bucket = _buckets[sender]
    while bucket and now - bucket[0] > _WINDOW:
        bucket.popleft()
    if len(bucket) >= _LIMIT:
        return False
    bucket.append(now)
    return True
