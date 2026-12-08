"""
Offline walkthrough: from an EDGAR disclosure to a review decision, for Toyota 2025-A's reserve
account and overcollateralization. No AI call, no network, no downloaded filings needed.

    python scripts/demo_walkthrough.py                      # prints the walkthrough
    python scripts/demo_walkthrough.py > /tmp/out.txt && diff /tmp/out.txt examples/toyota_2025a/expected_output.txt

Inputs (all in examples/toyota_2025a/):
  filing_excerpt.txt   the relevant passages of the 424B5, with section and printed page
  saved_answers.json   what V1, V2 and V3 returned in the real run (copied from output/extractions.csv)
  answer_key.json      the hand-checked facts: type (stated value / rule / derivable only), every
                       form the filing states, the derived amount and the inputs needed for it

For each answer the script shows the four steps an analyst would see:
  1. code check     is V3's quote really in the filing, and is the number in the quote?
  2. evidence rule  does the quote name the field and its date (closing date vs payment date)?
  3. score          what the answer is, measured against the key (scripts/scoring.py)
  4. decision       accept with the quote, or send to review, and why
"""

import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from scoring import FieldRule, KeyFact, classify, evidence_supports, numbers, parse_forms, parse_rule  # noqa: E402

EX = ROOT / "examples" / "toyota_2025a"


def squash(t: str) -> str:
    """Same normalization as 03_extract.py's code check: lower case, letters/digits/./% only."""
    return re.sub(r"[^a-z0-9.%]", "", t.lower())


def code_check(value: str, quote: str, text: str) -> str:
    """Same rule as 03_extract.py: PASS, QUOTE_NOT_IN_FILING or VALUE_NOT_IN_QUOTE."""
    if not quote or squash(quote) not in squash(text):
        return "QUOTE_NOT_IN_FILING"
    q = {Decimal(x) for x in re.findall(r"\d+(?:\.\d+)?", quote.replace(",", ""))}
    if any(Decimal(n) not in q for n in re.findall(r"\d+(?:\.\d+)?", value.replace(",", ""))):
        return "VALUE_NOT_IN_QUOTE"
    return "PASS"


def decision(outcome: str, key: KeyFact, fact: dict, ev_ok, version: str) -> str:
    if outcome == "correct" and ev_ok:
        return "ACCEPT: stated value, with a checked quote attached for audit"
    if outcome == "correct":
        return "ACCEPT after a search: the value is right, but V1/V2 give no quote, so the analyst finds the source"
    if outcome == "correct_rule":
        return ("REVIEW (structural term): the filing defines this field as a rule, not a number. "
                f"The analyst keeps the rule and works out the amount for the date needed from: {fact['inputs']}")
    if outcome == "correct_not_found" and key.derived:
        return ("REVIEW (zero vs not stated): no percentage is stated; the filing gives "
                f"{fact['source'].split('(')[-1].rstrip(')')}. Record NOT_FOUND per the dictionary, or 0.00% as a derived value")
    if outcome == "correct_derived":
        return "REVIEW: a number worked out from the rule, not stated for this field and date"
    return f"REVIEW: {outcome}"


def main() -> None:
    text = (EX / "filing_excerpt.txt").read_text(encoding="utf-8")
    answers = json.loads((EX / "saved_answers.json").read_text(encoding="utf-8"))["answers"]
    facts = {f["field_id"]: f for f in json.loads((EX / "answer_key.json").read_text(encoding="utf-8"))["facts"]}
    rules = {r["field_id"]: FieldRule.from_row(r) for r in
             pd.read_csv(ROOT / "config" / "scoring_rules.csv", dtype=str, keep_default_na=False).to_dict("records")}
    filing_nums = set(numbers(text))
    closing = Decimal("4750000.00")

    print("VeriABS walkthrough: Toyota Auto Receivables 2025-A (Form 424B5, accession 0000929638-25-000276)\n")
    for fid in ["reserve_initial", "reserve_required", "initial_oc_pct"]:
        f = facts[fid]
        key = KeyFact(fid, f["value_type"], parse_forms(f["stated_forms"]), f["rule_text"], parse_forms(f["derived_forms"]),
                      closing_deposit_usd=closing)
        print("=" * 100)
        print(f"FIELD {fid} | measured on: {f['measurement']} | key type: {f['value_type']}")
        print(f"  source: {f['source']}")
        if f["stated_forms"]:
            print(f"  stated in the filing as: {f['stated_forms']}")
        if f["rule_text"]:
            r = parse_rule(f["rule_text"], closing)
            print(f"  disclosed rule: {f['rule_text']}")
            print(f"  rule as the scorer reads it: operator={r.op}, components={[c[1] for c in r.components]}")
        if f["derived_forms"]:
            print(f"  derived amount (not stated for this field and date): {f['derived_forms']}; inputs: {f['inputs']}")
        for a in sorted((a for a in answers if a["field_id"] == fid), key=lambda a: a["version"]):
            value = a["raw_value"] or a["value"]
            out = classify(value, a["unit"], key, rules[fid], filing_nums)
            print(f"\n  {a['version']} answered: {value[:110]}{'...' if len(value) > 110 else ''} ({a['unit'] or 'no unit'})")
            ev_ok = None
            if a["version"] == "V3" and a["source_quote"] and value != "NOT_FOUND":
                cc = code_check(value, a["source_quote"], text)
                ev_ok = evidence_supports(a["source_quote"], value, rules[fid])
                print(f"    1. code check: {cc}  (quote: \"{a['source_quote'][:90]}...\")")
                print(f"    2. evidence rule (quote names field and date): {'yes' if ev_ok else 'no'}; "
                      f"saved verifier verdict: {a['verification_status']}")
            print(f"    3. score: {out}")
            print(f"    4. {decision(out, key, f, ev_ok, a['version'])}")
    print("=" * 100)
    print("Analyst time savings are a hypothesis: this project did not time a manual review against the pipeline.")


if __name__ == "__main__":
    main()
