# Security Policy

## Supported versions

| Version | Supported |
| --- | --- |
| 0.1.0 | Yes |
| Earlier pre-release branches | No |

## Reporting a vulnerability

1. Do not open a public issue.
2. Report it privately through [GitHub private vulnerability reporting](https://github.com/Natnael-Dev/ghostreply/security/advisories/new).
3. If that is unavailable, contact the maintainer privately before any public disclosure.
4. Include the type of issue, steps or a minimal reproducer, and any suggested fix. Use fake data. Do not send real message text, phone numbers or session files.

## How the app is protected (0.1.0)

- **Sending is fail closed.** Auto-reply and direct send start off. Each contact starts on Hold. Only a contact set to Auto can get an automatic reply, and only when every rule, the second model check and the send limits pass. Any failure holds the reply.
- **The backend accepts webhooks only from the bridge.** Each request needs the shared `BRIDGE_API_TOKEN` in the `x-bridge-token` header.
- **The bridge API listens on 127.0.0.1 only.** It needs the same token and exposes three routes. It refuses group chats and bad input.
- **Recipients are limited.** Text and location sends from the dashboard and assistant use names from `contacts.json`. Held replies go to the chat ID stored by the backend.
- **Dashboard sign-in.** The password comes from `.env`. The session is a signed cookie with HttpOnly and SameSite=Strict. It lasts 30 days with "keep me signed in", otherwise 12 hours. Five wrong passwords from one IP block that IP for five minutes. Changing `DASHBOARD_PASSWORD` signs out every session.
- **Audit log is append-only.** Triggers block updates and deletes on `audit`.
- **Uncertain sends are never retried.** If a send's outcome is unknown, the item is marked `send_unknown`. An interrupted send is marked the same way at start-up. An automatic reply the bridge cannot deliver goes to Held as `send_failed`, also without a retry.
- **Message text is treated as data.** The reply model receives it as the user message. The judge receives it inside tags marked as untrusted. The dashboard assistant never receives message content.
- **Logs** carry event names, flags and short hashed chat IDs. They carry no message text and no phone numbers.
- **Secrets stay out of git.** `.env`, `contacts.json`, `data/`, `raw_exports/`, `*.db`, `*.bak` and `whatsapp-bridge/.wwebjs_auth/` are gitignored. CI runs Gitleaks and `scripts/scan_secrets.py`.

## Known risks

- **WhatsApp account risk.** `whatsapp-web.js` is an unofficial client. Automated use can get an account suspended or banned.
- **Local data is not encrypted.** The SQLite database holds held drafts, incoming and outgoing message text (`message_log`, kept for `MESSAGE_RETENTION_DAYS`) and contact IDs. Backups (`*.bak`) hold the same data. The WhatsApp session in `whatsapp-bridge/.wwebjs_auth/` works as a login, so treat it as a secret.
- **Anyone with your `.env` or your login session controls the app.** This includes the dashboard password and the bridge token.
- **Plain HTTP on localhost.** The dashboard does not use TLS. If you put it behind a tunnel or proxy, use HTTPS. `TRUST_PROXY=true` is only for a proxy you control.
- **Model errors.** The grounding flag and the second model check reduce risk. They do not remove it.
- **Dependency advisories.** `npm audit` reports 17 advisories in `whatsapp-web.js` and its dependency tree. No non-breaking fix is available. See the README limitations.
