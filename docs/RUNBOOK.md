# Operator Runbook

Day-to-day operation for GhostReply 0.1.0. Commands are for PowerShell on Windows. Linux and macOS equivalents are noted where they differ. Run commands from the project root unless stated.

## Start and stop

Start the backend first, then the bridge.

```powershell
# Terminal 1: backend, on 127.0.0.1:8000
.\.venv\Scripts\Activate.ps1
uvicorn app.main:app --port 8000

# Terminal 2: bridge, on 127.0.0.1:3001
cd whatsapp-bridge
npm start
```

Linux and macOS: `source .venv/bin/activate` instead of the activate script.

- Health check: `http://127.0.0.1:8000/health` returns `{"status": "ok"}`.
- A ready bridge prints `WhatsApp bridge is ready.` and `Bridge API on 127.0.0.1:3001`.
- Stop either process with Ctrl+C in its terminal.

## Pause and stop

| Goal | How |
| --- | --- |
| Stop automatic replies | Dashboard header: click **Auto-reply** until it shows Paused. Replies still queue in Held |
| Stop direct sends | Dashboard header: turn **Direct send** off |
| Stop everything | Stop the bridge (Ctrl+C). Nothing comes in or goes out |
| Force both switches off from a terminal | Run from the project root with the venv active, and the backend stopped or running: `python -c "from app import db; db.set_setting('auto_reply', '0'); db.set_setting('direct_send', '0')"` |

The auto-reply check runs again just before a send, so a pause also stops replies that were already being drafted.

## Held replies

- Open **Held**. **Send** sends the text in the box, which you can edit first. **Dismiss** discards it.
- Drafts older than 30 minutes ask for confirmation before they send.
- Drafts older than 24 hours expire and cannot be sent.
- `Couldn't send. Is the WhatsApp bridge running?` means the bridge is down. Start it. The item stays pending.
- `Not sure it was delivered` means the outcome is unknown. The item is `send_unknown`. Check WhatsApp before you write again. The app never retries it.
- If the backend stops in the middle of a send, the next start marks that item `send_unknown` the same way.
- An automatic reply the bridge could not deliver appears in Held with reason `send_failed`. Check WhatsApp before you send it yourself. It is not retried.

## Contacts and modes

- Add or edit names in `contacts.json` as `"Name": "number with country code"`. The file is read on each use, so no restart is needed.
- Set a contact's mode in the **Contacts** tab: **Auto**, **Hold** (the default) or **Ignore**.
- Any name or number not in `contacts.json` is held.

## Configuration and facts

- Edits to `.env` take effect when the backend and the bridge next start. Restart both.
- Edits to `data/about_me.md`, `data/style_examples.md` and the persona settings take effect after a backend restart. They are cached on first use.
- Changing `DASHBOARD_PASSWORD` signs every dashboard session out.
- Set `BRIDGE_API_TOKEN` to the same value for the backend and the bridge. A mismatch shows as 401 on the webhook.

## Database

- Location: `data\assistant.db`. Created on first start.
- Pending migrations run at start-up. If there are any and the database is not empty, a backup named `data\assistant.db.<UTC time>.bak` is made first.
- Manual backup. Stop the backend first.
  ```powershell
  Copy-Item data\assistant.db data\assistant.db.manual.bak
  ```
  Linux and macOS: `cp data/assistant.db data/assistant.db.manual.bak`
- Integrity check. Prints `ok` when the file is healthy.
  ```powershell
  python -c "import sqlite3; print(sqlite3.connect('data/assistant.db').execute('PRAGMA integrity_check').fetchone()[0])"
  ```
- Restore. Stop the backend, copy a `.bak` over `data\assistant.db`, then start the backend.
- Retention. Rows older than `MESSAGE_RETENTION_DAYS` are deleted at start-up and about once a day from `message_log`, from `messages` (short chat memory), from `held` (items no longer pending), and from `inbound_ledger` and `send_log`. Pending held replies and the audit log are kept.
- Backups and the database contain message text and phone numbers. Keep them private.

## Logs

- Events go to stdout and to `data\app.log`. Each line is a JSON object with `ts`, `level`, `event`, and any flags.
- The file rotates at 1 MB and keeps 3 old files. Set `APP_LOG_FILE` to change the path.
- Find errors:
  ```powershell
  Select-String -Path data\app.log -Pattern '"level": "error"'
  ```
- Lines carry no message text and no phone numbers. The HTTP access log is turned off, so query strings (which can hold contact names) are not logged.

## Re-pair the bridge

Use this when the bridge exits with `auth failed` or `disconnected`, or WhatsApp no longer shows the linked device.

1. Stop the bridge.
2. Delete only the WhatsApp session folder:
   ```powershell
   Remove-Item -Recurse -Force whatsapp-bridge\.wwebjs_auth
   ```
   Linux and macOS: `rm -rf whatsapp-bridge/.wwebjs_auth`. Do not delete `data\`.
3. Start the bridge again with `npm start` and scan the new QR code in WhatsApp under **Settings > Linked devices**.

The session folder works as a login. Do not share it.

## Upgrade

```powershell
git pull
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
cd whatsapp-bridge
npm ci
cd ..
```

Then restart the backend and the bridge. Migrations run at start-up.

## Sign-in

- The dashboard session lasts 30 days if you choose "keep me signed in", otherwise 12 hours.
- Five wrong passwords from one IP block that IP for five minutes.

## More

The environment variables and the common error messages are in the [README](../README.md#configuration) and its [troubleshooting table](../README.md#troubleshooting).
