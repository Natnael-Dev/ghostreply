"""Owner actions on held replies: send, dismiss, the 30-minute and 24-hour rules, bridge failures, auth."""
import time

import httpx
import pytest

from app import approvals, db

CHAT = "+15550100000@c.us"
SEND = "/api/held/{}/send"
DISMISS = "/api/held/{}/dismiss"


def _held(age=0):
    item_id = db.add_held(CHAT, "where are you", "at home", reason="needs_owner", number="+15550100000")
    if age:
        with db.connect() as c:
            c.execute("UPDATE held SET ts = ? WHERE id = ?", (time.time() - age, item_id))
    return item_id


def _bridge(monkeypatch, *, status=200, exc=None):
    """Replace the bridge call; returns the list of calls made."""
    calls = []

    def fake_post(url, **kwargs):
        calls.append(kwargs)
        if exc:
            raise exc
        return httpx.Response(status, request=httpx.Request("POST", url))

    monkeypatch.setattr(approvals.httpx, "post", fake_post)
    return calls


def test_send_delivers_through_bridge_and_marks_approved(signed_in, monkeypatch):
    calls = _bridge(monkeypatch)
    item = _held()
    r = signed_in.post(SEND.format(item), json={"text": "at home now"})
    assert r.status_code == 200 and r.json() == {"status": "sent", "text": "at home now"}
    assert calls[0]["json"] == {"chat_id": CHAT, "text": "at home now"}
    assert db.get(item)["status"] == "approved"


@pytest.mark.parametrize("exc, status, expected", [
    (httpx.ConnectError("refused"), 200, "pending"),
    (httpx.ReadTimeout("slow"), 200, "send_unknown"),
    (None, 400, "pending"),
    (None, 503, "send_unknown"),
])
def test_bridge_failure_sets_status(signed_in, monkeypatch, exc, status, expected):
    _bridge(monkeypatch, status=status, exc=exc)
    item = _held()
    assert signed_in.post(SEND.format(item), json={}).status_code == 502
    assert db.get(item)["status"] == expected


def test_connect_error_returns_item_to_pending_so_it_can_be_sent(signed_in, monkeypatch):
    _bridge(monkeypatch, exc=httpx.ConnectError("refused"))
    item = _held()
    assert signed_in.post(SEND.format(item), json={}).status_code == 502
    _bridge(monkeypatch)
    assert signed_in.post(SEND.format(item), json={}).status_code == 200


def test_unknown_outcome_is_never_resent(signed_in, monkeypatch):
    _bridge(monkeypatch, exc=httpx.ReadTimeout("slow"))
    item = _held()
    assert signed_in.post(SEND.format(item), json={}).status_code == 502
    calls = _bridge(monkeypatch)  # bridge is healthy now, but the item is not pending
    assert signed_in.post(SEND.format(item), json={}).status_code == 409
    assert calls == [] and db.get(item)["status"] == "send_unknown"


def test_draft_older_than_30_minutes_needs_confirmation(signed_in, monkeypatch):
    calls = _bridge(monkeypatch)
    item = _held(age=31 * 60)
    r = signed_in.post(SEND.format(item), json={})
    assert r.status_code == 428 and "31 minutes" in r.json()["detail"]
    assert calls == [] and db.get(item)["status"] == "pending"
    assert signed_in.post(SEND.format(item), json={"confirm_old": True}).status_code == 200
    assert len(calls) == 1


def test_draft_older_than_24_hours_expires(signed_in, monkeypatch):
    calls = _bridge(monkeypatch)
    item = _held(age=25 * 3600)
    assert signed_in.post(SEND.format(item), json={"confirm_old": True}).status_code == 410
    assert calls == [] and db.get(item)["status"] == "expired"


def test_dismiss_is_final(signed_in, monkeypatch):
    calls = _bridge(monkeypatch)
    item = _held()
    assert signed_in.post(DISMISS.format(item)).json() == {"status": "rejected"}
    assert signed_in.post(DISMISS.format(item)).status_code == 409
    assert signed_in.post(SEND.format(item), json={}).status_code == 409
    assert calls == []


def test_double_send_is_refused(signed_in, monkeypatch):
    calls = _bridge(monkeypatch)
    item = _held()
    assert signed_in.post(SEND.format(item), json={}).status_code == 200
    assert signed_in.post(SEND.format(item), json={}).status_code == 409
    assert len(calls) == 1


def test_owner_actions_require_sign_in(client, monkeypatch):
    calls = _bridge(monkeypatch)
    item = _held()
    assert client.get("/api/held").status_code == 401
    assert client.post(SEND.format(item), json={}).status_code == 401
    assert client.post(DISMISS.format(item)).status_code == 401
    assert calls == [] and db.get(item)["status"] == "pending"
