# Contributing

Thanks for helping with GhostReply. Read [AGENTS.md](AGENTS.md) too: it sets coding and documentation rules for this repository.

## Set up

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
cd whatsapp-bridge
npm ci
cd ..
```

Linux and macOS: use `python3 -m venv .venv` and `source .venv/bin/activate`.

## Checks

Run these before you open a pull request.

| Check | Command |
| --- | --- |
| Backend tests | `python -m pytest` |
| Lint | `flake8 app scripts evals tests --max-line-length=120` |
| Bridge tests | `cd whatsapp-bridge` then `npm test` |
| Secret and personal-data scan | `python scripts/scan_secrets.py` |

CI (`.github/workflows/ci.yml`) runs the same checks, plus Gitleaks and `pip-audit -r requirements.txt`. The backend job runs on Python 3.11, 3.12 and 3.13. The bridge job runs on Node 22. CI runs on pushes to `main` and on pull requests to `main`.

## Safety rules

Do not weaken these. Reviewers check them first.

1. **Fail closed.** Defaults stay `auto_reply = 0`, `direct_send = 0`, and contact mode `hold`. A failure holds the reply.
2. **Checks only add holds.** No rule, judge or limit may turn a hold into a send.
3. **Audit log is append-only.** Migrations 002 and 004 block updates and deletes on `audit`. Do not add code that changes or removes audit rows.
4. **No message text, phone numbers or coordinates in logs.** Use `app/log.py` and log event names and flags only.
5. **No personal data in the repo.** Use the `*.example` templates. In fixtures, use the `555-01XX` pattern or a `FAKE_TEST_NUMBER` marker, which the scanner allows.
6. **Never read, print or commit secrets.** That includes `.env`, `contacts.json`, `data/`, `raw_exports/` and `whatsapp-bridge/.wwebjs_auth/`.

## Database changes

- Add a new file `migrations/NNN_short_name.sql` with the next number. Migrations are forward-only and run in name order at start-up. A backup is taken first.
- Do not edit a migration after it has shipped.
- `tests/test_migrations_parity.py` and `tests/test_audit_integrity.py` cover migrations and the audit triggers.

## Commits and branches

- Subject line: lowercase, imperative, no prefix, for example `add send slot check to the bridge`. This matches the project history.
- No AI attribution in commits or pull requests.
- Use a focused branch per change (`feat/`, `fix/`, `docs/`, `ci/`, `chore/`). One pull request per work item. Merge with a merge commit or a rebase. Do not squash.

## Documentation

- Describe what the code does now. Do not document features that are not built.
- Label measured claims with an evidence label (`VERIFIED`, `CLAIMED` or `UNKNOWN`), as AGENTS.md section 2 requires.
- `docs/SPEC.md` is a historical design spec. Do not update it to match new work.

## Reporting

- Security issues: follow [SECURITY.md](SECURITY.md). Do not open a public issue.
- Other bugs: open a GitHub issue. Leave out message text, phone numbers and session files.
