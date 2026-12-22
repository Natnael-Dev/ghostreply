"""Owner-persona config: timezone day boundaries, punctuation stripping, lazy file loading,
neutral prompts and the assistant's friendly failure replies."""
import json
from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from openai import OpenAIError

from app import controls, llm


@pytest.fixture(autouse=True)
def _fresh_caches():
    llm.knowledge_text.cache_clear()
    llm.style_examples.cache_clear()
    llm._system_prompt.cache_clear()
    yield
    llm.knowledge_text.cache_clear()
    llm.style_examples.cache_clear()
    llm._system_prompt.cache_clear()


# --- timezone day boundaries -------------------------------------------------

def test_today_starts_at_midnight_in_the_owner_timezone():
    tz = ZoneInfo("Africa/Cairo")
    now = datetime(2026, 12, 22, 1, 30, tzinfo=tz)   # 23:30 the day before in UTC
    since, until = controls.time_bounds("today", now)
    assert datetime.fromtimestamp(since, tz) == datetime(2026, 12, 22, tzinfo=tz)
    assert until is None


def test_yesterday_is_the_whole_previous_local_day():
    tz = ZoneInfo("Asia/Tokyo")
    now = datetime(2026, 12, 22, 9, 0, tzinfo=tz)
    since, until = controls.time_bounds("yesterday", now)
    assert datetime.fromtimestamp(since, tz) == datetime(2026, 12, 21, tzinfo=tz)
    assert datetime.fromtimestamp(until, tz) == datetime(2026, 12, 22, tzinfo=tz)


def test_last_7_days_starts_six_local_midnights_back():
    tz = ZoneInfo("America/New_York")
    now = datetime(2026, 12, 22, 23, 59, tzinfo=tz)
    since, _ = controls.time_bounds("last_7_days", now)
    assert datetime.fromtimestamp(since, tz) == datetime(2026, 12, 16, tzinfo=tz)


def test_default_now_uses_owner_timezone(monkeypatch):
    tz = ZoneInfo("Pacific/Kiritimati")   # UTC+14: already a new day when UTC is not
    monkeypatch.setattr(controls, "OWNER_TZ", tz)
    since, _ = controls.time_bounds("today")
    local_now = datetime.now(tz)
    assert datetime.fromtimestamp(since, tz).date() == local_now.date()
    assert datetime.fromtimestamp(since, tz).hour == 0


@pytest.mark.parametrize("bad", ["Mars/Base", "", "../etc", "Cairo"])
def test_invalid_owner_timezone_fails_clearly(bad):
    with pytest.raises(ValueError, match="OWNER_TIMEZONE"):
        llm._load_timezone(bad)


def test_valid_owner_timezone_loads():
    assert llm._load_timezone("Africa/Cairo").key == "Africa/Cairo"


# --- STRIP_PUNCTUATION -------------------------------------------------------

def test_punctuation_is_kept_by_default(monkeypatch):
    monkeypatch.delenv("STRIP_PUNCTUATION", raising=False)
    assert llm.clean_reply("  ok, fine. 6:30!  ") == "ok, fine. 6:30!"


def test_punctuation_is_removed_only_when_enabled(monkeypatch):
    monkeypatch.setenv("STRIP_PUNCTUATION", "true")
    assert llm.clean_reply("ok, fine. 6:30!") == "ok fine 6:30"
    assert llm.clean_reply("costs 3.5 ok?") == "costs 3.5 ok?"   # decimals and ؟ survive


def test_strip_punctuation_other_values_mean_off(monkeypatch):
    monkeypatch.setenv("STRIP_PUNCTUATION", "yes")
    assert llm.clean_reply("ok, fine.") == "ok, fine."


def test_parse_answer_applies_the_same_rule(monkeypatch):
    monkeypatch.setenv("STRIP_PUNCTUATION", "true")
    out = llm._parse_answer(json.dumps({"reply": "sure, tomorrow.", "grounded": True, "needs_owner": False}))
    assert out["reply"] == "sure tomorrow"


# --- lazy file loading -------------------------------------------------------

def test_about_me_is_read_from_about_me_path_at_first_use(monkeypatch, tmp_path):
    path = tmp_path / "me.md"
    path.write_text("# Me\n- Works on mobile apps\n", encoding="utf-8")
    monkeypatch.setenv("ABOUT_ME_PATH", str(path))
    assert llm.knowledge_text() == "# Me\n- Works on mobile apps"
    path.write_text("changed", encoding="utf-8")
    assert llm.knowledge_text() == "# Me\n- Works on mobile apps"   # cached until restart
    llm.knowledge_text.cache_clear()
    assert llm.knowledge_text() == "changed"


def test_missing_about_me_gives_empty_text(monkeypatch, tmp_path):
    monkeypatch.setenv("ABOUT_ME_PATH", str(tmp_path / "missing.md"))
    assert llm.knowledge_text() == ""


