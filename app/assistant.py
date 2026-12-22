"""Dashboard assistant: chats with the owner and acts through a few tools.

Security model: incoming chats are never put in this context, so a contact's
message can't instruct it (prompt injection). show_messages is answered by a
plain database query and the page renders the rows itself, so the model never
reads message text and listing messages costs almost no tokens.

Sending: send_message goes out immediately when "direct send" is on (the page
performs it through the normal, validated /api/send-text route); draft_message
always shows a card to review first.
"""
import json
import os
import re
from datetime import datetime

from fastapi import APIRouter, Depends
from openai import OpenAIError
from pydantic import BaseModel, Field

from app import db
from app.controls import RANGE_LABELS, find_messages
from app.dashboard import _contact_names, require_auth
from app.llm import OWNER_TZ, _get_client, chat_model, style_examples

router = APIRouter()
AUTH = [Depends(require_auth)]
ASSISTANT_NAME = os.getenv("ASSISTANT_NAME") or "Mika"
_ARABIC = re.compile(r"[\u0600-\u06FF]")
_DIRECTIONS = ("received", "sent", "both")


def _tool(name: str, description: str, properties: dict, required: list[str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required}}}


TOOLS = [
    _tool("send_message", "Send a WhatsApp text to one contact right now, in the owner's voice. Use when the owner tells you to send, tell or message someone.",
          {"contact": {"type": "string"}, "text": {"type": "string"}}, ["contact", "text"]),
    _tool("draft_message", "Write a message for the owner to review before it is sent. Use only when the owner asks you to write, draft or word something, or says to check with them first.",
          {"contact": {"type": "string"}, "text": {"type": "string"}}, ["contact", "text"]),
    _tool("send_location", "Send the owner's current location pin to one contact.",
          {"contact": {"type": "string"}}, ["contact"]),
    _tool("show_messages", "Show the owner the messages people sent them and the replies sent as them. Use when the owner asks who messaged them, what someone sent, or to list messages. The app displays them; you never see their content.",
          {"contact": {"type": "string", "description": "Omit to include everyone."},
           "range": {"type": "string", "enum": list(RANGE_LABELS)},
           "direction": {"type": "string", "enum": list(_DIRECTIONS)}}, []),
]


def _system_prompt(names: list[str], now: datetime) -> str:
    examples = style_examples()
    voice = f"\nVoice examples for drafting:\n{examples}" if examples else ""
    return f"""Your name is {ASSISTANT_NAME}. You are the owner's private assistant inside their WhatsApp dashboard. Talk with them naturally and helpfully in whatever language they write in: answer questions, help them think, help them word things. You can also act through tools.
It is {now.strftime('%A %d %B %Y, %I:%M %p')} ({OWNER_TZ.key}).
Known contacts (the only valid recipients and message filters): {", ".join(names) or "none"}.
Match the owner's wording to a listed name, written exactly as listed (a nickname or a relationship word such as "mom" matches the listed contact it refers to). If you can't tell who they mean, ask them. Never invent contacts, numbers or locations.
Tools:
- send_message: when the owner tells you to send, tell or message someone. It goes out immediately, so write the text the way the owner texts: first person, in their style, short and casual, in the language they imply. If they dictate the words, keep them.
- draft_message: only when the owner asks you to write, draft or word something for them to review, or says to check with them first.
- send_location: to send the owner's current location pin.
- show_messages: when the owner asks who messaged them, what someone sent, or to list messages. The app shows them itself. You can't read their content, so never describe, summarise or guess what any message says.
For anything else, just answer in text. Don't call a tool for normal conversation. Reply in the language the owner writes in.{voice}"""


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)
    history: list[dict] = Field(default_factory=list, max_length=10)


def _clean_history(history: list[dict]) -> list[dict]:
    """Keep only well-formed user/assistant turns with some text; anything else is dropped."""
    turns = []
    for m in history:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        content = str(m.get("content") or "").strip()[:1500]
        if content:
            turns.append({"role": m["role"], "content": content})
    return turns


_AR_WHEN = {"today": "النهاردة", "yesterday": "امبارح", "last_7_days": "في آخر ٧ أيام", "all": "في السجل"}


def _ar_count(n: int) -> str:
    return "رسالة واحدة" if n == 1 else "رسالتين" if n == 2 else f"{n} رسائل" if n <= 10 else f"{n} رسالة"


