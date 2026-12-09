"""
Step 4 - EVALUATE (revised 2026-12-07, tightened 2026-12-09): score every saved extraction
against the answer key.

Where results go
  python scripts/04_evaluate.py              current scorer (scripts/scoring.py) -> output/strict/
  python scripts/04_evaluate.py --revised    frozen 2026-12-07 scorer (scripts/legacy/scoring_revised.py)
                                             -> output/revised/, the submitted results
  scripts/07_compare_strict.py then lists every grade that changed between the two.

No AI calls: this reads output/extractions.csv (the saved answers) and the answer key, so it can be
re-run for free. The original scorer is kept at scripts/legacy/04_evaluate_original.py and its
results at output/original/, so the two can be compared (scripts/06_compare.py).

What it does, in order
  1. Checks the saved answers: exactly one row per deal x field x version. Missing and duplicate
     rows are reported BEFORE any metric is computed, and duplicates stop the run.
  2. Builds the answer key: answer_key.csv (frozen 2026-12-07), plus the logged label corrections
     (label_corrections.csv) and the filing evidence for structural fields (key_evidence.csv).
     Each fact gets a type: stated value, disclosed rule, derivable only, or not disclosed.
  3. Scores each answer with the rules in scripts/scoring.py (field units, tolerances, signs,
     formulas). V3 is scored twice: its ORIGINAL candidate (before the verifier) and its FINAL answer.
  4. Writes scored.csv, metrics.csv, verifier.csv, validation.txt, key_audit.csv.
  5. Checks each quote separately (evidence_status). The quote never changes a value's grade.

Outcomes (one per answer)
  correct               the value the filing states for this field (any form the filing states)
  correct_rule          the filing's own rule for the field, same operator and components
  correct_derived       a number worked out from stated inputs (for example a reserve rule on day 1)
  correct_not_found     NOT_FOUND, and the filing does not state the value
  missed                NOT_FOUND although the filing states it (model miss)
  withheld              V3 only: the model found a value but the verifier rejected it
  formula_not_value     a rule written out where the filing states a number (a floor that reduces to
                        the stated number, such as "at least $3,526,448.55", is still correct)
  wrong_unit            the unit label does not fit the field, or contradicts the value ($ vs %)
  not_single_value      a scalar answer with no number or several numbers ("9.40% or 12.00%")
  wrong_rule            a rule that differs from the filing's rule (operator or components)
  wrong_value           a number that is in the filing, but not this field's value
  value_for_absent_field  a real filing number given for a field the filing does not state
  hallucination         a number that appears nowhere in the filing

Metrics
  accuracy          (correct + correct_rule + correct_derived) / fields the filing discloses
  strict_accuracy   (correct + correct_rule) / fields the filing discloses   (derived not counted)
  answer_correct    all correct outcomes, including correct NOT_FOUND / all fields
  hallucination_rate, miss_rate, withheld_rate as defined above

    python scripts/04_evaluate.py
"""

import argparse
import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd

import scoring
from scoring import CORRECT, FieldRule, KeyFact, is_not_found, numbers, parse_forms

PROJECT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_DIR / "output"
REV_DIR = OUT_DIR / "revised"      # frozen 2026-12-07 scorer: the submitted results
STRICT_DIR = OUT_DIR / "strict"    # current scorer (tightened 2026-12-09)
GT_DIR = PROJECT_DIR / "data" / "ground_truth"
PROC_DIR = PROJECT_DIR / "data" / "processed"
VERSIONS = ["V1", "V2", "V3"]


def read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, dtype=str, keep_default_na=False)


# ---------- 1. validation ---------------------------------------------------------------------

