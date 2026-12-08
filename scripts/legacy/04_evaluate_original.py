"""
ORIGINAL SCORER, kept unchanged for comparison (frozen 2026-12-07). The revised scorer is
scripts/04_evaluate.py with rules in scripts/scoring.py. This copy reads the same saved outputs and
writes output/original/scored.csv and output/original/metrics.csv, the historical benchmark.

    python scripts/legacy/04_evaluate_original.py

Step 4 - EVALUATE: score every extraction against the human-verified answer key.

Each (deal, field, version) gets exactly one outcome:

  correct            matches the answer key
  wrong_value        a number that IS in the filing, but the wrong one (e.g. required reserve
                     instead of initial reserve, or the "New" column instead of the total)
  hallucination      a number that does NOT appear anywhere in the filing, or any value for a
                     field the filing doesn't state
  missed             NOT_FOUND although the filing states the value
  correct_not_found  NOT_FOUND and the filing really doesn't state it
  formula_not_value  the model wrote the filing's rule in words ("the lesser of ...") where the
                     key is a number; an error, but not a hallucination (see is_formula_answer)

Metrics (by version, and by version x field / credit tier):
  accuracy           correct / fields that exist in the filing   (a correct NOT_FOUND is never penalized)
  hallucination_rate hallucinations / all fields
  formula_rate       formula_not_value / fields that exist in the filing
  miss_rate          missed / fields that exist in the filing

Headline numbers use HOLDOUT deals only; development deals were used to tune prompts.

    python scripts/04_evaluate.py
"""

import re
from pathlib import Path

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parents[2]
OUT_DIR = PROJECT_DIR / "output"
PROC_DIR = PROJECT_DIR / "data" / "processed"


def numbers(text: str) -> list[float]:
    """All numbers in a string: '$1,515,152,457.31' -> [1515152457.31]; '10.15% + 2.00%' -> [10.15, 2.0]."""
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", str(text).replace(",", ""))]


def same(a: float, b: float) -> bool:
    """Equal after rounding: 9.4 == 9.40 and 759 == 759.1 (tolerance: 0.05% of the value, at least 0.005)."""
    if a == b:
        return True
    return abs(a - b) <= max(0.005, 0.0005 * abs(b))


def matches(pred: str, key_row: pd.Series) -> bool:
    p = numbers(pred)
    if not p:
        return False
    k = numbers(key_row["value"])
    if key_row["unit"] == "formula":
        # a formula is correct if every percentage in the key formula is in the answer
        return all(any(same(x, y) for x in p) for y in k)
    if any(same(p[0], y) or same(p[0] * 100, y) for y in k):  # also accept 0.094 for 9.40%
        return True
    # Reserve fields: the filing often states both a $ amount and the % it equals; either counts
    if key_row["field_id"].startswith("reserve_"):
        if any(same(p[0], y) for y in numbers(key_row["source_quote"])):
            return True
        return same_deposit_other_unit(p[0], key_row)
    return False


def same_deposit_other_unit(pred: float, key_row: pd.Series) -> bool:
    """Reserve fields: accept the same deposit stated in the other unit ($ vs % of the pool).

    Why: the data dictionary defines both reserve fields "as stated: a percentage of the initial
    pool balance, or a dollar amount". Filings often give both ("$22,487,571.11" and "1.00% of the
    Pool Balance"), so either form is a correct reading. We convert through the deal's
    initial_pool_balance from the answer key and allow 2% relative difference, because filings
    say "approximately". Rule decided on 2026-12-07 from development results, before any holdout run.
    """
    pool = numbers(key_row.get("pool", ""))
    key = numbers(key_row["value"])
    if not pool or not key or pool[0] == 0:
        return False
    pool, key = pool[0], key[0]
    pred_is_pct = pred <= 100       # a deposit of $100 or less is not realistic, so small values are %
    key_is_pct = key_row["unit"] == "percent"
    if pred_is_pct == key_is_pct:
        return False                 # same unit: already handled by the normal comparison
    converted = pred / pool * 100 if key_is_pct else pred / 100 * pool
    return abs(converted - key) <= 0.02 * abs(key)


_text_cache: dict[str, str] = {}


def in_filing(pred: str, deal_id: str) -> bool:
    """Does the predicted number appear anywhere in the filing's text?"""
    if deal_id not in _text_cache:
        f = PROC_DIR / deal_id / "full_text.txt"
        _text_cache[deal_id] = f.read_text(encoding="utf-8") if f.exists() else ""
    filing_nums = numbers(_text_cache[deal_id])
    p = numbers(pred)
    return bool(p) and any(same(p[0], y) for y in set(filing_nums))


