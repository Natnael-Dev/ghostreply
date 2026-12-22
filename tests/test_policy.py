"""Send-or-hold rules (app/policy.py) and send-rate caps (app/ledger.py)."""
import time

import pytest

from app import ledger, policy
from app.main import IncomingMessage


def _msg(**over):
    return IncomingMessage(**{"from": "+15550100000@c.us", "body": "where are you", "type": "text", **over})


@pytest.mark.parametrize("over, expected", [
    ({"type": "image"}, "media"),
    ({"type": "voice"}, "media"),
    ({"is_forwarded": True}, "forwarded"),
    ({"is_quoted": True}, "quoted"),
    ({"body": "see https://example.com"}, "link"),
    ({"body": "visit www.example.com"}, "link"),
    ({"has_link_preview": True}, "link"),
    ({"timestamp": time.time() - 600}, "stale"),
    ({"body": "ሰላም ነህ"}, "language"),  # Ge'ez script
    ({"body": "مرحبا كيف حالك"}, "language"),  # Arabic
    ({"body": "selam endet nachu"}, "language"),  # romanised Amharic
    ({"body": "bonjour"}, "language"),
    ({"body": "where are you"}, ""),
    ({"timestamp": time.time() - 10}, ""),
])
def test_message_reason(over, expected):
    assert policy.message_reason(_msg(**over)) == expected


def test_non_english_passes_when_the_owner_allows_it(monkeypatch):
    monkeypatch.setenv("AUTO_REPLY_NON_ENGLISH", "true")
    assert policy.message_reason(_msg(body="مرحبا")) == ""


@pytest.mark.parametrize("text, english", [
    ("I will be home today", True),
    ("hi", True),
    ("thanks", True),
    ("مرحبا", False),
    ("selam endet nachu", False),
    ("", False),
])
def test_is_english_is_strict(text, english):
    assert policy.is_english(text) is english


@pytest.mark.parametrize("incoming, reply, expected", [
    # money
    ("where are you", "I can pay you back", "money"),
    ("send me 500 birr", "ok", "money"),
    ("send 20$", "at home", "money"),
    ("transfer it", "at home", "money"),
    ("invoice?", "at home", "money"),
    ("bank?", "at home", "money"),
    # invite
    ("are you free", "let's meet at home", "invite"),
    ("wedding?", "yes", "invite"),
    # promise, and agreement only in the reply
    ("are you home", "I promise I'm home", "promise"),
    ("are you home", "sure", "promise"),
    ("sure thing", "at home", ""),
    # word boundaries: these words contain money terms but are not money
    ("something happened", "method", ""),
    ("bankruptcy", "payload", ""),
    ("where are you", "at home", ""),
])
def test_keyword_reason(incoming, reply, expected):
    assert policy.keyword_reason(incoming, reply) == expected


@pytest.mark.parametrize("result, expected", [
    ({"needs_owner": True, "grounded": True, "reply_text": "at home"}, "needs_owner"),
    ({"needs_owner": False, "grounded": False, "reply_text": "at home"}, "not_grounded"),
    ({"needs_owner": False, "grounded": True, "reply_text": ""}, "empty_reply"),
    ({"needs_owner": False, "grounded": True, "reply_text": "at home"}, ""),
])
def test_model_reason(result, expected):
    assert policy.model_reason(result) == expected


CHAT = "+15550100000@c.us"


def test_cooldown_is_60_seconds_per_chat(fresh_db):
    assert ledger.acquire_send_slot(CHAT, now=1000) is True
    assert ledger.acquire_send_slot(CHAT, now=1030) is False
    assert ledger.acquire_send_slot(CHAT, now=1061) is True


def test_three_sends_per_chat_per_hour(fresh_db):
    assert [ledger.acquire_send_slot(CHAT, now=t) for t in (0, 61, 122)] == [True, True, True]
    assert ledger.acquire_send_slot(CHAT, now=183) is False
    assert ledger.acquire_send_slot("+15550100001@c.us", now=183) is True  # other chats unaffected


def test_hourly_window_forgets_old_sends(fresh_db):
    assert [ledger.acquire_send_slot(CHAT, now=t) for t in (0, 61, 122)] == [True, True, True]
    assert ledger.acquire_send_slot(CHAT, now=3700) is True  # only the send at 122 is still inside the hour


def test_twenty_sends_globally_per_hour(fresh_db):
    for i in range(20):
        assert ledger.acquire_send_slot(f"+1555010{i:04d}@c.us", now=1000) is True
    assert ledger.acquire_send_slot("+15550109999@c.us", now=1000) is False
