"""FastAPI entry point: receives messages from the WhatsApp bridge and decides send or hold."""
import hmac
import logging
import os

from dotenv import load_dotenv

load_dotenv()  # first, so every module below sees the configured values

from fastapi import FastAPI, Header, HTTPException  # noqa: E402
from pydantic import BaseModel, ConfigDict, Field  # noqa: E402

from app import db, judge, ledger, policy  # noqa: E402
from app.agent import run_agent  # noqa: E402
from app.approvals import router as approvals_router  # noqa: E402
from app.assistant import router as assistant_router  # noqa: E402
from app.contacts import name_for  # noqa: E402
from app.controls import router as controls_router  # noqa: E402
from app.dashboard import router as dashboard_router  # noqa: E402
from app.log import anon, log_event  # noqa: E402
from app.memory import add_assistant_message, add_user_message  # noqa: E402

app = FastAPI(title="GhostReply", docs_url=None, redoc_url=None, openapi_url=None)
for router in (dashboard_router, assistant_router, approvals_router, controls_router):
    app.include_router(router)
db.init()
# Access logs would record query strings, which can contain contact names.
logging.getLogger("uvicorn.access").disabled = True


class IncomingMessage(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    from_: str = Field(alias="from", max_length=100)
    id: str | None = Field(default=None, max_length=300)
    body: str = Field(default="", max_length=65536)
    type: str = "text"  # "text" | "voice" | "image" | "other"
    media_base64: str | None = Field(default=None, max_length=22_000_000)
    number: str | None = None  # phone number resolved by the bridge (for @lid contacts)
    timestamp: float | None = None
    is_forwarded: bool = False
    is_quoted: bool = False
    has_link_preview: bool = False


def is_allowed(contact_id: str, number: str | None = None) -> bool:
    """Direct chats only, optionally limited to ALLOWED_CONTACTS."""
    if not contact_id.endswith(("@c.us", "@lid")):
        return False
    raw = os.getenv("ALLOWED_CONTACTS", "")
    allowed = {c.strip().lstrip("+") for c in raw.split(",") if c.strip()}
    if not allowed:
        return True
    return (number or contact_id.split("@")[0]).strip().lstrip("+") in allowed


def _draft(msg: IncomingMessage) -> dict:
    try:
        return run_agent(contact_id=msg.from_, message_type=msg.type,
                         raw_text=msg.body, media_base64=msg.media_base64)
    except Exception as err:  # fail closed: the owner still sees the message
        log_event("agent_failed", level="error", error=type(err).__name__)
        return {"resolved_text": msg.body or f"[{msg.type} message]", "history": [],
                "reply_text": "", "grounded": False, "needs_owner": True, "failed": True}


def _hold_reason(msg: IncomingMessage, mode: str, result: dict) -> str:
    """First rule that objects wins. The judge and the rate slot run last."""
    if result.get("failed"):
        return "error"
    if not db.auto_reply_enabled():
        return "paused"
    if mode != "auto":
        return "contact_mode"
    reason = (policy.message_reason(msg) or policy.model_reason(result)
              or policy.keyword_reason(result["resolved_text"], result["reply_text"]))
    if reason:
        return reason
    if not judge.passes(result["resolved_text"], result["reply_text"], result["history"]):
        return "judge"
    if not db.auto_reply_enabled():  # switched off while the model was thinking
        return "paused"
    return "" if ledger.acquire_send_slot(msg.from_) else "rate_limit"


def _hold(msg: IncomingMessage, name: str | None, result: dict, reason: str) -> dict:
    incoming, reply = result["resolved_text"], result["reply_text"]
    db.add_held(msg.from_, incoming, reply, reason=reason, number=msg.number)
    db.log("held", msg.from_)
    db.log_message(msg.from_, name, "in", incoming, "held")
    log_event("held", chat=anon(msg.from_), reason=reason)
    return {"action": "hold", "reason": reason}


def _send(msg: IncomingMessage, name: str | None, result: dict) -> dict:
    incoming, reply = result["resolved_text"], result["reply_text"]
    add_assistant_message(msg.from_, reply)
    db.log("auto_reply", msg.from_)
    db.log_message(msg.from_, name, "in", incoming, "replied")
    db.log_message(msg.from_, name, "out", reply, "auto")
    log_event("auto_reply", chat=anon(msg.from_))
    return {"action": "send", "reply_text": reply}


def _decide(msg: IncomingMessage, name: str | None, mode: str) -> dict:
    result = _draft(msg)
    try:
        reason = _hold_reason(msg, mode, result)
        add_user_message(msg.from_, result["resolved_text"])
    except Exception as err:  # the message id is already claimed, so it must still reach the owner
        log_event("decision_failed", level="error", error=type(err).__name__)
        reason = "error"
    return _hold(msg, name, result, reason) if reason else _send(msg, name, result)


def _check_bridge(token: str) -> None:
    expected = os.getenv("BRIDGE_API_TOKEN", "")
    if not expected or not hmac.compare_digest(token.encode(), expected.encode()):
        raise HTTPException(401, "unauthorized")


class FailedSend(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    from_: str = Field(alias="from", max_length=100)
    number: str | None = None
    body: str = Field(default="", max_length=65536)
    reply_text: str = Field(max_length=4000)


@app.post("/send-failed")
def send_failed(msg: FailedSend, x_bridge_token: str = Header(default="")):
    """The bridge could not deliver an automatic reply: queue it for the owner, never retry."""
    _check_bridge(x_bridge_token)
    db.add_held(msg.from_, msg.body, msg.reply_text, reason="send_failed", number=msg.number)
    db.log("send_unknown", msg.from_)
    return {"status": "held"}


@app.post("/webhook")
def webhook(msg: IncomingMessage, x_bridge_token: str = Header(default="")):
    # A plain def runs in a worker thread, so slow model calls don't block the server.
    _check_bridge(x_bridge_token)
    if not is_allowed(msg.from_, msg.number):
        return {"action": "ignore"}
    name = name_for(msg.from_, msg.number)
    mode = db.get_mode(name)
    if mode == "ignore" or (msg.id and not ledger.claim(msg.id)):
        return {"action": "ignore"}
    return _decide(msg, name, mode)


@app.get("/health")
def health():
    return {"status": "ok"}