# Words that show an answer is a rule written out, not a number
FORMULA_WORDS = ("lesser", "greater", "not less than", "equal to", "amount deposited")


def is_formula_answer(row: pd.Series) -> bool:
    """True if the model wrote the filing's rule in words instead of the number the key records.

    Why a separate outcome: for some reserve fields the model answered with the filing's real
    definition (for example "the lesser of (a) the amount deposited into the reserve account on
    the closing date and (b) ..."), quoted from the prospectus. Nothing was invented, so calling
    it a hallucination would overstate that error; but it is not the value either, so it still
    counts against accuracy. Decided on 2026-12-07 after the holdout run, as a relabeling only:
    accuracy does not change, only which error type these rows are counted under.
    """
    if row["unit_key"] == "formula":
        return False
    pred = str(row["value_pred"])
    if str(row["unit_pred"]).strip().lower() == "formula":
        return True
    no_filing_number = not in_filing(pred, row["deal_id"])
    return no_filing_number and any(w in pred.lower() for w in FORMULA_WORDS)


def classify(row: pd.Series) -> str:
    pred_nf = str(row["value_pred"]).strip().upper() in ("NOT_FOUND", "", "NAN")
    key_nf = row["value_key"] == "NOT_FOUND"
    if key_nf:
        return "correct_not_found" if pred_nf else "hallucination"
    if pred_nf:
        return "missed"
    key_row = pd.Series({"value": row["value_key"], "unit": row["unit_key"],
                         "field_id": row["field_id"], "source_quote": row["source_quote_key"],
                         "pool": row.get("pool_key", "")})
    if matches(row["value_pred"], key_row):
        return "correct"
    if is_formula_answer(row):
        return "formula_not_value"
    return "wrong_value" if in_filing(row["value_pred"], row["deal_id"]) else "hallucination"


def summarize(df: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    g = df.groupby(by)
    out = pd.DataFrame({
        "fields": g.size(),
        "exist_in_filing": g.apply(lambda x: (x.value_key != "NOT_FOUND").sum()),
        "correct": g.apply(lambda x: (x.outcome == "correct").sum()),
        "wrong_value": g.apply(lambda x: (x.outcome == "wrong_value").sum()),
        "hallucination": g.apply(lambda x: (x.outcome == "hallucination").sum()),
        "missed": g.apply(lambda x: (x.outcome == "missed").sum()),
        "correct_not_found": g.apply(lambda x: (x.outcome == "correct_not_found").sum()),
        "formula_not_value": g.apply(lambda x: (x.outcome == "formula_not_value").sum()),
    })
    out["accuracy"] = (out.correct / out.exist_in_filing).round(4)
    out["hallucination_rate"] = (out.hallucination / out.fields).round(4)
    out["formula_rate"] = (out.formula_not_value / out.exist_in_filing).round(4)
    out["miss_rate"] = (out.missed / out.exist_in_filing).round(4)
    return out.reset_index()


def main() -> None:
    key = pd.read_csv(PROJECT_DIR / "data" / "ground_truth" / "answer_key.csv", dtype=str, keep_default_na=False)
    ext = pd.read_csv(OUT_DIR / "extractions.csv", dtype=str, keep_default_na=False)
    deals = pd.read_csv(PROJECT_DIR / "config" / "deals.csv", dtype=str)[["deal_id", "split", "credit_tier"]]

    df = ext.merge(key[["deal_id", "field_id", "value", "unit", "source_quote", "ambiguous"]],
                   on=["deal_id", "field_id"], suffixes=("_pred", "_key"), how="left")
    df = df.merge(deals, on="deal_id")
    # Each deal's initial pool balance from the answer key, used to compare reserve $ and % (see above)
    pool = key[key.field_id == "initial_pool_balance"][["deal_id", "value"]].rename(columns={"value": "pool_key"})
    df = df.merge(pool, on="deal_id", how="left")
    df["outcome"] = df.apply(classify, axis=1)
    df.to_csv(OUT_DIR / "original" / "scored.csv", index=False)

    metrics = pd.concat([
        summarize(df, ["split", "version"]).assign(level="version"),
        summarize(df, ["split", "version", "field_id"]).assign(level="field"),
        summarize(df, ["split", "version", "credit_tier"]).assign(level="credit_tier"),
    ], ignore_index=True)
    metrics.to_csv(OUT_DIR / "original" / "metrics.csv", index=False)

    head = metrics[(metrics.level == "version")]
    print(head[["split", "version", "fields", "accuracy", "hallucination_rate", "formula_rate", "miss_rate"]].to_string(index=False))


if __name__ == "__main__":
    main()
