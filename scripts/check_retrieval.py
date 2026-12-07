"""
Retrieval check (no AI): does V2/V3 retrieval actually send the model the text that holds the answer?

What it does
------------
For every deal and every field whose answer-key value is not NOT_FOUND, it rebuilds the exact
text that V2/V3 would send for that field's group (retrieve() + sections_to_text() from
03_extract.py) and checks whether the answer key's source_quote is inside it.

Why it matters
--------------
If the quote is not in the retrieved text, the model cannot find the value, however good it is.
This separates two kinds of error in the paper:
    retrieval misses  -> the right section was never sent  (measured here, free and repeatable)
    model errors      -> the section was sent but the model got it wrong (measured by 04_evaluate.py)

For each miss it also prints where the quote actually lives: the section's rank in the keyword
score (1 = best) and its size, so you can see whether a larger top_k or a longer max_section_chars
would have caught it.

How to run (after 02_parse.py)
------------------------------
    python scripts/check_retrieval.py                     # development deals (use while tuning)
    python scripts/check_retrieval.py --split holdout     # only once tuning is final
"""

import argparse
import importlib.util
import json
from pathlib import Path

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent.parent

# 03_extract.py starts with a digit, so "import 03_extract" is not valid Python.
# importlib loads it from its file path instead, so we reuse the exact same retrieval code.
_spec = importlib.util.spec_from_file_location("extract", Path(__file__).resolve().parent / "03_extract.py")
extract = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(extract)


def section_rank(sections: list[dict], group: str, quote: str) -> tuple[str, str, str]:
    """Where the quote really is: (rank by keyword score, heading, size in characters)."""
    kws = extract.SETTINGS["retrieval"]["keywords"][group]
    scored = []
    for s in sections:  # same scoring rule as retrieve(), but keep every section
        body, head = s["text"].lower(), s["heading"].lower()
        scored.append((sum(body.count(k) for k in kws) + 5 * sum(head.count(k) for k in kws), s))
    scored.sort(key=lambda x: -x[0])
    for rank, (score, s) in enumerate(scored, start=1):
        if quote in extract.squash(f"{s['heading']}\n{s['text']}"):
            rank_text = str(rank) if score else f"{rank} (score 0)"
            return rank_text, s["heading"][:60], f"{len(s['text']):,}"
    return "not in any section", "", ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["development", "holdout", "all"], default="development")
    args = ap.parse_args()

    deals = pd.read_csv(PROJECT_DIR / "config" / "deals.csv", dtype=str)
    key = pd.read_csv(PROJECT_DIR / "data" / "ground_truth" / "answer_key.csv", dtype=str).fillna("")
    key = key.merge(deals[["deal_id", "split"]], on="deal_id")
    if args.split != "all":
        key = key[key.split == args.split]
    key = key[key.value != "NOT_FOUND"]  # nothing to retrieve when the filing has no value
    group_of = dict(zip(extract.DICT.field_id, extract.DICT.group))

    results, misses = [], []
    for deal_id, rows in key.groupby("deal_id", sort=False):
        path = extract.PROC_DIR / deal_id / "sections.jsonl"
        sections = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines()]
        # The text sent to the model, built once per group exactly as 03_extract.py builds it
        sent = {g: extract.squash(extract.sections_to_text(extract.retrieve(sections, g))) for g in extract.GROUPS}
        for r in rows.itertuples():
            group = group_of[r.field_id]
            quote = extract.squash(r.source_quote)
            hit = bool(quote) and quote in sent[group]
            results.append({"split": r.split, "deal_id": deal_id, "field_id": r.field_id, "hit": hit})
            if not hit:
                rank, heading, size = section_rank(sections, group, quote)
                misses.append({"deal_id": deal_id, "field_id": r.field_id, "page": r.page,
                               "rank": rank, "section": heading, "section_chars": size})

    res = pd.DataFrame(results)
    print("Retrieval coverage (share of answer-key quotes inside the text sent to the model)\n")
    summary = res.groupby("split").hit.agg(fields="count", found="sum")
    summary["coverage"] = (summary.found / summary.fields).round(4)
    print(summary.to_string())
    print(f"\ntop_k_sections={extract.SETTINGS['retrieval']['top_k_sections']}, "
          f"max_section_chars={extract.SETTINGS['retrieval']['max_section_chars']}")
    if misses:
        print(f"\n{len(misses)} misses (rank = the section's place in the keyword ranking; "
              f"a rank within top_k means the quote was cut off by max_section_chars):\n")
        print(pd.DataFrame(misses).to_string(index=False))


if __name__ == "__main__":
    main()