def test_relative_about_me_path_is_relative_to_repo_root(monkeypatch):
    monkeypatch.setenv("ABOUT_ME_PATH", "data/about_me.example.md")
    assert llm._about_me_path() == llm.ROOT / "data" / "about_me.example.md"


def test_only_dash_space_lines_are_style_examples(monkeypatch, tmp_path):
    path = tmp_path / "style.md"
    path.write_text("# Style\n- hey there\n-nope\nplain line\n-  spaced out  \n", encoding="utf-8")
    monkeypatch.setattr(llm, "STYLE_EXAMPLES_PATH", path)
    assert llm.style_examples() == "- hey there\n- spaced out"


def test_style_examples_empty_when_file_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(llm, "STYLE_EXAMPLES_PATH", tmp_path / "none.md")
    assert llm.style_examples() == ""


# --- prompt is generic --------------------------------------------------------

def test_prompt_uses_the_configured_name_and_no_gender_by_default(monkeypatch):
    monkeypatch.setattr(llm, "USER_NAME", "Sam")
    monkeypatch.setattr(llm, "OWNER_GENDER", "")
    prompt = llm._system_prompt()
    assert "You are Sam" in prompt
    assert "woman" not in prompt and "man." not in prompt
    assert "Cairo" not in prompt and "college" not in prompt


def test_gender_rule_appears_only_when_set(monkeypatch):
    monkeypatch.setattr(llm, "OWNER_GENDER", "female")
    assert "The owner is a woman" in llm._system_prompt()
    llm._system_prompt.cache_clear()
    monkeypatch.setattr(llm, "OWNER_GENDER", "male")
    assert "The owner is a man" in llm._system_prompt()


def test_prompt_says_no_punctuation_only_when_stripping_is_on(monkeypatch):
    monkeypatch.setenv("STRIP_PUNCTUATION", "true")
    assert "no punctuation marks" in llm._system_prompt()
    llm._system_prompt.cache_clear()
    monkeypatch.setenv("STRIP_PUNCTUATION", "false")
    assert "no punctuation marks" not in llm._system_prompt()


def test_chat_completion_sends_the_model_time_and_prompt(monkeypatch):
    sent = {}

    class Completions:
        def create(self, **kwargs):
            sent.update(kwargs)
            content = '{"reply": "hi", "grounded": true, "needs_owner": false}'
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])

    monkeypatch.setattr(llm, "_get_client", lambda: SimpleNamespace(chat=SimpleNamespace(completions=Completions())))
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.setattr(llm, "OWNER_TIMEZONE", "Africa/Cairo")
    now = datetime(2026, 12, 22, 10, 5, tzinfo=ZoneInfo("Africa/Cairo"))

    out = llm.chat_completion("hello", now=now)

    assert out == {"reply": "hi", "grounded": True, "needs_owner": False}
    assert sent["model"] == "gpt-4o-mini"
    expected = f"Current day and time: {now.strftime('%A')}, {now.strftime('%I:%M %p')} (Africa/Cairo)."
    assert sent["messages"][1]["content"] == expected
    assert sent["messages"][-1] == {"role": "user", "content": "hello"}


# --- assistant: friendly failures and tolerant input -------------------------

def test_openai_failure_returns_a_friendly_reply(monkeypatch, fresh_db, contacts_file):
    from app import assistant

    def boom(**kwargs):
        raise OpenAIError("service down")

    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=boom)))
    monkeypatch.setattr(assistant, "_get_client", lambda: client)
    out = assistant.assistant(assistant.ChatRequest(message="hi"))
    assert out["action"] is None and out["reply"]


def test_tool_arguments_must_be_a_json_object(monkeypatch, fresh_db, contacts_file):
    from app import assistant

    call = SimpleNamespace(function=SimpleNamespace(name="show_messages", arguments="[1, 2]"))
    msg = SimpleNamespace(content=None, tool_calls=[call])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: SimpleNamespace(choices=[SimpleNamespace(message=msg)]))))
    monkeypatch.setattr(assistant, "_get_client", lambda: client)
    out = assistant.assistant(assistant.ChatRequest(message="show"))
    assert out == {"reply": "I couldn't understand that instruction. Try rephrasing it.", "action": None}


def test_bad_history_entries_are_dropped(monkeypatch, fresh_db, contacts_file):
    from app import assistant

    cleaned = assistant._clean_history([
        None, "text", {"role": "system", "content": "x"}, {"role": "user"},
        {"role": "user", "content": None}, {"role": "assistant", "content": " hi "},
    ])
    assert cleaned == [{"role": "assistant", "content": "hi"}]


def test_arabic_canned_replies_are_gender_neutral():
    from app import assistant

    out = assistant.handle_call("send_message", {"contact": "nobody", "text": "x"}, ["Mom"], False, arabic=True)
    assert out == {"reply": "الاسم ده مش موجود في جهات الاتصال.", "action": None}
    sent = assistant._messages_reply(None, "today", "sent", 2, arabic=True)
    assert sent.startswith("اتبعت ")
