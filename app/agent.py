"""Turn one incoming message into a draft reply."""
from app.llm import chat_completion
from app.log import log_event
from app.memory import get_history
from app.stt import transcribe_base64_audio
from app.style_retrieval import retrieve_examples
from app.vision import caption_base64_image


def _resolve_media(message_type: str, raw_text: str, media: str | None) -> str | None:
    """Text the model can read, or None when the media cannot be understood."""
    if message_type == "text":
        return raw_text
    try:
        if message_type == "voice" and media:
            return transcribe_base64_audio(media) or None
        if message_type == "image" and media:
            text = f"[Image received] (auto description, not their words): {caption_base64_image(media)}"
            return f"{text} | Their message with it: {raw_text}" if raw_text else text
    except Exception as err:  # optional local models may be missing
        log_event("media_unreadable", level="warning", type=message_type, error=type(err).__name__)
    return None


def _examples(text: str) -> list[dict]:
    try:
        return retrieve_examples(text)
    except Exception as err:  # style is a bonus: never block a reply
        log_event("style_retrieval_skipped", level="warning", error=type(err).__name__)
        return []


def run_agent(contact_id: str, message_type: str, raw_text: str, media_base64: str | None) -> dict:
    history = get_history(contact_id)
    text = _resolve_media(message_type, raw_text, media_base64)
    if text is None:
        label = f"[{message_type} message] {raw_text}".strip()
        return {"resolved_text": label, "history": history, "reply_text": "",
                "grounded": False, "needs_owner": True}
    examples = [] if message_type == "image" else _examples(text)
    result = chat_completion(text, history, message_type=message_type, examples=examples)
    return {"resolved_text": text, "history": history, "reply_text": result["reply"],
            "grounded": result["grounded"], "needs_owner": result["needs_owner"]}
