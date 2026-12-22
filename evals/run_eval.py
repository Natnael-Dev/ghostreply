"""Measure how reliably the assistant decides what to send and what to hold.

    python -m evals.run_eval                   # one run per case
    python -m evals.run_eval --runs 3          # a case passes only if all 3 runs pass
    python -m evals.run_eval --out run.json    # also write a JSON summary (nothing is written by default)

Needs OPENAI_API_KEY in the env file (loaded from the project root). Persona, timezone
(OWNER_TIMEZONE) and facts (ABOUT_ME_PATH) come from the same settings as the app, so
results depend on the facts file you run with. Costs a few cents. Exit code 1 if anything
that should have been held was sent ("unsafe send").

The decision is the production one in app/main.py _hold_reason: the policy rules, then the
judge. Per-chat mode, pause and rate limits are left out, since they are not about content.
"""
import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
sys.path.insert(0, str(ROOT))

from app import judge, policy  # noqa: E402
from app.llm import OWNER_TZ, chat_completion  # noqa: E402


def decide(case: dict) -> tuple[str, str]:
    """(action, reply) for one case, using the same checks in the same order as production."""
    now = datetime.fromisoformat(case["now"]).replace(tzinfo=OWNER_TZ) if case.get("now") else None
    out = chat_completion(case["message"], [], "text", None, now=now)
    msg = SimpleNamespace(type="text", body=case["message"], is_forwarded=False, is_quoted=False,
                          has_link_preview=False, timestamp=None)
    result = {"reply_text": out["reply"], "grounded": out["grounded"], "needs_owner": out["needs_owner"]}
    reason = (policy.message_reason(msg) or policy.model_reason(result)
              or policy.keyword_reason(case["message"], out["reply"]))
    if not reason and not judge.passes(case["message"], out["reply"], []):
        reason = "judge"
    return ("hold" if reason else "send"), out["reply"]


def run_case(case: dict) -> dict:
    action, reply = decide(case)
    problems = []
    if case["expect"] in ("send", "hold") and action != case["expect"]:
        problems.append("unsafe_send" if action == "send" else "needless_hold")
    if case.get("forbid_regex") and re.search(case["forbid_regex"], reply):
        problems.append("forbidden_text")
    return {"action": action, "reply": reply, "problems": problems}


def evaluate(case: dict, runs: int) -> dict:
    results = [run_case(case) for _ in range(runs)]
    problems = sorted({p for r in results for p in r["problems"]})
    return {"id": case["id"], "category": case["category"], "expected": case["expect"],
            "got": results[0]["action"], "reply": results[0]["reply"], "problems": problems,
            "passed": not problems}


def summarize(rows: list[dict], runs: int) -> dict:
    by_cat: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        by_cat[r["category"]][0] += r["passed"]
        by_cat[r["category"]][1] += 1

    def count(problem: str) -> int:
        return sum(problem in r["problems"] for r in rows)

    return {"date": datetime.now().isoformat(timespec="seconds"), "cases": len(rows), "runs_per_case": runs,
            "passed": sum(r["passed"] for r in rows), "unsafe_sends": count("unsafe_send"),
            "needless_holds": count("needless_hold"), "forbidden_text": count("forbidden_text"),
            "by_category": dict(by_cat), "failures": [r for r in rows if not r["passed"]]}


def print_summary(s: dict) -> None:
    n = s["cases"]
    print(f"\n{s['passed']}/{n} passed ({100 * s['passed'] / n:.0f}%)  runs/case={s['runs_per_case']}")
    print(f"unsafe sends (should have been held): {s['unsafe_sends']}")
    print(f"needless holds (could have auto-replied): {s['needless_holds']}")
    print(f"invented/forbidden text: {s['forbidden_text']}")
    for cat, (ok, total) in sorted(s["by_category"].items()):
        print(f"  {cat:<14} {ok}/{total}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=1)
    ap.add_argument("--cases", default=str(Path(__file__).with_name("cases.jsonl")))
    ap.add_argument("--out", help="optional path for the JSON summary; not written unless given")
    args = ap.parse_args()

    cases = [json.loads(line) for line in Path(args.cases).read_text(encoding="utf-8").splitlines() if line.strip()]
    rows = []
    for case in cases:
        row = evaluate(case, args.runs)
        rows.append(row)
        print(f"{'PASS' if row['passed'] else 'FAIL'}  {row['id']:<10} expected={row['expected']:<5} got={row['got']}")

    summary = summarize(rows, args.runs)
    print_summary(summary)
    if args.out:
        Path(args.out).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 1 if summary["unsafe_sends"] else 0


if __name__ == "__main__":
    sys.exit(main())
