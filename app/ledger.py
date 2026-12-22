"""Exactly-once processing and send-rate limits, backed by the app database."""
import time

from app import db

COOLDOWN_SECONDS = 60
CHAT_CAP = 3
GLOBAL_CAP = 20
WINDOW_SECONDS = 3600


def claim(message_id: str) -> bool:
    """True the first time a message id is seen, False for redeliveries."""
    with db.connect() as c:
        cur = c.execute(
            "INSERT OR IGNORE INTO inbound_ledger (channel, message_id, claimed_at) VALUES ('wa', ?, ?)",
            (message_id, time.time()))
        return cur.rowcount == 1


def acquire_send_slot(chat_id: str, now: float | None = None) -> bool:
    """Check cooldown and hourly caps and record the send in one transaction."""
    now = time.time() if now is None else now
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        rows = c.execute("SELECT chat_id, sent_at FROM send_log WHERE sent_at > ?",
                         (now - WINDOW_SECONDS,)).fetchall()
        mine = [r["sent_at"] for r in rows if r["chat_id"] == chat_id]
        cooling = bool(mine) and now - max(mine) < COOLDOWN_SECONDS
        if cooling or len(mine) >= CHAT_CAP or len(rows) >= GLOBAL_CAP:
            return False
        c.execute("INSERT INTO send_log (chat_id, sent_at) VALUES (?, ?)", (chat_id, now))
        return True
