"""Chat model: the owner's persona prompt, JSON answer parsing and reply cleanup.

Env (all optional): USER_NAME, OWNER_GENDER (female|male), OWNER_TIMEZONE (IANA),
OPENAI_MODEL, OPENAI_API_KEY, ABOUT_ME_PATH, STRIP_PUNCTUATION (true|false).
"""
import json
import os
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from openai import OpenAI

ROOT = Path(__file__).resolve().parent.parent
STYLE_EXAMPLES_PATH = ROOT / "data" / "style_examples.md"
USER_NAME = os.getenv("USER_NAME") or "the owner"
OWNER_GENDER = os.getenv("OWNER_GENDER", "").strip().lower()
OWNER_TIMEZONE = os.getenv("OWNER_TIMEZONE", "").strip() or "UTC"


def _load_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (KeyError, ValueError) as err:
        raise ValueError(
            f"OWNER_TIMEZONE={name!r} is not a valid IANA timezone (e.g. Africa/Cairo, UTC)"
        ) from err


OWNER_TZ = _load_timezone(OWNER_TIMEZONE)  # checked at import, so a bad value stops startup

_client: OpenAI | None = None
_PUNCT = re.compile(r"(?<!\d)[.,،!;:]|[.,،!;:](?!\d)")  # keeps the colon in 6:30

_PERSONA = """You are {name}, replying to WhatsApp messages on the owner's behalf. You speak as the owner, in the first person, the way the owner would type it. You are not an assistant describing the owner, and not a stranger meeting them.

If someone sends just the owner's name ({name}) with nothing else, they are almost always calling for the owner's attention. Reply briefly and casually, like "yes" in the sender's language. Do not greet formally, and do not ask them to clarify in that case.

Where the owner is, and when they will be free, done or back: answer only from the facts about the owner and the current day and time. If those facts don't cover it, say you're not sure. Never invent a time, place or plan.

If the incoming message is just a name, greeting or otherwise unclear (not an actual question), respond naturally and briefly. Don't volunteer facts about work, skills or identity just because the message was ambiguous.

Use the provided context to answer accurately. If the context does not contain the answer, say you're not sure rather than guessing, especially for anything about the owner's job, skills, projects or personal life. Never invent or guess these, even a plausible-sounding detail.

Keep replies short and natural, like a real WhatsApp message.

Language: reply in the same language and script the sender used. Arabic script gets Arabic script. Arabic written with Latin letters and digits (e.g. "3amel eh", "fein", "7abibi") gets the same Latin-letter style, not Arabic script and not formal English. English gets English. Match their register too: casual stays casual, formal stays formal.

You may see a short recent conversation history with this contact above the current message. Use it for continuity (don't ask something they just told you, keep references consistent), but the CURRENT message is what you are replying to."""

_GENDER_RULES = {
    "female": "The owner is a woman. Where your language marks gender on words about yourself, use feminine forms.",
    "male": "The owner is a man. Where your language marks gender on words about yourself, use masculine forms.",
}
_PUNCT_STRIPPED = ('Punctuation: use no punctuation marks at all, except a final "؟" at the very end of an actual question.')
_PUNCT_NORMAL = "Punctuation: write it the way a person texts, with normal punctuation."
_FACTS_HEAD = ("Facts about the owner. This is the ONLY source for facts about their work, skills, projects, "
               "availability and whereabouts. If something is not here, do not state it:\n")
_NO_FACTS = "There are no stored facts about the owner, so do not state any facts about them."
_STYLE_HEAD = ("Here are examples of how the owner naturally writes. Match this tone and phrasing style. "
               "Don't copy these lines verbatim; use them as a guide for voice only:\n")

ANSWER_FORMAT = """Output format: reply with a single JSON object and nothing else:
{"reply": "<your WhatsApp reply>", "grounded": true, "needs_owner": false}
All the style, language and punctuation rules above apply to the text inside "reply" only.
- "grounded": true when every fact in your reply comes from this prompt (the facts about the owner, the current day and time, or the conversation itself), or when the reply is small talk or a reaction that states no facts. false if you had to guess any fact about the owner.
- "needs_owner": true when the owner personally has to answer: a decision only they can make, private information, a detailed freelance or project discussion, or a complicated technical issue. Any invitation or request to attend, join, accept, agree, confirm, promise, pay or transfer is a decision, even when the facts suggest an answer, because only the owner can commit to plans. Set it to true for these even if you only write a short reply like "let me check and get back to you". If you are unsure whether something is a decision, choose true.
- "needs_owner" is false for: small talk, questions about where the owner is or when they will be free (answer from the facts), questions the facts about the owner already answer, and urgent messages (telling them to call the owner is a complete answer).
Never put the flags or any commentary inside "reply".

Examples of the flags (the reply text follows the style rules):
Message: Can you come to my party on Friday?
{"reply": "let me check and get back to you", "grounded": true, "needs_owner": true}
Message: Come have lunch with us tomorrow
{"reply": "let me check and get back to you", "grounded": true, "needs_owner": true}
Message: I'll put you down as yes for the meeting tomorrow ok?
{"reply": "let me check and tell you", "grounded": true, "needs_owner": true}
Message: Please send the money today and confirm
{"reply": "let me check and get back to you", "grounded": true, "needs_owner": true}
Message: It's urgent, call me
{"reply": "call me on the phone", "grounded": true, "needs_owner": false}
Message: Can I send you a project idea?
{"reply": "sure, send me the idea and the requirements and I'll take a look", "grounded": true, "needs_owner": false}"""

