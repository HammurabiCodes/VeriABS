"""
Step 7 - COMPARE the submitted scoring (output/revised/, frozen 2026-12-07 scorer) with the
tightened scorer (output/strict/, scripts/scoring.py as of 2026-12-09).

No AI calls: both scorers grade the SAME saved answers (output/extractions.csv). Run
scripts/04_evaluate.py first so output/strict/ exists.

Writes output/strict/:
  comparison.csv   holdout headline per version: correct answers out of 317 disclosed fields, both scorers
  changes.csv      every answer whose grade changed, with the rule that changed it
  stress_test.csv  planted mistakes: how many each scorer wrongly accepts (see below)
  stats.csv        the paired tests from 06_compare.py, re-run on the strict grades
  evidence.csv     V3's quotes checked on their own (evidence_check), next to the verifier's decision
                   and whether the candidate value was right: a quote can be weak while the value is right

Why a stress test? The saved run mostly did not trip the loose rules, so rescoring it changes only a
few grades. That does not prove the new rules work. So we take every answer both scorers grade as
correct and plant one known mistake in a copy of it (a wrong unit label, a second number, a swapped
operator, the wrong timing). A good scorer must reject every planted mistake. Counting how many
each scorer still accepts measures the loophole directly.

    python scripts/07_compare_strict.py
"""

import importlib.util
import re
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import scoring  # noqa: E402
from scoring import FieldRule, numbers  # noqa: E402

REV, STRICT, GT = ROOT / "output" / "revised", ROOT / "output" / "strict", ROOT / "data" / "ground_truth"
RIGHT = {"correct", "correct_rule", "correct_derived"}


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


ev = load("evaluate", "04_evaluate.py")
cmp_ = load("compare", "06_compare.py")


def read(p: Path) -> pd.DataFrame:
    return pd.read_csv(p, dtype=str, keep_default_na=False)


# ---------- 1. headline ------------------------------------------------------------------------

