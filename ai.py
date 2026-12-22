"""AI replies using Google Gemini.

The AI call lives in this file only, so you can swap the model later.
"""

import os

import google.generativeai as genai

MODEL_NAME = "gemini-1.5-flash"


def _configure() -> None:
    api_key = os.getenv("GEMINI_API_KEY", "")
    if not api_key:
        raise RuntimeError("Missing GEMINI_API_KEY")
    genai.configure(api_key=api_key)


def generate_reply(system_prompt: str, user_message: str) -> str:
    """Generate a reply. Returns a safe fallback if anything fails."""
    try:
        _configure()
        model = genai.GenerativeModel(
            model_name=MODEL_NAME,
            system_instruction=system_prompt,
        )
        response = model.generate_content(user_message)
        text = (response.text or "").strip()
        if not text:
            return "I am not sure about that. Let me ask the owner for you."
        return text
    except Exception as error:  # noqa: BLE001 - never crash the webhook
        print(f"AI error: {type(error).__name__}")
        return "Sorry, I am having trouble right now. The owner will reply soon."
