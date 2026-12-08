"""
Find where a phrase appears in a parsed prospectus, with its section and printed page.

Used to spot-check the answer key against the 424B5 filing (no AI, no network):

    python scripts/find_evidence.py TAOT_2025-A "specified reserve account balance"
    python scripts/find_evidence.py TAOT_2025-A "adjusted pool balance" --max 5 --width 300

Each hit prints the deal's EDGAR accession number, the section heading, the printed page
range of that section, and the text around the match, so a label can be logged with its source.
"""

import argparse
import json
import re
from pathlib import Path

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent.parent
PROC_DIR = PROJECT_DIR / "data" / "processed"


def find(deal_id: str, pattern: str, width: int = 220, max_hits: int = 20) -> list[dict]:
    """Return hits as dicts: section_id, heading, pages, snippet."""
    rx = re.compile(pattern, re.I)
    hits = []
    for line in (PROC_DIR / deal_id / "sections.jsonl").read_text(encoding="utf-8").splitlines():
        s = json.loads(line)
        for m in rx.finditer(s["text"]):
            a, b = max(0, m.start() - width), min(len(s["text"]), m.end() + width)
            hits.append({"section_id": s["section_id"], "heading": s["heading"],
                         "pages": f"{s['page_start']}-{s['page_end']}",
                         "snippet": " ".join(s["text"][a:b].split())})
            if len(hits) >= max_hits:
                return hits
    return hits


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("deal_id")
    ap.add_argument("pattern", help="regular expression, case-insensitive")
    ap.add_argument("--width", type=int, default=220, help="characters of context on each side")
    ap.add_argument("--max", type=int, default=20)
    a = ap.parse_args()
    deal = pd.read_csv(PROJECT_DIR / "config" / "deals.csv", dtype=str).set_index("deal_id").loc[a.deal_id]
    print(f"{a.deal_id} | Form {deal.form} | accession {deal.accession_number} | {deal.primary_document}")
    for h in find(a.deal_id, a.pattern, a.width, a.max):
        print(f"\n[section {h['section_id']} | {h['heading'][:70]} | printed pages {h['pages']}]\n  ...{h['snippet']}...")


if __name__ == "__main__":
    main()
