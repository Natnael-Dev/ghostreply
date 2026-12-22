"""Send-or-hold rules. Each rule can only force a hold, never a send."""
import os
import re
import time

STALE_SECONDS = 300
GEEZ = re.compile(r"[\u1200-\u139F\u2D80-\u2DDF\uAB00-\uAB2F]")

MONEY = re.compile(
    r"(?i)[$€£]|\b(usd|etb|birr|telebirr|cbe|bank|wire|transfer|payments?|pay|invoice|loan|"
    r"credit card|crypto|bitcoin|send money)\b|ብር|فلوس|حول|ادفع"
)
INVITE = re.compile(
    r"(?i)\b(rsvp|attend(ing)?|wedding|party|invit(e|ation)|see you there|meet(ing)?|"
    r"come (over|to|with)|will you come|are you coming|join us)\b"
)
PROMISE = re.compile(r"(?i)\b(promise|guarantee|commit|count on me|i swear|deadline)\b")
# Replies that agree to something even when they look harmless.
AGREEMENT = re.compile(
    r"(?i)\b(sure|will do|deal|sounds good|i'?ll|i will|yes i can|of course|no problem|count me in)\b"
)

ENGLISH_SHORT = frozenset(
    "hi hey hello ok okay k thanks thx bye yes no yeah yep nope cool gm gn done".split()
    + ["thank you", "good morning", "good night", "got it", "see you", "how are you"]
)
ENGLISH_WORDS = frozenset(
    "the be to of and a in that have i it for not on with you do at this but from they we "
    "or an will my what so up out if about who get go me when can like time no just know "
    "your good some could see than now how our well way new want any is are was were been "
    "where did does am there here today tomorrow free doing".split()
)


def is_english(text: str) -> bool:
    """Deliberately strict: anything unclear counts as not English."""
    lower = re.sub(r"[^a-z0-9' ]", "", text.lower()).strip()
    if lower in ENGLISH_SHORT:
        return True
    letters = [c for c in text if c.isalpha()]
    if not letters or sum(c.isascii() for c in letters) / len(letters) < 0.9:
        return False
    words = lower.split()
    return bool(words) and sum(w in ENGLISH_WORDS for w in words) / len(words) >= 0.3


def language_reason(text: str) -> str:
    if GEEZ.search(text):
        return "language"
    if os.getenv("AUTO_REPLY_NON_ENGLISH", "false").lower() == "true":
        return ""
    return "" if is_english(text) else "language"


def message_reason(msg) -> str:
    """Rules about the incoming message itself (msg: IncomingMessage)."""
    if msg.type != "text":
        return "media"
    if msg.is_forwarded:
        return "forwarded"
    if msg.is_quoted:
        return "quoted"
    if msg.has_link_preview or re.search(r"(?i)https?://|www\.", msg.body):
        return "link"
    if msg.timestamp and time.time() - msg.timestamp > STALE_SECONDS:
        return "stale"
    return language_reason(msg.body)


def keyword_reason(incoming: str, reply: str) -> str:
    reply = reply.replace("\u2019", "'")
    incoming = incoming.replace("\u2019", "'")
    both = f"{incoming}\n{reply}"
    if MONEY.search(both):
        return "money"
    if INVITE.search(both):
        return "invite"
    if PROMISE.search(both) or AGREEMENT.search(reply):
        return "promise"
    return ""


def model_reason(result: dict) -> str:
    if result["needs_owner"]:
        return "needs_owner"
    if not result["grounded"]:
        return "not_grounded"
    return "" if result["reply_text"] else "empty_reply"
