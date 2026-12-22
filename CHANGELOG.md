# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-22

WhatsApp only. Live WhatsApp pairing and sending, and real OpenAI calls, were not verified for this release.

### Added
- Auto-reply for WhatsApp direct chats. Every contact starts on **Hold**. **Auto** is set per contact.
- Send-or-hold gate: message rules, draft rules, a second model check, a cooldown per chat, and hourly caps.
- Held-reply queue with send (optionally edited) and dismiss. Drafts expire after 24 hours. Drafts older than 30 minutes need confirmation before sending.
- Dashboard with Chat, Held, Messages, Activity and Contacts tabs, and Auto-reply and Direct send switches.
- Dashboard assistant with four tools: send, draft, share location, and list messages. It never sees message content.
- Optional local models: voice notes and dictation (Whisper), photo captions (BLIP), similar-exchange retrieval.
- Spoken replies (Edge TTS by default, OpenAI TTS optional) and a hands-free wake name in the dashboard.
- SQLite schema with forward-only migrations (000 to 004), a backup before pending migrations, and an append-only audit table.
- Tests: 203 backend tests and 6 bridge tests. CI runs the secret scan, the backend on Python 3.11 to 3.13, and the bridge on Node 22.
- An automatic reply the bridge cannot deliver is held as `send_failed` and never retried.
- Retention purge also covers held items that are no longer pending, short chat memory, inbound message IDs and send history.
- Example templates: `.env.example`, `contacts.example.json`, `data/about_me.example.md`, `data/style_examples.example.md`.

### Security
- Fail-closed defaults: auto-reply off, direct send off, every contact on Hold, and any failure held.
- Dashboard sign-in uses a signed, HttpOnly, SameSite=Strict cookie. Five wrong passwords from one IP block sign-in from that IP for five minutes.
- The bridge API listens on 127.0.0.1 only, needs a shared token, and has three routes. Text and location sends use only names from `contacts.json`.
- Logs carry no message text and no phone numbers. Chat IDs in logs are short hashes.

### Removed
- Modules that were not reachable from the live send path, and the earlier agent-graph pipeline.
- Telegram is not in this release. It is on the roadmap.

### Known issues
- `npm audit` reports 17 advisories in `whatsapp-web.js` and its dependency tree. No non-breaking fix is available.
