"""
Was the answer key's cited passage in the prompt the model actually received? (no AI calls)

For each V2/V3 miss on the holdout deals (the model said NOT_FOUND where the key has a value),
this rebuilds the exact prompt 03_extract.py sends for that deal, field group and version,
finds the saved response in output/raw_responses/ (data archive, Appendix B) whose prompt is
identical, and checks whether the key's source quote appears in that prompt after the same normalization the retrieval
diagnostic uses (lowercase; drop everything except a-z, 0-9, "." and "%").

It checks only the passage the key cites. It does not show that no other passage in the prompt
states the same value.

    python scripts/check_prompt_evidence.py   ->  output/revised/prompt_evidence.csv
"""

import importlib.util
import json
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
_spec = importlib.util.spec_from_file_location("extract", ROOT / "scripts" / "03_extract.py")
extract = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(extract)

RAW = ROOT / "output" / "raw_responses"
OUT = ROOT / "output" / "revised" / "prompt_evidence.csv"


def squash(t: str) -> str:
    return re.sub(r"[^a-z0-9.%]", "", str(t).lower())


def main() -> None:
    scored = pd.read_csv(ROOT / "output" / "revised" / "scored.csv", dtype=str).fillna("")
    misses = scored[scored.version.isin(["V2", "V3"]) & (scored.outcome == "missed")]
    key = pd.read_csv(ROOT / "data" / "ground_truth" / "answer_key.csv", dtype=str).fillna("")
    key = key.set_index(["deal_id", "field_id"])
    group_of = dict(zip(extract.DICT.field_id, extract.DICT.group))
    saved = {f.stem: json.loads(f.read_text(encoding="utf-8"))["prompt"] for f in sorted(RAW.glob("*.json"))}

    rows = []
    for m in misses.itertuples():
        # Rebuild the exact prompt 03_extract.py sent, then find the saved response with that prompt.
        sections = [json.loads(l) for l in (extract.PROC_DIR / m.deal_id / "sections.jsonl")
                    .read_text(encoding="utf-8").splitlines()]
        group = group_of[m.field_id]
        prompt = extract.build_prompt(extract.sections_to_text(extract.retrieve(sections, group)),
                                      group, with_quote=(m.version == "V3"))
        ids = [cid for cid, pr in saved.items() if pr == prompt]
        quote = squash(key.loc[(m.deal_id, m.field_id)].source_quote)
        rows.append({"version": m.version, "deal_id": m.deal_id, "field_id": m.field_id,
                     "cache_id": ";".join(ids) or "NOT_SAVED", "prompt_chars": len(prompt),
                     "key_quote_in_prompt": bool(quote) and quote in squash(prompt)})
    out = pd.DataFrame(rows)
    out.to_csv(OUT, index=False)
    print(out.to_string(index=False))
    print(f"\nwrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
