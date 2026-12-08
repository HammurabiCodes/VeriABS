"""
Machine check of data/ground_truth/key_evidence.csv against the parsed filings (no AI calls).

key_evidence.csv decides which forms of a value count (dollars, percent, a rule), which zeros are
stated and which fields are absent. Most rows were spot-checked by Claude, not confirmed by hand.
This script does not replace a human check; it confirms the mechanical part of each row:
  * every number listed as a STATED form appears in the filing text (exact, after formatting);
  * a rule's text appears in the filing, word for word after normalising spaces and quotes, or
    failing that, every number in it does;
  * a DERIVED form is NOT required to appear (it is worked out), so it is only reported.
Rows that fail are the ones to check by hand first.

    python scripts/check_key_evidence.py   ->  output/revised/key_evidence_check.csv
"""

import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from scoring import numbers, parse_forms  # noqa: E402

PROC = ROOT / "data" / "processed"


def norm(s: str) -> str:
    s = str(s).lower().replace("“", '"').replace("”", '"').replace("’", "'")
    return re.sub(r"\s+", " ", s).strip()


def main() -> None:
    ev = pd.read_csv(ROOT / "data" / "ground_truth" / "key_evidence.csv", dtype=str, keep_default_na=False)
    texts, rows = {}, []
    for r in ev.itertuples():
        if r.deal_id not in texts:
            f = PROC / r.deal_id / "full_text.txt"
            if not f.exists():
                raise SystemExit(f"{f} is missing: download the data archive (README.md, Data archive).")
            t = f.read_text(encoding="utf-8")
            texts[r.deal_id] = (set(numbers(t)), norm(t))
        nums, text = texts[r.deal_id]
        stated = parse_forms(r.stated_forms)
        missing = [f"{n} {u}" for n, u in stated if n not in nums and not (u == "percent" and n == 0)]
        zero_ok = all(n in nums or n == 0 for n, u in stated)
        rule_found = ""
        if r.rule_text:
            rule_found = "verbatim" if norm(r.rule_text) in text else (
                "numbers only" if all(n in nums for n in numbers(r.rule_text)) and numbers(r.rule_text) else "no")
        ok = not missing and rule_found in ("", "verbatim", "numbers only")
        rows.append({"deal_id": r.deal_id, "field_id": r.field_id, "value_type": r.value_type,
                     "stated_forms": r.stated_forms, "stated_numbers_in_filing": "yes" if not missing else "no: " + "; ".join(missing),
                     "explicit_zero": "yes" if any(n == 0 for n, _ in stated) else "",
                     "rule_text_in_filing": rule_found, "derived_forms": r.derived_forms,
                     "machine_check": "pass" if ok and zero_ok else "check by hand",
                     "human_confirmed": "yes" if "Zaina confirmed" in r.checked else "no"})
    out = pd.DataFrame(rows)
    out.to_csv(ROOT / "output" / "revised" / "key_evidence_check.csv", index=False)
    print(out.machine_check.value_counts().to_string())
    print(out[out.machine_check != "pass"].to_string(index=False))
    print("human confirmed:", (out.human_confirmed == "yes").sum(), "of", len(out))


if __name__ == "__main__":
    main()