def validate(ext: pd.DataFrame, deals: pd.DataFrame, field_ids: list[str]) -> tuple[list[str], bool]:
    """One row per deal x field x version. Returns (report lines, ok_to_score)."""
    keys = ["deal_id", "field_id", "version"]
    expected = pd.MultiIndex.from_product([deals.deal_id, field_ids, VERSIONS], names=keys)
    present = pd.MultiIndex.from_frame(ext[keys])
    dup = ext[ext.duplicated(keys, keep=False)]
    missing = expected.difference(present)
    unknown = present.difference(expected)
    lines = [f"Saved answer rows: {len(ext)}; expected {len(expected)} "
             f"({deals.deal_id.nunique()} deals x {len(field_ids)} fields x {len(VERSIONS)} versions)",
             f"Duplicate rows: {len(dup)}", f"Missing rows: {len(missing)}", f"Unexpected rows: {len(unknown)}"]
    for split, g in deals.groupby("split"):
        sub = ext[ext.deal_id.isin(g.deal_id)]
        lines.append(f"  {split}: {g.deal_id.nunique()} deals, {len(sub)} rows "
                     f"({sub.drop_duplicates(keys).shape[0]} unique)")
    lines += [f"  missing: {m}" for m in list(missing)[:50]]
    lines += [f"  duplicate: {tuple(r)}" for r in dup[keys].drop_duplicates().values[:50]]
    lines += [f"  unexpected: {u}" for u in list(unknown)[:50]]
    return lines, dup.empty


# ---------- 2. the answer key -----------------------------------------------------------------

def build_key(key: pd.DataFrame, corrections: pd.DataFrame, evidence: pd.DataFrame) -> dict:
    key = key.copy()
    for c in corrections.itertuples():
        m = (key.deal_id == c.deal_id) & (key.field_id == c.field_id)
        assert m.sum() == 1, f"correction for unknown row {c.deal_id} {c.field_id}"
        assert key.loc[m, "value"].iloc[0] == c.old_value, f"stale correction {c.deal_id} {c.field_id}"
        key.loc[m, ["value", "unit"]] = [c.new_value, c.new_unit]
    ev = {(r.deal_id, r.field_id): r for r in evidence.itertuples()}
    facts = {}
    for r in key.itertuples():
        if is_not_found(r.value):
            vt, stated, rule_text = "not_disclosed", [], ""
        elif r.unit == "formula":
            vt, stated, rule_text = "rule", [], r.value
        else:
            vt, stated, rule_text = "stated", [(numbers(r.value)[0], r.unit.lower())], ""
        derived = []
        e = ev.get((r.deal_id, r.field_id))
        if e is not None:
            vt = e.value_type or vt
            stated = parse_forms(e.stated_forms) or stated
            rule_text = e.rule_text or rule_text
            derived = parse_forms(e.derived_forms)
            if vt != "stated":
                # a rule-type fact keeps only the forms key_evidence.csv lists as stated: the amount a
                # floor or cap is defined by, when the filing prints it (README, Scoring: floors and caps)
                stated = parse_forms(e.stated_forms)
        facts[(r.deal_id, r.field_id)] = KeyFact(r.field_id, vt, stated, rule_text, derived)
    # each deal's closing deposit in dollars, so a rule written with "$4,487,179.49" is understood
    for (deal, fid), f in facts.items():
        ri = facts.get((deal, "reserve_initial"))
        usd = [n for n, u in (ri.stated + ri.derived) if u == "usd"] if ri else []
        f.closing_deposit_usd = usd[0] if usd else None
    return key, facts


# ---------- 3. scoring ------------------------------------------------------------------------

def filing_numbers(deal_id: str, cache: dict, proc_dir: Path = PROC_DIR) -> set[Decimal]:
    """Every number in the filing's text. The hallucination check needs the filing, so a missing file
    stops the run: scoring without it would silently count every wrong value as a hallucination."""
    if deal_id not in cache:
        f = proc_dir / deal_id / "full_text.txt"
        if not f.exists():
            raise FileNotFoundError(
                f"{f} is missing. The parsed filings (data/processed/) are not in git: download the data "
                "archive (README.md, Data archive), or run scripts/01_acquire.py and scripts/02_parse.py.")
        cache[deal_id] = set(numbers(f.read_text(encoding="utf-8")))
    return cache[deal_id]


