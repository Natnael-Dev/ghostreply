<div align="center">

# GhostReply

Replies to your WhatsApp messages in your own voice. Anything it is not sure about waits in a dashboard for you.

[![CI](https://github.com/Natnael-Dev/ghostreply/actions/workflows/ci.yml/badge.svg)](https://github.com/Natnael-Dev/ghostreply/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](#quick-start)
[![Node 18+](https://img.shields.io/badge/node-18%2B-green.svg)](#quick-start)

</div>

> **Ban risk.** GhostReply drives WhatsApp Web through `whatsapp-web.js`, an unofficial client. Automated use can get your WhatsApp account suspended or banned. You use it at your own risk.

## What it does

GhostReply runs on your machine and watches your WhatsApp direct chats (not groups).

- A contact you set to **Auto** gets a reply written by a model in your voice, based only on a facts file you write. The reply is sent only if every check passes. Otherwise it is **held**.
- Every other contact is held. Held replies appear in the dashboard, where you can send, edit, or dismiss them.
- A chat assistant in the dashboard can send messages, draft messages for review, and share your location, all on your instruction.

It runs as two processes: a Python backend (FastAPI, SQLite) and a small Node.js bridge that talks to WhatsApp. They talk over localhost with a shared secret.

## Status

| Item | Status |
| --- | --- |
| Version | 0.1.0 |
| Channels | WhatsApp only. Telegram is on the roadmap. |
| Backend tests (`python -m pytest`) | VERIFIED at commit `efe2a1d`: 203 passed, Windows, Python 3.13 |
| Lint (`flake8`) | VERIFIED: no findings |
| Bridge tests (`npm test`) | VERIFIED: 6 passed |
| Bridge start-up | VERIFIED: started with system Chrome and printed the pairing QR code |
| npm audit (bridge) | VERIFIED: 17 advisories (9 moderate, 8 high). No non-breaking fix, see [Limitations](#limitations) |
| Pairing and sending on a real WhatsApp account | NOT VERIFIED |
| Real OpenAI calls (reply, judge, assistant) | NOT VERIFIED |
| Voice (Whisper) and image (BLIP) models | NOT VERIFIED |
| Decision accuracy (`evals/`) | NOT VERIFIED. Costs money to run, see [Tests and evals](#tests-and-evals) |

## Features

| Feature | What it does | Needs |
| --- | --- | --- |
| Auto-reply | Replies to contacts set to **Auto**, when auto-reply is on and all checks pass | `OPENAI_API_KEY` |
| Hold queue | Every other reply waits in the **Held** tab. Send, edit, or dismiss | Dashboard |
| Contact modes | Per contact: **Auto**, **Hold** (default), or **Ignore** | `contacts.json` |
| Kill switch | **Auto-reply** toggle pauses all automatic sending | Dashboard |
| Chat assistant | **Chat** tab: send, draft, share location, list messages. It never sees message content | `OPENAI_API_KEY` |
| Activity log | **Activity** tab: replies, holds, sends, mode changes | Dashboard |
| Messages view | **Messages** tab: messages in and out, filtered by contact and day | Dashboard |
| Location | Shares your phone's GPS fix (taken within the last 5 minutes) with a contact. The fix is cleared after one send | Browser location permission |
| Dictation | Speak into the chat box. Arabic or English | `requirements-ml.txt` (Whisper) |
| Spoken replies | Reads the assistant's replies aloud | Internet for Edge TTS, or `TTS_PROVIDER=openai` |
| Hands-free | **Say Mika** listens for the assistant's name while the tab is open | Chrome or Edge |
| Photo captions | Describes incoming photos for the model. Photos are still held | `requirements-ml.txt` (BLIP) |
| Tone examples | Short lines from `data/style_examples.md` shape the reply style | Nothing extra |
| Similar past replies | Retrieves similar past exchanges as tone examples | `requirements-ml.txt` and a built style index |

### Screenshots

Sample data only.

![Held replies tab with sample data](docs/screenshots/held-replies.jpg)

![Activity tab with sample data](docs/screenshots/activity.jpg)

## How a message is decided

```mermaid
flowchart TD
    A["WhatsApp message (bridge)"] --> B{"Direct chat, and in ALLOWED_CONTACTS if set?"}
    B -- no --> X["Ignored"]
    B -- yes --> C{"Contact mode is Ignore, or message already seen?"}
    C -- yes --> X
    C -- no --> D["Draft reply from facts, style, and recent history"]
    D --> E{"Draft failed, auto-reply paused, or contact not Auto?"}
    E -- yes --> H["Held for you"]
    E -- no --> F{"Message or draft rules hit?"}
    F -- yes --> H
    F -- no --> G{"Second model check passes?"}
    G -- no --> H
    G -- yes --> R{"Cooldown and hourly caps allow it?"}
    R -- no --> H
    R -- yes --> S["Sent after a short typing pause"]
    S -- "delivery fails" --> H
```

Rules can only add a hold. Nothing overrides a hold. Auto-reply is checked again after the second model check, so a pause takes effect for messages already in progress.

### Hold reasons

These are the reason codes stored with a held reply, with the text the dashboard shows.

| Code | Dashboard text | Triggered when |
| --- | --- | --- |
| `error` | Something went wrong while drafting it | Drafting or deciding raised an error |
| `paused` | Auto-reply was paused | Auto-reply is off |
| `contact_mode` | This contact is set to always ask you first | Contact mode is not Auto (Hold is the default) |
| `media` | It has a photo, video or file in it | Any non-text message, including voice notes and photos |
| `forwarded` | It was forwarded, not written by them | The message is forwarded |
| `quoted` | It replies to an older message | The message quotes another message |
| `link` | It contains a link | The message has a URL or a link preview |
| `stale` | The conversation moved on before I replied | The message is more than 5 minutes old when processed |
| `language` | I wasn't sure which language to use | Not recognised as English. Ge'ez script is always held. Set `AUTO_REPLY_NON_ENGLISH=true` to allow other languages |
| `needs_owner` | Needs you to answer | The model says only you can answer, or the model output was malformed |
| `not_grounded` | May contain a fact it wasn't sure about | The model had to guess a fact about you |
| `empty_reply` | The model gave no usable answer | The reply is empty |
| `money` | It mentions money or a payment | Money or payment words in the message or the reply |
| `invite` | It's an invitation you need to accept or decline | Invitation words in the message or the reply |
| `promise` | It would promise something for you | Promise words, or agreement wording in the reply |
| `judge` | A safety check flagged the reply | The second model check says the reply is unsupported or commits you to something |
| `rate_limit` | Too many replies in a short time | Per chat: 60 seconds between replies, at most 3 per hour. All chats: at most 20 per hour |
| `send_failed` | An automatic reply may not have been delivered. Check WhatsApp first | The bridge could not deliver an automatic reply. It is never retried |

## Quick start

You need Python 3.11+, Node.js 18+, an OpenAI API key, and a WhatsApp account you can link.

### Windows (PowerShell)

```powershell
cd C:\Dev\ghostreply
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
Copy-Item contacts.example.json contacts.json
Copy-Item data\about_me.example.md data\about_me.md
```

Open `.env` and set:

- `DASHBOARD_PASSWORD`: the password for the dashboard.
- `BRIDGE_API_TOKEN`: a random secret, the same value for the backend and the bridge. Generate one with `python -c "import secrets; print(secrets.token_hex(32))"`.
- `OPENAI_API_KEY`: your key.

Edit `contacts.json` (names and phone numbers, with country code) and `data\about_me.md` (the facts the assistant may state about you).

Start the backend, in the first terminal:

```powershell
uvicorn app.main:app --port 8000
```

Start the bridge, in a second terminal:

```powershell
cd C:\Dev\ghostreply\whatsapp-bridge
npm ci
npm start
```

The bridge prints a QR code. In WhatsApp, go to **Settings > Linked devices** and scan it. Then open http://127.0.0.1:8000/dashboard and sign in.

If `Activate.ps1` is blocked, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once.

### Linux and macOS

Same steps, with these commands:

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env && cp contacts.example.json contacts.json && cp data/about_me.example.md data/about_me.md
uvicorn app.main:app --port 8000        # first terminal
cd whatsapp-bridge && npm ci && npm start   # second terminal
```

## First-run safety

Leave these at their defaults until you have checked a few held replies.

1. **Auto-reply stays off.** It starts off on a new database. Turn it on only after you have reviewed drafts.
2. **Every contact stays on Hold.** Set one test contact to **Auto** in the **Contacts** tab, and only after you have read its held drafts.
3. **Limit the chats.** Put the numbers you want to allow in `ALLOWED_CONTACTS`. Leave it empty and the bridge forwards every direct chat (each still held unless its contact is Auto).
4. **Direct send stays off.** When off, the assistant shows a card to confirm before anything goes out.
5. **Keep `AUTO_REPLY_NON_ENGLISH=false`** unless you have tested replies in other languages.
6. **Keep the facts file short and true.** The model may only state what `data/about_me.md` says.

## Configuration

Every variable in `.env.example`. Defaults in the table are the code's defaults when the variable is unset.

| Variable | Default | What it does |
| --- | --- | --- |
| `DASHBOARD_PASSWORD` | none (required) | Password for the dashboard. Without it the dashboard returns 503. The old name `DASHBOARD_TOKEN` is still read |
| `BRIDGE_API_TOKEN` | none (required) | Shared secret sent as `x-bridge-token` between backend and bridge. Both must have it, or the bridge exits and webhooks return 401 |
| `OPENAI_API_KEY` | none (required) | Key for the reply model, the second check, and the assistant |
| `USER_NAME` | `the owner` | Your name, used in the persona prompt |
| `OWNER_GENDER` | empty | `female` or `male`, for grammatical gender only |
| `OWNER_TIMEZONE` | `UTC` | IANA timezone, for example `Africa/Addis_Ababa`. An invalid value stops startup |
| `ABOUT_ME_PATH` | `data/about_me.md` | The facts file. Relative paths are from the project root |
| `ALLOWED_CONTACTS` | empty | Comma-separated phone numbers, digits with country code, no spaces (a leading `+` is ignored). Empty means every direct chat is considered |
| `AUTO_REPLY_NON_ENGLISH` | `false` | `true` lets non-English messages be considered for auto-reply. Ge'ez script stays held |
| `MESSAGE_RETENTION_DAYS` | `30` | Days kept in the messages log. Minimum 1 |
| `OPENAI_MODEL` | `gpt-4o-mini` | Model for replies, the second check, and the assistant |
| `ASSISTANT_NAME` | `Mika` | The assistant's name in the dashboard |
| `STRIP_PUNCTUATION` | `false` | `true` removes most punctuation from replies |
| `BACKEND_URL` | `http://127.0.0.1:8000/webhook` | Where the bridge posts incoming messages |
| `BRIDGE_API_URL` | `http://127.0.0.1:3001` | Where the backend reaches the bridge |
| `BRIDGE_API_PORT` | `3001` | Port the bridge listens on, on 127.0.0.1 only |
| `TRUST_PROXY` | `false` | `true` makes the login rate limit use the client IP from `CF-Connecting-IP` or `X-Forwarded-For`. Only behind a proxy you control |
| `PUPPETEER_EXECUTABLE_PATH` | empty (bundled Chromium) | Path to a Chrome or Chromium the bridge should use |
| `TTS_PROVIDER` | `edge` | `edge` (free, needs internet) or `openai` |
| `OPENAI_TTS_MODEL` | `gpt-4o-mini-tts` | Model for `TTS_PROVIDER=openai` |
| `OPENAI_TTS_VOICE` | `coral` | Voice for `TTS_PROVIDER=openai` |
| `OPENAI_TTS_STYLE` | built-in style text | Speaking style for `TTS_PROVIDER=openai`. Commented out in the example |
| `DASHBOARD_VOICE_EN` | `en-US-AriaNeural` | Edge voice for English text |
| `DASHBOARD_VOICE_AR` | `ar-EG-SalmaNeural` | Edge voice for Arabic text |
| `WHISPER_MODEL_SIZE` | `small` | Whisper model for voice notes |
| `DASHBOARD_WHISPER_SIZE` | empty (uses `WHISPER_MODEL_SIZE`) | Whisper model for dictation in the dashboard |
| `WHISPER_LANGUAGE` | `auto` | Language for voice notes, or a fixed code. Dashboard dictation is limited to Arabic or English |
| `STYLE_RETRIEVAL` | `false` in `.env.example`, `true` when unset | Use similar past exchanges as tone examples. Needs the ML extras and a built style index |
| `EMBEDDING_MODEL` | `intfloat/multilingual-e5-base` | Sentence-embedding model for style retrieval |
| `EXPORT_OWNER_NAME` | empty | Your name exactly as it appears in WhatsApp exports. Used by `scripts/build_style_index.py` |

Read by the code but not in `.env.example`: `APP_LOG_FILE` (default `data/app.log`) and `DASHBOARD_TOKEN` (old name for `DASHBOARD_PASSWORD`).

## Optional extras

Core install is `requirements.txt`. The extras are optional and large.

- **Voice notes, photo captions, style examples:** `pip install -r requirements-ml.txt`. This pulls in PyTorch. Without it, voice notes and photos are held with reason `media`, and no style examples are used.
- **Image captions:** download the BLIP model once, about 1 GB:
  ```powershell
  python -m scripts.download_blip
  ```
- **Style examples:** put WhatsApp exports (`.txt`) in `raw_exports\`, set `EXPORT_OWNER_NAME`, then build the index and set `STYLE_RETRIEVAL=true`:
  ```powershell
  python -m scripts.build_style_index
  ```
  `scripts/extract_my_lines.py` lists your lines from exports so you can pick examples by hand. Keep exports and `data/style_index/` out of git. They hold personal data.
- **Tone examples by hand:** add lines starting with `- ` to `data/style_examples.md`. Put no facts about yourself in it.

## Tests and evals

```powershell
pip install -r requirements-dev.txt
python -m pytest
flake8 app scripts evals tests --max-line-length=120
cd whatsapp-bridge
npm test
cd ..
python scripts\scan_secrets.py
```

The tests use fake secrets and stand-ins for the ML modules, so they need no API key or model.

Decision evals (`python -m evals.run_eval`) run 36 cases from `evals/cases.jsonl` through the same checks as the live path. They call OpenAI, so they cost a few cents per run and need `OPENAI_API_KEY` in `.env`. They check content only, not per-contact mode, pause, or rate limits. They exit with code 1 if anything that should be held was sent. They have not been run for this release.

## Project structure

```text
app/              Backend: main.py (webhook), agent.py, llm.py, policy.py, judge.py,
                  approvals.py, controls.py, assistant.py, dashboard.py, dashboard.html, db.py
whatsapp-bridge/  Node bridge on whatsapp-web.js: index.js, bridge_api.js, message.js
migrations/       Forward-only SQLite migrations, 000 to 004
scripts/          Style index, BLIP download, export helper, secret scan
evals/            Decision cases and runner
tests/            pytest suite
data/             Example templates. Your real files and the database live here, gitignored
docs/             Architecture, runbook, decisions, provenance, screenshots
```

## Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| Signing in fails with a 503 message | `DASHBOARD_PASSWORD` is not set. Set it in `.env` and restart uvicorn |
| Bridge exits with `BRIDGE_API_TOKEN is not set` | Add the token to `.env` and start the bridge again |
| Webhook returns 401, nothing is drafted | The backend and bridge have different `BRIDGE_API_TOKEN` values. Fix `.env` and restart both |
| `Unknown contact. Add the name to contacts.json` | The name does not match a key in `contacts.json`. Matching ignores case |
| Every reply is held with `contact_mode` | Expected by default. Set the contact to **Auto** in the **Contacts** tab |
| Every reply is held with `paused` | Auto-reply is off. Turn it on in the dashboard |
| `Couldn't send. Is the WhatsApp bridge running?` | Start the bridge (`npm start`). The held reply stays in the queue |
| `Not sure it was delivered` | The send outcome is unknown. The item is marked `send_unknown` and is never retried automatically. Check WhatsApp before you send again |
| Held with reason `send_failed` | The bridge could not deliver an automatic reply. Check WhatsApp before you send it yourself. It is not retried |
| Voice notes and photos always held | Expected without `requirements-ml.txt`. Also held by design, reason `media` |
| Arabic script messages held as `language` | Expected by default. See `AUTO_REPLY_NON_ENGLISH` |
| Bridge exits on `disconnected` or `auth failed` | By design. Start it again with `npm start`. If pairing is lost, see [RUNBOOK](docs/RUNBOOK.md#re-pair-the-bridge) |
| Dictation or hands-free does not work | Needs HTTPS (or `localhost`) and a browser that supports recording. Hands-free needs Chrome or Edge |

Logs are JSON lines on stdout and in `data/app.log`. They contain no message text and no phone numbers.

## Limitations

- **Unofficial client.** `whatsapp-web.js` is not an official WhatsApp API. See the ban warning at the top.
- **Not tested live.** Pairing, receiving, and sending on a real account, and real OpenAI calls, are not verified for this release.
- **Text-only replies.** Voice notes, photos, videos, files, and links are held. Replies are never voice notes.
- **Direct chats only.** Group chats, status updates, and newsletters are ignored.
- **One owner, one process pair.** SQLite, a single backend, and a single bridge. No multi-user or multi-device setup.
- **Facts come from you.** The model answers only from `data/about_me.md` and the conversation. A short or stale facts file means more holds, or wrong answers the checks did not catch.
- **Checks are not a guarantee.** The grounding flag and the second model check are model judgements. They reduce risk and do not remove it.
- **No restart manager.** The bridge exits on disconnect. Nothing restarts it for you.
- **Dependency advisories.** `npm audit` reports 17 advisories in `whatsapp-web.js` and its dependency tree (9 moderate, 8 high). The only fix npm offers is a semver-major change to `whatsapp-web.js` 1.17.1, so there is no non-breaking fix yet. Review them before you expose the bridge to anything beyond your own machine.
- **Local dashboard.** The dashboard is served over plain HTTP on 127.0.0.1. If you put it behind a tunnel or proxy, use HTTPS and read the `TRUST_PROXY` row above.

## Roadmap

- **Telegram channel.** Specified in [`docs/DECISIONS.md`](docs/DECISIONS.md) (ADR-001, ADR-002). Not built. Earlier scaffolding is in the git history from before this release branch.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Report vulnerabilities as described in [SECURITY.md](SECURITY.md).

## License

MIT. See [LICENSE](LICENSE).

Parts of this project derive from [Whatsapp-Assistant-Agent](https://github.com/Shahd132/Whatsapp-Assistant-Agent) by Shahd132, used with the author's written permission. The baseline import and its files are listed in [`docs/PROVENANCE.md`](docs/PROVENANCE.md).
