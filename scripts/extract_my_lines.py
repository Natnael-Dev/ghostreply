"""
Lists only YOUR lines from one or more WhatsApp .txt exports, numbered and tagged
with their source file. Media placeholders, deleted messages and links are dropped
by the same rules the style index uses (app/export_parser.py).

This does NOT anonymize or curate anything. It just gives you a candidate list to
read and hand-pick from before anything goes into data/.

Usage (from the project root, one or more export files at once):
    python -m scripts.extract_my_lines "Your Name" candidates.txt export1.txt export2.txt ...

"Your Name" must match exactly how your name appears in the exports. If it is
spelled differently across chats, run the script once per spelling and merge the
output files yourself.
"""
import os
import sys
from pathlib import Path

from app.export_parser import is_skipped, parse_messages


def extract(export_path: str, my_name: str) -> list[str]:
    text = Path(export_path).read_text(encoding="utf-8")
    return [body for sender, body in parse_messages(text)
            if sender == my_name and body and not is_skipped(body)]


def main() -> None:
    if len(sys.argv) < 4:
        sys.exit('Usage: python -m scripts.extract_my_lines "Your Name" candidates.txt export1.txt [export2.txt ...]')
    my_name, out_path, export_paths = sys.argv[1], sys.argv[2], sys.argv[3:]

    total = 0
    with open(out_path, "w", encoding="utf-8") as out_f:
        for export_path in export_paths:
            source = os.path.basename(export_path)
            lines = extract(export_path, my_name)
            for line in lines:
                total += 1
                out_f.write(f"{total}. [{source}] {line}\n")
            print(f"  {source}: {len(lines)} lines extracted")

    print(f"\nExtracted {total} of your lines total (media/placeholders excluded).")
    print(f"Written to {out_path}. The [source] tag helps you anonymize correctly per chat.")
    print("Now read it and hand-pick about 15-20 good examples across all sources.")


if __name__ == "__main__":
    main()
