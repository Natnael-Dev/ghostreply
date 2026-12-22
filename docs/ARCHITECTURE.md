# Architecture (v0.1.0)

GhostReply has two processes on one machine. They talk over localhost with a shared secret.

```mermaid
flowchart LR
    WA["WhatsApp Web"] <--> B["Node bridge<br/>whatsapp-bridge/index.js<br/>whatsapp-web.js"]
    B -- "POST /webhook, /send-failed<br/>x-bridge-token" --> API["FastAPI backend<br/>app/main.py"]
    API -- "POST /send-reply, /send-text, /send-location<br/>x-bridge-token" --> B
    Owner["Owner's browser"] -- "/dashboard, /api/*<br/>signed session cookie" --> API
    API --> DB[("data/assistant.db")]
    API --> OpenAI["OpenAI API"]
    API -. "optional" .-> ML["Local models<br/>Whisper, BLIP, sentence-transformers"]
    API -. "speech" .-> Edge["Edge TTS (internet)"]
```

## Backend modules (`app/`)

| Module | Role |
| --- | --- |
| `main.py` | `POST /webhook`: checks the token and contact, drafts, decides send or hold, records the result. `POST /send-failed`: the bridge reports a reply it could not deliver, which is held. `GET /health` |
| `agent.py` | Turns one message into a draft: media to text, tone examples, model call |
| `llm.py` | Persona prompt, facts file, JSON reply parsing, punctuation cleanup |
| `policy.py` | Message, draft and keyword rules. Each rule can only force a hold |
| `judge.py` | Second model call. Returns `supported` and `commits` flags. Errors count as a fail |
| `ledger.py` | Exactly-once claim per message ID, and send slots (cooldown and hourly caps) |
| `approvals.py` | Held replies: list, send, dismiss |
| `controls.py` | Auto-reply and Direct send switches, contact modes, messages and activity views |
| `assistant.py` | Dashboard chat. Model tool calls. Listing messages is a database query |
| `dashboard.py`, `dashboard.html` | Sign-in, session, send and voice routes, and the page |
| `contacts.py` | Name and number lookups in `contacts.json` |
| `db.py` | SQLite access: held replies, audit, settings, modes, message log, retention |
| `migrations.py` | Runs pending migrations, with a backup first |
| `memory.py` | Last 8 exchanges (16 messages) per chat, for context |
| `stt.py`, `vision.py`, `tts.py`, `style_retrieval.py` | Optional speech, image and retrieval helpers, and TTS |
| `lang.py`, `export_parser.py` | Language choice for dictation, and parsing of WhatsApp exports |
| `log.py` | JSON-line logs to stdout and `data/app.log` |

## Bridge (`whatsapp-bridge/`)

| File | Role |
| --- | --- |
| `index.js` | Starts whatsapp-web.js, forwards incoming direct messages to the webhook, sends replies after a 2.5 to 6 second typing pause |
| `bridge_api.js` | Local API on 127.0.0.1 for `/send-text`, `/send-location` and `/send-reply` |
| `message.js` | Direct-chat filter, message type mapping, webhook payload |

## Data

| Path | Contents | In git |
| --- | --- | --- |
| `data/assistant.db` | SQLite database (tables below) | No |
| `data/assistant.db.<UTC time>.bak` | Backup made before pending migrations run | No |
| `data/app.log` | JSON-line log, rotated at 1 MB, 3 files kept | No |
| `data/about_me.md` | Facts the model may state about you | No |
| `data/style_examples.md` | Lines starting with `- `, used as tone examples | No |
| `data/style_index/` | Retrieval index built from exports | No |
| `contacts.json` | Name to phone or chat ID | No |
| `.env` | Configuration and secrets | No |
| `whatsapp-bridge/.wwebjs_auth/` | WhatsApp session | No |

Database tables:

- `held`: held replies and their status (`pending`, `sending`, `approved`, `rejected`, `expired`, `send_unknown`). Reason codes are in the README. Rows that are no longer pending are purged after `MESSAGE_RETENTION_DAYS`.
- `audit`: one row per decision or change. Append-only (triggers). Never purged.
- `messages`: last 16 messages per chat, for context. Rows older than the retention window are purged.
- `message_log`: sent and received bodies for the Messages tab. Purged after `MESSAGE_RETENTION_DAYS`.
- `contact_modes`: non-default modes only. Anything else is Hold.
- `settings`: `auto_reply`, `direct_send`, and the short-lived `phone_location` fix.
- `send_log`: sends in the last hour, for cooldowns and caps. Purged after the retention window.
- `inbound_ledger`: message IDs already processed. Purged after the retention window.
- `schema_migrations`: applied migrations.

## Message paths

**Incoming message.** The bridge posts the message to `/webhook` with the token. The backend:

1. Ignores it unless it is a direct chat and, when `ALLOWED_CONTACTS` is set, the number is in the list.
2. Looks up the contact's mode. `ignore` stops here.
3. Claims the message ID. A repeat is ignored.
4. Drafts a reply. A failure holds it with reason `error`.
5. Applies the hold rules in order: auto-reply off, contact not Auto, message rules, draft rules, second check, auto-reply off again, send slot. The first hit holds the reply.
6. Records the message in memory and the message log. Either stores a held reply or returns `send`. The bridge then sends the reply.

If an error occurs while deciding, the message is held with reason `error`, so it still reaches the owner.

If the bridge cannot deliver a reply it was told to send, it posts to `/send-failed`. The reply is held with reason `send_failed`. It is never retried.

The full reason list is in the [README](../README.md#hold-reasons).

**Held reply.** The dashboard lists `pending` items. Send moves the item `pending` to `sending`, then calls the bridge. On success it becomes `approved`. If the bridge is down, it goes back to `pending`. If the outcome is unclear, it becomes `send_unknown` and is never retried. Dismiss moves it to `rejected`. Items older than 24 hours become `expired`.

**Dashboard send.** Direct send on: the assistant's `send_message` goes out through `/api/send-text`, with a 3-second cooldown. Direct send off, or a draft: a card waits for confirmation. Location uses the phone's last fix (under 5 minutes old), with a 20-second cooldown. The fix is cleared after one send.

**Assistant.** The chat sends the owner's text and the contact list to the model. The model returns a tool call. The app runs it: contact matching, the send or draft card, or a database query for messages. Message content never reaches the model.

## Process notes

- The webhook is a plain `def`, so model calls run in a thread pool.
- `.env` and the facts file are read at start-up. Edits to `data/about_me.md` and `data/style_examples.md` take effect after a restart. `contacts.json` is read on each use.
- The bridge waits up to 180 seconds for a webhook reply.
- The bridge exits on `auth_failure` or `disconnected`. Nothing restarts it.
