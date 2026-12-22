"""SQLite store (data/assistant.db): held replies, audit log, conversation
memory, per-contact modes and settings."""
import os
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "assistant.db"
_last_purge = 0.0


@contextmanager
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


FAILCLOSED_MARKER = "failclosed_v1"


def init() -> None:
    from app.migrations import run_migrations

    run_migrations(DB_PATH)
    # One-time fail-closed clamp for existing and fresh databases
    with connect() as c:
        marker = c.execute("SELECT value FROM settings WHERE key = ?", (FAILCLOSED_MARKER,)).fetchone()
        if not marker:
            c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('auto_reply', '0')")
            c.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('direct_send', '0')")
            c.execute("INSERT INTO settings (key, value) VALUES (?, '1')", (FAILCLOSED_MARKER,))
            print(f"[Security] Clamped auto_reply and direct_send to fail-closed defaults ({FAILCLOSED_MARKER})")
    recover_interrupted_sends()
    purge_messages()


# ---- held replies ----

def add_held(chat_id: str, incoming: str, reply: str, reason: str = "", number: str | None = None) -> int:
    with connect() as c:
        cur = c.execute(
            "INSERT INTO held (ts, chat_id, incoming, reply, reason, number) VALUES (?, ?, ?, ?, ?, ?)",
            (time.time(), chat_id, incoming, reply, reason, number or ""))
        return cur.lastrowid


def pending() -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT * FROM held WHERE status = 'pending' ORDER BY id DESC LIMIT 50")
        return [dict(r) for r in rows]


def get(item_id: int) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT * FROM held WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None


def transition(item_id: int, expected: str, new: str) -> bool:
    """Atomic status change. Moving pending -> sending first means a double
    click or a retry can never send the same reply twice."""
    with connect() as c:
        cur = c.execute("UPDATE held SET status = ? WHERE id = ? AND status = ?", (new, item_id, expected))
        return cur.rowcount == 1


def expire_held(older_than: float) -> None:
    with connect() as c:
        c.execute("UPDATE held SET status = 'expired' WHERE status = 'pending' AND ts < ?", (older_than,))


def recover_interrupted_sends() -> None:
    """A crash mid-send leaves the outcome unknown; those are never retried."""
    with connect() as c:
        c.execute("UPDATE held SET status = 'send_unknown' WHERE status = 'sending'")


# ---- audit ----

def log(kind: str, target: str = "") -> None:
    with connect() as c:
        c.execute("INSERT INTO audit (ts, kind, target) VALUES (?, ?, ?)", (time.time(), kind, target))


def recent_audit(limit: int = 50) -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT ts, kind, target FROM audit ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(r) for r in rows]


# ---- conversation memory (survives restarts; only the last `keep` messages per chat) ----

def add_message(chat_id: str, role: str, content: str, keep: int = 16) -> None:
    with connect() as c:
        c.execute("INSERT INTO messages (ts, chat_id, role, content) VALUES (?, ?, ?, ?)",
                  (time.time(), chat_id, role, content))
        c.execute("""DELETE FROM messages WHERE chat_id = ? AND id NOT IN
                     (SELECT id FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?)""",
                  (chat_id, chat_id, keep))


def get_messages(chat_id: str, limit: int = 16) -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT role, content FROM messages WHERE chat_id = ? ORDER BY id DESC LIMIT ?",
                         (chat_id, limit)).fetchall()
    return [{"role": r["role"], "content": r["content"]} for r in reversed(rows)]


# ---- per-contact modes: "hold" (default, always ask me) | "auto" | "ignore" ----

MODES = ("auto", "hold", "ignore")


def set_mode(name: str, mode: str) -> None:
    if mode not in MODES:
        raise ValueError(f"bad mode: {mode}")
    with connect() as c:
        if mode == "hold":
            c.execute("DELETE FROM contact_modes WHERE name = ?", (name.strip().lower(),))
        else:
            c.execute("INSERT INTO contact_modes (name, mode) VALUES (?, ?) "
                      "ON CONFLICT(name) DO UPDATE SET mode = excluded.mode", (name.strip().lower(), mode))


def get_mode(name: str | None) -> str:
    if not name:
        return "hold"
    with connect() as c:
        row = c.execute("SELECT mode FROM contact_modes WHERE name = ?", (name.strip().lower(),)).fetchone()
        return row["mode"] if row else "hold"


def all_modes() -> dict[str, str]:
    with connect() as c:
        return {r["name"]: r["mode"] for r in c.execute("SELECT name, mode FROM contact_modes")}


# ---- settings (global kill switch) ----

def get_setting(key: str, default: str = "") -> str:
    with connect() as c:
        row = c.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO settings (key, value) VALUES (?, ?) "
                  "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def auto_reply_enabled() -> bool:
    return get_setting("auto_reply", "0") == "1"


def direct_send_enabled() -> bool:
    """When on, "send X to Mom" in the dashboard goes out without a confirmation card."""
    return get_setting("direct_send", "0") == "1"


# ---- message log: what people sent you and what went out (for "show me today's messages") ----
# Only chats the assistant handled are here. Stored on disk, so it is purged after
# MESSAGE_RETENTION_DAYS (default 30).

def retention_days() -> int:
    try:
        return max(1, int(os.getenv("MESSAGE_RETENTION_DAYS", "30")))
    except ValueError:
        return 30


def log_message(chat_id: str, name: str | None, direction: str, body: str, outcome: str = "") -> None:
    """direction: "in" (they wrote to you) or "out" (a message that was sent as you)."""
    with connect() as c:
        c.execute("INSERT INTO message_log (ts, chat_id, name, direction, body, outcome) VALUES (?, ?, ?, ?, ?, ?)",
                  (time.time(), chat_id or "", name or "", direction, body, outcome))
    if time.time() - _last_purge > 86400:
        purge_messages()


def purge_messages(days: int | None = None) -> int:
    global _last_purge
    cutoff = time.time() - (days or retention_days()) * 86400
    with connect() as c:
        deleted = c.execute("DELETE FROM message_log WHERE ts < ?", (cutoff,)).rowcount
        c.execute("DELETE FROM held WHERE ts < ? AND status != 'pending'", (cutoff,))
        c.execute("DELETE FROM messages WHERE ts < ?", (cutoff,))
        c.execute("DELETE FROM inbound_ledger WHERE claimed_at < ?", (cutoff,))
        c.execute("DELETE FROM send_log WHERE sent_at < ?", (cutoff,))
    _last_purge = time.time()
    return deleted


def query_messages(name: str | None = None, since: float | None = None, until: float | None = None,
                   direction: str | None = None, limit: int = 100) -> list[dict]:
    sql, params = "SELECT ts, chat_id, name, direction, body, outcome FROM message_log WHERE 1=1", []
    if name:
        sql += " AND LOWER(name) = LOWER(?)"
        params.append(name)
    if since is not None:
        sql += " AND ts >= ?"
        params.append(since)
    if until is not None:
        sql += " AND ts < ?"
        params.append(until)
    if direction in ("in", "out"):
        sql += " AND direction = ?"
        params.append(direction)
    sql += " ORDER BY id DESC LIMIT ?"
    params.append(max(1, min(limit, 500)))
    with connect() as c:
        return [dict(r) for r in c.execute(sql, params)]