def headline(r: pd.DataFrame, s: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for v in ["V1", "V2", "V3", "V3_candidate"]:
        def count(df):
            h = df[(df.split == "holdout") & (df.key_exists == "True")]
            if v == "V3_candidate":
                return int(h[h.version == "V3"].outcome_candidate.isin(RIGHT).sum()), len(h[h.version == "V3"])
            return int(h[h.version == v].outcome.isin(RIGHT).sum()), len(h[h.version == v])
        (rc, n), (sc, _) = count(r), count(s)
        rows.append({"version": "V3 before the verifier" if v == "V3_candidate" else v, "disclosed_fields": n,
                     "correct_submitted": rc, "correct_strict": sc, "change": sc - rc,
                     "accuracy_submitted": round(rc / n, 4), "accuracy_strict": round(sc / n, 4)})
    return pd.DataFrame(rows)


# ---------- 2. every changed grade, with the rule that changed it -----------------------------

def reason(x) -> str:
    new = x.outcome_strict
    if new == "wrong_unit":
        return "A: unit label does not fit the field or contradicts the value"
    if new == "not_single_value":
        return "B: scalar answer with zero or several numbers"
    if new == "formula_not_value":
        return "B/C: formula given for a stated value and it does not reduce to that one number"
    if new == "wrong_rule":
        return "C: operators, operands or timing differ from the filing's rule"
    return "other"


def changes(r: pd.DataFrame, s: pd.DataFrame) -> pd.DataFrame:
    keys = ["deal_id", "field_id", "version"]
    m = r.merge(s[keys + ["outcome", "outcome_candidate"]], on=keys, suffixes=("_submitted", "_strict"))
    out = []
    for col, label in [("outcome", "final answer"), ("outcome_candidate", "V3 candidate before the verifier")]:
        ch = m[m[f"{col}_submitted"] != m[f"{col}_strict"]].copy()
        ch["graded"] = label
        ch["outcome_submitted"], ch["outcome_strict"] = ch[f"{col}_submitted"], ch[f"{col}_strict"]
        ch["value"] = ch.candidate_value.where((col == "outcome_candidate") & (ch.candidate_value != ""), ch.value)
        out.append(ch)
    ch = pd.concat(out, ignore_index=True)
    ch["rule"] = ch.apply(reason, axis=1)
    return ch[["split", "deal_id", "field_id", "version", "graded", "value", "unit", "value_key", "unit_key",
               "key_type", "outcome_submitted", "outcome_strict", "rule"]]


# ---------- 3. stress test: plant a known mistake in a copy of each correct answer ----------------

WRONG_LABEL = {"usd": "percent", "percent": "USD", "count": "USD", "score": "percent", "months": "USD"}


def plant(value: str, unit: str, rule: FieldRule) -> list[tuple[str, str, str]]:
    """(mistake, value, unit) copies of one correct answer, each with exactly one planted mistake."""
    out = []
    if unit.lower() == "formula":
        t = value
        swaps = [("timing after -> before", r"after giving effect", "before giving effect"),
                 ("operator greater -> lesser", r"\bgreater of\b", "lesser of"),
                 ("operator lesser -> greater", r"\blesser of\b", "greater of"),
                 ("operator sum -> greater", r"\bsum of\b", "greater of"),
                 ("basis current -> cut-off", r"last day of the related collection period|end of the related collection period",
                  "cut-off date"),
                 ("floor -> cap", r"\bnot less than\b", "not more than")]
        for name, rx, new in swaps:
            if re.search(rx, t, flags=re.I):
                out.append((name, re.sub(rx, new, t, count=1, flags=re.I), unit))
        if re.search(r"after giving effect to all payments of principal", t, flags=re.I):
            out.append(("timing dropped", re.sub(r"\s*\(?after giving effect to all payments of principal[^)]*?"
                                                 r"(?:on (?:that|such) payment date)?\)?", "", t, flags=re.I), unit))
        if re.search(r"\bnotes\b", t, flags=re.I) and "%" not in t:
            out.append(("extra $ operand", t + " plus $1,000,000", unit))
        return out
    kind = "usd" if unit.lower() == "usd" else unit.lower()
    if rule.kind == "percent_or_usd":
        sym = "%" if kind == "percent" else "$"
        other = "USD" if kind == "percent" else "percent"
        out.append(("unit label swapped ($ <-> %)", value, other))
        out.append(("symbol contradicts label", (value + "%") if sym == "$" else ("$" + value), unit))
    else:
        out.append((f"wrong unit label ({WRONG_LABEL[kind]})", value, WRONG_LABEL[kind]))
        out.append(("symbol contradicts label", value + ("%" if kind != "percent" else ""),
                    "USD" if kind == "percent" else unit))
    n = numbers(value)[0]
    out.append(("second number added", f"{value} or {n * 2}", unit))
    out.append(("range given", f"{value} to {n * 2}", unit))
    out.append(("unit label missing", value, "") if rule.kind == "percent_or_usd" else
               ("unknown unit label", value, "bps"))
    return out


def stress(s: pd.DataFrame, facts: dict, rules: dict, revised_scorer) -> pd.DataFrame:
    base = s[(s.outcome.isin(RIGHT)) & (s.version.isin(["V1", "V2", "V3"]))]
    cache: dict = {}
    rows = []
    for r in base.itertuples():
        fact, rule = facts[(r.deal_id, r.field_id)], rules[r.field_id]
        nums = ev.filing_numbers(r.deal_id, cache)
        for mistake, v, u in plant(r.value, r.unit, rule):
            if mistake in ("unit label missing",) and rule.kind != "percent_or_usd":
                continue
            rows.append({"deal_id": r.deal_id, "field_id": r.field_id, "version": r.version,
                         "answer_type": "formula" if r.unit.lower() == "formula" else "single value",
                         "mistake": mistake, "planted_value": v, "planted_unit": u,
                         "submitted_scorer": revised_scorer.classify(v, u, fact, rule, nums),
                         "strict_scorer": scoring.classify(v, u, fact, rule, nums)})
    df = pd.DataFrame(rows)
    for c in ["submitted_scorer", "strict_scorer"]:
        df[c + "_accepts"] = df[c].isin(RIGHT)
    return df


def main() -> None:
    if not (STRICT / "scored.csv").exists():
        sys.exit("Run scripts/04_evaluate.py first (writes output/strict/).")
    r, s = read(REV / "scored.csv"), read(STRICT / "scored.csv")

    comp = headline(r, s)
    comp.to_csv(STRICT / "comparison.csv", index=False)
    ch = changes(r, s)
    ch.to_csv(STRICT / "changes.csv", index=False)

    rules = {x["field_id"]: FieldRule.from_row(x) for x in read(ROOT / "config" / "scoring_rules.csv").to_dict("records")}
    _, facts = ev.build_key(read(GT / "answer_key.csv"), read(GT / "label_corrections.csv"), read(GT / "key_evidence.csv"))
    st = stress(s, facts, rules, ev.load_revised_scorer())
    st.to_csv(STRICT / "stress_test.csv", index=False)
    st_sum = (st.groupby(["answer_type", "mistake"])
                .agg(planted=("mistake", "size"), submitted_scorer_accepts=("submitted_scorer_accepts", "sum"),
                     strict_scorer_accepts=("strict_scorer_accepts", "sum")).reset_index())

    hr = s[(s.split == "holdout") & (s.key_exists == "True")]
    stats = pd.DataFrame(cmp_.paired(hr, {"correct", "correct_rule"}, "strict"))
    stats.to_csv(STRICT / "stats.csv", index=False)

    v3 = s[(s.version == "V3") & (s.evidence_status != "")]
    evid = (v3.assign(candidate_right=v3.outcome_candidate.isin(RIGHT))
              .groupby(["split", "evidence_status", "verification_status", "candidate_right"])
              .size().rename("answers").reset_index())
    evid.to_csv(STRICT / "evidence.csv", index=False)

    pd.set_option("display.width", 200)
    print("Holdout, fields the filing discloses:\n" + comp.to_string(index=False))
    print(f"\nChanged grades: {len(ch)} "
          f"({(ch.graded == 'final answer').sum()} final answers, {(ch.graded != 'final answer').sum()} V3 candidates)")
    print(ch[["split", "deal_id", "field_id", "version", "graded", "outcome_submitted", "outcome_strict"]].to_string(index=False))
    print("\nStress test (planted mistakes each scorer wrongly accepts):\n" + st_sum.to_string(index=False))
    print(f"  total: submitted scorer accepts {int(st.submitted_scorer_accepts.sum())} of {len(st)}, "
          f"strict scorer accepts {int(st.strict_scorer_accepts.sum())}")
    print("\nV3 quotes, checked apart from the value (holdout):")
    print(evid[evid.split == "holdout"].to_string(index=False))
    print("\n" + stats.to_string(index=False))


if __name__ == "__main__":
    main()