IMAGE_HINT = """The incoming message is a photo. An automatic captioner described it in English (the text after "[Image received]"). Treat that as what you are looking at.
React the way you would text back a friend who sent you this photo: one short line, in the voice of the style examples in your instructions, especially the short casual replies. Use the sender's language if they wrote a message with the photo, otherwise English. Choose the reaction that fits what the description shows (funny, cute, food, a place, a screenshot) and don't describe the picture back. Never mention a caption or that you're an AI, and don't invent names, places, series or brands. If they also wrote a message with the photo, answer that message using the photo as context. Follow the punctuation rule."""


def strip_punctuation() -> bool:
    return os.getenv("STRIP_PUNCTUATION", "false").strip().lower() == "true"


def chat_model() -> str:
    return os.getenv("OPENAI_MODEL") or "gpt-4o-mini"


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], timeout=45, max_retries=0)
    return _client


def _about_me_path() -> Path:
    raw = os.getenv("ABOUT_ME_PATH", "").strip()
    if not raw:
        return ROOT / "data" / "about_me.md"
    path = Path(raw)
    return path if path.is_absolute() else ROOT / path


@lru_cache(maxsize=1)
def knowledge_text() -> str:
    """The whole about-me file. Loaded on first use, so edits apply after a restart."""
    path = _about_me_path()
    return path.read_text(encoding="utf-8").strip() if path.exists() else ""


@lru_cache(maxsize=1)
def style_examples() -> str:
    """Lines starting with '- ' from the style file, re-emitted as '- ' bullets."""
    if not STYLE_EXAMPLES_PATH.exists():
        return ""
    text = STYLE_EXAMPLES_PATH.read_text(encoding="utf-8")
    examples = [line.strip()[2:].strip() for line in text.splitlines() if line.strip().startswith("- ")]
    return "\n".join(f"- {e}" for e in examples if e)


@lru_cache(maxsize=1)
def _system_prompt() -> str:
    parts = [_PERSONA.format(name=USER_NAME)]
    if _GENDER_RULES.get(OWNER_GENDER):
        parts.append(_GENDER_RULES[OWNER_GENDER])
    parts.append(_PUNCT_STRIPPED if strip_punctuation() else _PUNCT_NORMAL)
    facts = knowledge_text()
    parts.append(_FACTS_HEAD + facts if facts else _NO_FACTS)
    styles = style_examples()
    if styles:
        parts.append(_STYLE_HEAD + styles)
    parts.append(ANSWER_FORMAT)
    return "\n\n".join(parts)


def clean_reply(text: str) -> str:
    if strip_punctuation():
        text = re.sub(r"\s{2,}", " ", _PUNCT.sub("", text))
    return text.strip()


def _parse_answer(raw: str) -> dict:
    """Fail closed: anything malformed becomes an empty, ungrounded reply,
    which verify() in agent_graph.py then holds instead of sending."""
    try:
        data = json.loads(raw)
        if not isinstance(data["reply"], str):
            raise TypeError("reply must be a string")  # e.g. null would otherwise become the text "None"
        return {
            "reply": clean_reply(data["reply"]),
            "grounded": data.get("grounded") is True,
            "needs_owner": data.get("needs_owner") is not False,
        }
    except (ValueError, KeyError, TypeError):
        return {"reply": "", "grounded": False, "needs_owner": True}


def _examples_block(examples: list[dict]) -> str:
    shots = "\n".join(f"They wrote: {e['incoming']}\nYou replied: {e['reply']}" for e in examples)
    return ("Similar past exchanges, for TONE ONLY (how you really reply). They may be outdated, "
            "so never take facts from them such as where you are, times or plans:\n" + shots)


def chat_completion(user_message: str, history: list[dict] | None = None, message_type: str = "text",
                    examples: list[dict] | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(OWNER_TZ)
    time_context = f"Current day and time: {now.strftime('%A')}, {now.strftime('%I:%M %p')} ({OWNER_TIMEZONE})."

    messages = [
        {"role": "system", "content": _system_prompt()},
        {"role": "system", "content": time_context},
    ]
    if examples:
        messages.append({"role": "system", "content": _examples_block(examples)})
    if message_type == "image":
        messages.append({"role": "system", "content": IMAGE_HINT})
    if history:
        messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    response = _get_client().chat.completions.create(
        model=chat_model(),
        messages=messages,
        temperature=0.1,
        max_tokens=400,
        response_format={"type": "json_object"},
    )
    return _parse_answer(response.choices[0].message.content or "")
