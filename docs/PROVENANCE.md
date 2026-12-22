# Provenance

## Upstream source

- Repository: https://github.com/Shahd132/Whatsapp-Assistant-Agent
- Author: Shahd132
- Used with the author's written permission, under this repository's MIT license (see [LICENSE](../LICENSE)).

## Baseline import

The baseline import is commit `29a3692`, "import baseline from the original whatsapp repo (sanitized)". It holds the upstream code this project started from. Later commits changed it.

The table below covers the code and configuration files that came from the baseline and are still in the tree at release 0.1.0. Files marked "modified" were changed after the import. Documentation files from the baseline are not listed, because they were rewritten for this release.

| File | Status |
| --- | --- |
| `.pre-commit-config.yaml` | unchanged |
| `app/__init__.py` | unchanged |
| `app/lang.py` | unchanged |
| `app/log.py` | unchanged |
| `evals/__init__.py` | unchanged |
| `tests/test_dashboard_auth.py` | unchanged |
| `tests/test_lang.py` | unchanged |
| `tests/test_llm_parse.py` | unchanged |
| `tests/test_phone_location.py` | unchanged |
| `.github/workflows/ci.yml` | modified |
| `.gitignore` | modified |
| `app/approvals.py` | modified |
| `app/assistant.py` | modified |
| `app/contacts.py` | modified |
| `app/controls.py` | modified |
| `app/dashboard.html` | modified |
| `app/dashboard.py` | modified |
| `app/db.py` | modified |
| `app/export_parser.py` | modified |
| `app/llm.py` | modified |
| `app/main.py` | modified |
| `app/memory.py` | modified |
| `app/stt.py` | modified |
| `app/style_retrieval.py` | modified |
| `app/tts.py` | modified |
| `app/vision.py` | modified |
| `evals/cases.jsonl` | modified |
| `evals/run_eval.py` | modified |
| `requirements.txt` | modified |
| `scripts/build_style_index.py` | modified |
| `scripts/extract_my_lines.py` | modified |
| `scripts/scan_secrets.py` | modified |
| `tests/conftest.py` | modified |
| `tests/test_contacts.py` | modified |
| `tests/test_db.py` | modified |
| `tests/test_export_parser.py` | modified |
| `tests/test_tts.py` | modified |
| `tests/test_webhook_and_controls.py` | modified |
| `whatsapp-bridge/bridge_api.js` | modified |
| `whatsapp-bridge/index.js` | modified |
| `whatsapp-bridge/package-lock.json` | modified |
| `whatsapp-bridge/package.json` | modified |

Baseline files that are not in the release tree: `app/agent_graph.py`, `app/download_blip.py`, `data/schedule.example.json`, `evals/results.json`, `tests/test_exporter_parser.py`.

Files written for this project, with no baseline origin, are not listed.