def load_revised_scorer():
    """The frozen 2026-12-07 scorer, to reproduce output/revised/ exactly."""
    spec = importlib.util.spec_from_file_location("scoring_revised",
                                                  PROJECT_DIR / "scripts" / "legacy" / "scoring_revised.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["scoring_revised"] = mod           # dataclasses look their module up while loading
    spec.loader.exec_module(mod)
    return mod


def score(ext: pd.DataFrame, deals: pd.DataFrame, rules: dict, key: pd.DataFrame, facts: dict,
          proc_dir: Path = PROC_DIR, scorer=scoring) -> pd.DataFrame:
    """One scored row per saved answer (no file writing, so tests can re-score the saved run).
    scorer: the module with classify() etc.; scoring (current) or load_revised_scorer() (frozen)."""
    classify, v3_final_outcome, evidence_supports = scorer.classify, scorer.v3_final_outcome, scorer.evidence_supports
    evidence_check = getattr(scorer, "evidence_check", None)
    cache: dict = {}
    rows = []
    for r in ext.merge(deals, on="deal_id").itertuples():
        fact, rule, nums = facts[(r.deal_id, r.field_id)], rules[r.field_id], filing_numbers(r.deal_id, cache, proc_dir)
        out = classify(r.value, r.unit, fact, rule, nums)
        cand_value = r.raw_value if (r.version == "V3" and r.raw_value) else r.value
        cand = classify(cand_value, r.unit, fact, rule, nums) if r.version == "V3" else ""
        if r.version == "V3":
            out = v3_final_outcome(out, r.value, cand_value, r.verification_status)
        k = key[(key.deal_id == r.deal_id) & (key.field_id == r.field_id)].iloc[0]
        has_cand = r.version == "V3" and not is_not_found(cand_value)
        row = {**r._asdict(), "value_key": k.value, "unit_key": k.unit, "source_quote_key": k.source_quote,
               "key_type": fact.value_type, "key_exists": fact.exists,
               "candidate_value": cand_value if r.version == "V3" else "",
               "outcome": out, "outcome_candidate": cand,
               "evidence_supports_field": evidence_supports(r.source_quote, cand_value, rule) if has_cand else ""}
        if evidence_check is not None:            # evidence, checked on its own; never feeds `outcome`
            row["evidence_status"] = evidence_check(r.source_quote, cand_value, rule) if has_cand else ""
        rows.append(row)
    df = pd.DataFrame(rows).drop(columns=["Index"])
    return df


OUTCOMES = ["correct", "correct_rule", "correct_derived", "correct_not_found", "missed", "withheld",
            "formula_not_value", "wrong_rule", "wrong_value", "value_for_absent_field", "hallucination"]
NEW_OUTCOMES = ["wrong_unit", "not_single_value"]          # added 2026-12-09 (current scorer only)


def summarize(df: pd.DataFrame, by: list[str], outcomes: list[str] = OUTCOMES + NEW_OUTCOMES) -> pd.DataFrame:
    rows = []
    for k, g in df.groupby(by):
        n = g.outcome.value_counts()
        exist = int(g.key_exists.sum())
        c = lambda o: int(n.get(o, 0))
        correct_any = c("correct") + c("correct_rule") + c("correct_derived")
        rows.append({**dict(zip(by, k if isinstance(k, tuple) else (k,))), "fields": len(g),
                     "disclosed_in_filing": exist,
                     **{o: c(o) for o in outcomes},
                     "accuracy": round(correct_any / exist, 4) if exist else None,
                     "strict_accuracy": round((c("correct") + c("correct_rule")) / exist, 4) if exist else None,
                     "answer_correct": round(sum(c(o) for o in CORRECT) / len(g), 4),
                     "hallucination_rate": round(c("hallucination") / len(g), 4),
                     "miss_rate": round(c("missed") / exist, 4) if exist else None,
                     "withheld_rate": round(c("withheld") / exist, 4) if exist else None})
    return pd.DataFrame(rows)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--revised", action="store_true",
                    help="use the frozen 2026-12-07 scorer and write output/revised/ (the submitted results)")
    args = ap.parse_args()
    scorer = load_revised_scorer() if args.revised else scoring
    REV_DIR = OUT_DIR / ("revised" if args.revised else "strict")   # noqa: N806 (where this run writes)
    REV_DIR.mkdir(parents=True, exist_ok=True)
    deals = read(PROJECT_DIR / "config" / "deals.csv")[["deal_id", "split", "credit_tier"]]
    rules = {r["field_id"]: FieldRule.from_row(r) for r in read(PROJECT_DIR / "config" / "scoring_rules.csv").to_dict("records")}
    field_ids = list(read(PROJECT_DIR / "config" / "data_dictionary.csv").field_id)
    ext = read(OUT_DIR / "extractions.csv")

    lines, ok = validate(ext, deals, field_ids)
    (REV_DIR / "validation.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[:8]))
    if not ok:
        sys.exit("Duplicate rows found: fix output/extractions.csv before computing metrics.")

    key, facts = build_key(read(GT_DIR / "answer_key.csv"), read(GT_DIR / "label_corrections.csv"),
                           read(GT_DIR / "key_evidence.csv"))
    df = score(ext, deals, rules, key, facts, scorer=scorer)
    df.to_csv(REV_DIR / "scored.csv", index=False)

    # V3's original candidate scored as if it were the final answer, for the before/after comparison
    cand = df[df.version == "V3"].assign(version="V3_candidate", outcome=lambda x: x.outcome_candidate)
    both = pd.concat([df, cand], ignore_index=True)
    oc = OUTCOMES if args.revised else OUTCOMES + NEW_OUTCOMES
    metrics = pd.concat([
        summarize(both, ["split", "version"], oc).assign(level="version"),
        summarize(both, ["split", "version", "field_id"], oc).assign(level="field"),
        summarize(both, ["split", "version", "credit_tier"], oc).assign(level="credit_tier"),
        summarize(both, ["split", "version", "key_type"], oc).assign(level="key_type"),
    ], ignore_index=True)
    metrics.to_csv(REV_DIR / "metrics.csv", index=False)

    # Verifier: how often it accepts, flags or withholds, and whether the withheld answers were right
    v3 = df[df.version == "V3"].copy()
    v3["gate"] = v3.verification_status.map({"SUPPORTED": "accepted", "AMBIGUOUS": "flagged (kept, needs review)",
                                             "UNSUPPORTED": "withheld", "NOT_FOUND": "no candidate"})
    v3["reason"] = v3.code_check.where(v3.code_check.isin(["QUOTE_NOT_IN_FILING", "VALUE_NOT_IN_QUOTE"]), "")
    v3.loc[(v3.gate == "withheld") & (v3.reason == ""), "reason"] = "model check said unsupported"
    v3["candidate_correct"] = v3.outcome_candidate.isin(CORRECT - {"correct_not_found"})
    ver = (v3.groupby(["split", "gate", "reason"])
             .agg(answers=("deal_id", "size"), candidate_correct=("candidate_correct", "sum"),
                  quote_supports_field=("evidence_supports_field", lambda s: int((s == True).sum())))  # noqa: E712
             .reset_index())
    ver.to_csv(REV_DIR / "verifier.csv", index=False)

    # Audit of the KEY's own quotes with the same field/date evidence rule (rows to spot-check)
    audit = []
    for k in key.itertuples():
        f = facts[(k.deal_id, k.field_id)]
        if f.value_type == "stated" and k.source_quote:
            ok_q = scorer.evidence_supports(k.source_quote, k.value if f.stated else "", rules[k.field_id])
            audit.append({"deal_id": k.deal_id, "field_id": k.field_id, "value": k.value,
                          "check_type": k.check_type, "quote_names_field_and_date": ok_q, "source_quote": k.source_quote})
    pd.DataFrame(audit).to_csv(REV_DIR / "key_audit.csv", index=False)

    head = metrics[metrics.level == "version"]
    print(head[["split", "version", "fields", "disclosed_in_filing", "accuracy", "strict_accuracy",
                "hallucination_rate", "miss_rate", "withheld_rate"]].to_string(index=False))
    print(f"Wrote {REV_DIR}")


if __name__ == "__main__":
    main()
