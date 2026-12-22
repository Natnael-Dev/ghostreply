#!/usr/bin/env python3
"""Secret and Personal Data Scanner for ghostreply.

Performs:
1. Gitleaks scan (if gitleaks binary is present).
2. Separator-tolerant phone-number pattern check (spaces, dashes, parens, optional +).
   Explicit markers for fake test fixtures (e.g. FAKE_TEST_NUMBER, 555-01XX) are permitted.
3. Local real-name sweep using uncommitted .local-denylist (if present).
"""

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

# Matches candidates with optional country code, parentheses, spaces, dots, dashes
PHONE_CANDIDATE_REGEX = re.compile(
    r"(\+?\s*(?:\(\s*\d{1,4}\s*\)|\d{1,4})?[\s.-]*(?:\(?\s*\d{2,4}\s*\)?[\s.-]*){2,5}\d{2,4})"
)

# Explicit marker allowing fake test numbers in fixtures / tests
FAKE_NUMBER_MARKER = re.compile(
    r"(?i)(#\s*fake[-_]?test[-_]?number|FAKE_TEST_NUMBER|mock[-_]?phone|555[-_.]?01\d{2}|000[-_.]?0000|\+155501)"
)

IGNORED_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".pytest_cache",
    ".venv",
    "venv",
    "env",
    "build",
    "dist",
}

IGNORED_EXTENSIONS = {
    ".pyc",
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".enc",
    ".sqlite",
    ".db",
    ".bin",
    ".lock",
}

ALLOWED_PHONE_TEMPLATES = {
    "about_me.example.md",
    "contacts.example.json",
    ".env.example",
    ".gitleaksignore",
}


def load_local_denylist(root: Path) -> list[str]:
    denylist_file = root / ".local-denylist"
    if not denylist_file.is_file():
        return []
    with open(denylist_file, "r", encoding="utf-8", errors="ignore") as fp:
        lines = [line.strip() for line in fp if line.strip() and not line.startswith("#")]
    return [name for name in lines if len(name) >= 3]


def is_phone(raw_match: str) -> bool:
    digits = re.sub(r"\D", "", raw_match)
    # 10-15 digits, minus dates, loopback and zero placeholders
    return 10 <= len(digits) <= 15 and not digits.startswith(("2026", "127001", "0000000000"))


def scan_line(line: str, denylist: list[str]) -> list[str]:
    """One rule name per finding on this line."""
    kinds = []
    if not FAKE_NUMBER_MARKER.search(line):
        kinds += ["phone_pattern"] * sum(is_phone(m.group(0)) for m in PHONE_CANDIDATE_REGEX.finditer(line))
    kinds += ["denylisted_name"] * sum(bool(re.search(r"(?i)\b" + re.escape(n) + r"\b", line)) for n in denylist)
    return kinds


def scan_file(file_path: Path, denylist: list[str]) -> list[dict]:
    if file_path.name in ALLOWED_PHONE_TEMPLATES:
        return []
    try:
        with open(file_path, "r", encoding="utf-8", errors="replace") as fp:
            return [{"type": kind, "file": str(file_path), "line": line_no}
                    for line_no, line in enumerate(fp, start=1) for kind in scan_line(line, denylist)]
    except Exception:
        return []


def find_gitleaks() -> str | None:
    found = shutil.which("gitleaks")
    if found:
        return found
    # winget installs outside PATH by default
    winget = Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Packages"
    return next((str(p) for p in winget.glob("**/gitleaks.exe")), None)


def run_gitleaks(root: Path) -> int:
    """Exit code for the Gitleaks step: 0 when clean or not installed, 1 on a leak."""
    gitleaks_bin = find_gitleaks()
    if not gitleaks_bin:
        print("[1/2] Gitleaks binary not found in PATH; skipping binary run.")
        return 0
    print(f"[1/2] Running Gitleaks scan ({gitleaks_bin})...")
    if subprocess.run([gitleaks_bin, "git", "--no-banner", "--redact", str(root)]).returncode != 0:
        print("ERROR: Gitleaks detected secrets!")
        return 1
    print("PASS: Gitleaks reported 0 leaks.")
    return 0


def scan_tree(root: Path, denylist: list[str]) -> list[dict]:
    findings = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in IGNORED_DIRS]
        for filename in filenames:
            file_path = Path(dirpath) / filename
            if file_path.suffix not in IGNORED_EXTENSIONS:
                findings.extend(scan_file(file_path, denylist))
    return findings


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    print("=== ghostreply Secret & Privacy Scan ===")
    if run_gitleaks(root):
        return 1

    print("[2/2] Scanning files for separator-tolerant phone patterns and personal data...")
    findings = scan_tree(root, load_local_denylist(root))
    if findings:
        print(f"FAILED: Found {len(findings)} sensitive pattern matches:")
        for f in findings:
            print(f"  - [{f['type']}] {f['file']}:{f['line']}")
        return 1

    print("PASS: 0 phone patterns and 0 denylisted entries detected.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
