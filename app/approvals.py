"""Held replies: list, send or dismiss. Only an explicit owner action sends one."""
import os
import time

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import contacts, db
from app.dashboard import require_auth
from app.log import log_event
from app.memory import add_assistant_message

router = APIRouter()
AUTH = [Depends(require_auth)]
EXPIRE_SECONDS = 24 * 3600
RECONFIRM_SECONDS = 30 * 60


class SendRequest(BaseModel):
    text: str | None = Field(default=None, max_length=4000)
    confirm_old: bool = False


def _view(row: dict) -> dict:
    name = contacts.name_for(row["chat_id"], row.get("number"))
    return {"id": row["id"], "name": name, "from": name or row["chat_id"].split("@")[0],
            "incoming": row["incoming"], "reply": row["reply"], "reason": row.get("reason") or "",
            "ts": row["ts"]}


@router.get("/api/held", dependencies=AUTH)
def list_held():
    db.expire_held(time.time() - EXPIRE_SECONDS)
    return {"items": [_view(r) for r in db.pending()]}


def _claim_for_sending(item_id: int, body: SendRequest) -> tuple[dict, str]:
    item = db.get(item_id)
    if not item:
        raise HTTPException(404, "No such item.")
    text = (body.text if body.text is not None else item["reply"]).strip()
    if not text:
        raise HTTPException(400, "The reply is empty.")
    age = time.time() - item["ts"]
    if age > EXPIRE_SECONDS:
        db.transition(item_id, "pending", "expired")
        raise HTTPException(410, "This draft is more than a day old and has expired.")
    if age > RECONFIRM_SECONDS and not body.confirm_old:
        raise HTTPException(428, f"Drafted {int(age // 60)} minutes ago. Send anyway?")
    if not db.transition(item_id, "pending", "sending"):
        raise HTTPException(409, "Already handled.")
    return item, text


def _deliver(item_id: int, chat_id: str, text: str) -> None:
    """Send through the bridge. An unclear outcome is never retried automatically."""
    try:
        httpx.post(
            f"{os.getenv('BRIDGE_API_URL', 'http://127.0.0.1:3001')}/send-reply",
            json={"chat_id": chat_id, "text": text},
            headers={"x-bridge-token": os.getenv("BRIDGE_API_TOKEN", "")},
            timeout=30,
        ).raise_for_status()
    except httpx.ConnectError:
        _not_sent(item_id)
    except httpx.HTTPStatusError as err:
        _not_sent(item_id) if err.response.status_code < 500 else _unknown(item_id, chat_id)
    except Exception:
        _unknown(item_id, chat_id)


def _not_sent(item_id: int) -> None:
    db.transition(item_id, "sending", "pending")
    raise HTTPException(502, "Couldn't send. Is the WhatsApp bridge running?")


def _unknown(item_id: int, chat_id: str) -> None:
    db.transition(item_id, "sending", "send_unknown")
    db.log("send_unknown", chat_id)
    raise HTTPException(502, "Not sure it was delivered. Check WhatsApp before writing again.")


@router.post("/api/held/{item_id}/send", dependencies=AUTH)
def send_held(item_id: int, body: SendRequest):
    item, text = _claim_for_sending(item_id, body)
    _deliver(item_id, item["chat_id"], text)
    db.transition(item_id, "sending", "approved")
    add_assistant_message(item["chat_id"], text)
    name = contacts.name_for(item["chat_id"], item.get("number"))
    db.log("held_sent", item["chat_id"])
    db.log_message(item["chat_id"], name, "out", text, "approved")
    log_event("held_sent")
    return {"status": "sent", "text": text}


@router.post("/api/held/{item_id}/dismiss", dependencies=AUTH)
def dismiss_held(item_id: int):
    if not db.transition(item_id, "pending", "rejected"):
        raise HTTPException(409, "Already handled.")
    db.log("held_dismissed", str(item_id))
    return {"status": "rejected"}
