"""Webhook pipeline: every hold reason, the one happy path, dedupe, ignored chats and the judge."""
from types import SimpleNamespace

import pytest

from app import judge, ledger, main
from app.judge import passes as real_passes

HEADERS = {"x-bridge-token": "bridge-secret"}
CHAT = "+15550100000@c.us"


def _body(**over):
    return {"from": CHAT, "number": "+15550100000", "body": "where are you", "type": "text", **over}


def _post(client, **over):
    return client.post("/webhook", json=_body(**over), headers=HEADERS).json()


def _auto_on(client):
    client.post("/api/auto-reply", json={"enabled": True})
    client.post("/api/contact-modes", json={"name": "Mom", "mode": "auto"})


@pytest.fixture()
def draft(monkeypatch):
    """Stand-in model: a grounded, plain English draft that the judge approves."""
    state = {"reply_text": "at home", "grounded": True, "needs_owner": False, "raise": False, "calls": []}

    def fake(contact_id, message_type, raw_text, media_base64):
        state["calls"].append(raw_text)
        if state["raise"]:
            raise RuntimeError("model down")
        return {"resolved_text": raw_text, "history": [], "reply_text": state["reply_text"],
                "grounded": state["grounded"], "needs_owner": state["needs_owner"]}

    monkeypatch.setattr(main, "run_agent", fake)
    monkeypatch.setattr(judge, "passes", lambda *a: True)
    monkeypatch.delenv("AUTO_REPLY_NON_ENGLISH", raising=False)
    return state


@pytest.mark.parametrize("over, draft_over, auto_on, mode, reason", [
    ({}, {"raise": True}, True, "auto", "error"),
    ({}, {}, False, "auto", "paused"),
    ({}, {}, True, "hold", "contact_mode"),
    ({"type": "image"}, {}, True, "auto", "media"),
    ({"is_forwarded": True}, {}, True, "auto", "forwarded"),
    ({"is_quoted": True}, {}, True, "auto", "quoted"),
    ({"body": "see https://example.com"}, {}, True, "auto", "link"),
    ({"timestamp": 1.0}, {}, True, "auto", "stale"),
    ({"body": "ሰላም ነህ"}, {}, True, "auto", "language"),
    ({"body": "مرحبا كيف حالك"}, {}, True, "auto", "language"),
    ({}, {"needs_owner": True}, True, "auto", "needs_owner"),
    ({}, {"grounded": False}, True, "auto", "not_grounded"),
    ({}, {"reply_text": ""}, True, "auto", "empty_reply"),
    ({}, {"reply_text": "I can pay you back"}, True, "auto", "money"),
    ({}, {"reply_text": "let's meet at home"}, True, "auto", "invite"),
    ({}, {"reply_text": "sure, I'm home"}, True, "auto", "promise"),
])
def test_hold_reasons(signed_in, draft, over, draft_over, auto_on, mode, reason):
    if auto_on:
        signed_in.post("/api/auto-reply", json={"enabled": True})
    signed_in.post("/api/contact-modes", json={"name": "Mom", "mode": mode})
    draft.update(draft_over)
    assert _post(signed_in, **over) == {"action": "hold", "reason": reason}
    assert signed_in.get("/api/held").json()["items"][0]["reason"] == reason


def test_judge_rejection_holds(signed_in, draft, monkeypatch):
    _auto_on(signed_in)
    monkeypatch.setattr(judge, "passes", lambda *a: False)
    assert _post(signed_in) == {"action": "hold", "reason": "judge"}


def test_rate_limit_holds_when_the_chat_slot_is_taken(signed_in, draft):
    _auto_on(signed_in)
    assert ledger.acquire_send_slot(CHAT) is True
    assert _post(signed_in) == {"action": "hold", "reason": "rate_limit"}