def _messages_reply(contact: str | None, period: str, direction: str, count: int, arabic: bool) -> str:
    if arabic:
        when = _AR_WHEN[period]
        if not count:
            return f"مفيش رسايل{' مع ' + contact if contact else ''} {when}"
        n = _ar_count(count)
        if direction == "received":
            return f"وصلك {n}{' من ' + contact if contact else ''} {when}:"
        if direction == "sent":
            return f"اتبعت {n}{' لـ' + contact if contact else ''} {when}:"
        return f"في {n}{' مع ' + contact if contact else ''} {when}:"
    kind = {"received": "received ", "sent": "sent ", "both": ""}[direction]
    who = f" with {contact}" if contact else ""
    if not count:
        return f"No {kind}messages{who} {RANGE_LABELS[period]}."
    return f"{count} {kind}{'message' if count == 1 else 'messages'}{who} {RANGE_LABELS[period]}:"


def _unknown(arabic: bool) -> str:
    return "الاسم ده مش موجود في جهات الاتصال." if arabic else "I couldn't find that name in contacts.json."


def _choice(value, options, default: str) -> str:
    return value if isinstance(value, str) and value in options else default


def _show(raw_contact: str, contact: str | None, args: dict, arabic: bool) -> dict:
    if raw_contact and not contact:
        return {"reply": _unknown(arabic), "action": None}
    period = _choice(args.get("range"), RANGE_LABELS, "today")
    direction = _choice(args.get("direction"), _DIRECTIONS, "both")
    items = find_messages(contact, period, direction, 50)
    reply = _messages_reply(contact, period, direction, len(items), arabic)
    return {"reply": reply, "action": {"type": "messages", "items": items} if items else None}


def _send(fn: str, contact: str, args: dict, direct: bool, arabic: bool) -> dict:
    text = str(args.get("text", "")).strip()
    if not text:
        return {"reply": "ايه نص الرسالة؟" if arabic else "What should the message say?", "action": None}
    auto = direct and fn == "send_message"
    if arabic:
        reply = f"جاري الارسال لـ{contact}…" if auto else f"مسودة لـ{contact}:"
    else:
        reply = f"Sending to {contact}…" if auto else f"Draft for {contact}:"
    return {"reply": reply, "action": {"type": "text", "contact": contact, "text": text, "auto": auto}}


def _location(contact: str, direct: bool, arabic: bool) -> dict:
    if arabic:
        reply = f"جاري ارسال موقعك لـ{contact}…" if direct else f"موقعك جاهز يتبعت لـ{contact}."
    else:
        reply = f"Sending your location to {contact}…" if direct else f"Ready to send your current location to {contact}."
    return {"reply": reply, "action": {"type": "location", "contact": contact, "auto": direct}}


def handle_call(fn: str, args: dict, names: list[str], direct: bool, arabic: bool = False) -> dict:
    """Turn one tool call into a response for the page. Pure logic, no model involved."""
    known = {n.strip().lower(): n for n in names}
    raw_contact = str(args.get("contact") or "").strip()
    contact = known.get(raw_contact.lower())
    if fn == "show_messages":
        return _show(raw_contact, contact, args, arabic)
    if not contact:
        return {"reply": _unknown(arabic), "action": None}
    if fn in ("send_message", "draft_message"):
        return _send(fn, contact, args, direct, arabic)
    if fn == "send_location":
        return _location(contact, direct, arabic)
    return {"reply": "I can't do that one.", "action": None}


@router.post("/api/assistant", dependencies=AUTH)
def assistant(body: ChatRequest):  # plain def: runs in a thread pool
    names = _contact_names()
    arabic = bool(_ARABIC.search(body.message))
    try:
        resp = _get_client().chat.completions.create(
            model=chat_model(),
            tools=TOOLS,
            temperature=0.3,
            max_tokens=600,
            messages=[{"role": "system", "content": _system_prompt(names, datetime.now(OWNER_TZ))},
                      *_clean_history(body.history),
                      {"role": "user", "content": body.message}],
        )
    except OpenAIError:
        reply = ("تعذّر الوصول للمساعد دلوقتي. ممكن تعيد المحاولة بعد شوية." if arabic
                 else "I couldn't reach the AI service just now. Please try again in a moment.")
        return {"reply": reply, "action": None}
    msg = resp.choices[0].message
    if not msg.tool_calls:
        return {"reply": (msg.content or "").strip(), "action": None}

    call = msg.tool_calls[0]
    try:
        args = json.loads(call.function.arguments)
    except (TypeError, ValueError):
        args = None
    if not isinstance(args, dict):
        return {"reply": "I couldn't understand that instruction. Try rephrasing it.", "action": None}
    return handle_call(call.function.name, args, names, db.direct_send_enabled(), arabic)