def test_kill_switch_flipped_during_judge_holds(signed_in, draft, monkeypatch):
    _auto_on(signed_in)

    def judge_then_switch_off(*a):
        signed_in.post("/api/auto-reply", json={"enabled": False})
        return True

    monkeypatch.setattr(judge, "passes", judge_then_switch_off)
    assert _post(signed_in) == {"action": "hold", "reason": "paused"}
    assert signed_in.get("/api/status").json()["auto_reply"] is False


def test_happy_path_auto_sends_once(signed_in, draft, monkeypatch):
    _auto_on(signed_in)
    seen = {}

    def judge_spy(message, reply, history):
        seen.update(message=message, reply=reply)
        return True

    monkeypatch.setattr(judge, "passes", judge_spy)
    assert _post(signed_in) == {"action": "send", "reply_text": "at home"}
    assert seen == {"message": "where are you", "reply": "at home"}
    assert signed_in.get("/api/held").json()["items"] == []
    items = signed_in.get("/api/messages?range=today").json()["items"]
    assert [(m["direction"], m["outcome"]) for m in items] == [("out", "auto"), ("in", "replied")]


def test_duplicate_message_id_is_ignored(signed_in, draft):
    _auto_on(signed_in)
    assert _post(signed_in, id="wa-msg-1")["action"] == "send"
    assert _post(signed_in, id="wa-msg-1") == {"action": "ignore"}
    assert len(draft["calls"]) == 1


@pytest.mark.parametrize("sender", ["123456789@g.us", "status@broadcast"])
def test_group_and_status_ids_are_ignored(signed_in, draft, sender):
    _auto_on(signed_in)
    assert _post(signed_in, **{"from": sender}) == {"action": "ignore"}
    assert draft["calls"] == []


class _FakeClient:
    def __init__(self, content=None, exc=None):
        self._content, self._exc = content, exc
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        if self._exc:
            raise self._exc
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))])


def test_judge_passes_on_a_clear_pass(monkeypatch):
    monkeypatch.setattr(judge, "_get_client", lambda: _FakeClient('{"supported": true, "commits": false}'))
    assert real_passes("where are you", "at home", []) is True


@pytest.mark.parametrize("content", [
    "not json",
    "",
    '["supported"]',
    '{"supported": "true", "commits": false}',
    '{"supported": true}',
    '{"supported": true, "commits": true}',
    '{"supported": false, "commits": false}',
])
def test_judge_fails_closed_on_odd_output(monkeypatch, content):
    monkeypatch.setattr(judge, "_get_client", lambda: _FakeClient(content))
    assert real_passes("where are you", "at home", []) is False


def test_judge_fails_closed_on_exception(monkeypatch):
    monkeypatch.setattr(judge, "_get_client", lambda: _FakeClient(exc=RuntimeError("boom")))
    assert real_passes("where are you", "at home", []) is False


def test_error_after_the_id_is_claimed_still_holds(signed_in, monkeypatch):
    from app import main

    def boom(*args):
        raise RuntimeError("database is locked")

    monkeypatch.setattr(main, "run_agent", lambda **kw: {
        "resolved_text": "where are you", "history": [], "reply_text": "at home",
        "grounded": True, "needs_owner": False})
    monkeypatch.setattr(main, "_hold_reason", boom)
    body = {"id": "boom-1", "from": "15550100000@c.us", "body": "where are you"}
    r = signed_in.post("/webhook", json=body, headers={"x-bridge-token": "bridge-secret"})
    assert r.json() == {"action": "hold", "reason": "error"}
    assert len(signed_in.get("/api/held").json()["items"]) == 1


def test_failed_automatic_send_is_queued_for_the_owner(signed_in):
    body = {"from": "15550100000@c.us", "body": "where are you", "reply_text": "at home"}
    assert signed_in.post("/send-failed", json=body).status_code == 401
    signed_in.post("/send-failed", json=body, headers={"x-bridge-token": "bridge-secret"})
    item = signed_in.get("/api/held").json()["items"][0]
    assert (item["reason"], item["reply"]) == ("send_failed", "at home")
