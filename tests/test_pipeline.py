"""
Tests for the parts of the pipeline around the scorer: building the key, counting outcomes, the
paired tests, the missing-data guards, and a regression check on the saved run's headline counts.
No AI calls, no network.

    python -m pytest tests -q
"""

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from scoring import FieldRule, KeyFact, classify  # noqa: E402

D = Decimal
RULES = {r["field_id"]: FieldRule.from_row(r)
         for r in pd.read_csv(ROOT / "config" / "scoring_rules.csv", dtype=str, keep_default_na=False).to_dict("records")}
FILING = {D("3013911.21"), D("3526448.55"), D("0.25"), D("1.00")}


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ev = load("evaluate", "04_evaluate.py")
cmp_ = load("compare", "06_compare.py")
HAVE_DATA = (ROOT / "data" / "processed" / "CARMX_2025-1" / "full_text.txt").exists()


# ---- floors and caps are scored alike (audit item 21) and the stated-key policy (item 15) -------

def test_floor_defined_by_a_printed_amount_accepts_the_rule_or_the_amount():
    # Carvana 2025-P1: "not less than the Reserve Account Initial Deposit", deposit printed as $3,013,911.21
    carvana = KeyFact("reserve_required", "rule", [(D("3013911.21"), "usd")],
                      "an amount not less than the Reserve Account Initial Deposit",
                      derived=[(D("0.50"), "percent")], closing_deposit_usd=D("3013911.21"))
    r = RULES["reserve_required"]
    assert classify("3013911.21", "USD", carvana, r, FILING) == "correct"
    assert classify("an amount not less than the Reserve Account Initial Deposit", "formula", carvana, r, FILING) == "correct_rule"
    assert classify("0.50", "percent", carvana, r, FILING) == "correct_derived"
    assert classify("3526448.55", "USD", carvana, r, FILING) == "wrong_value"


def test_floor_stated_as_an_amount_accepts_the_amount_or_the_same_floor_written_out():
    # CarMax 2025-2: "at least $3,526,448.55" is a stated value; the policy credits an answer whose
    # first number is the stated value, even when it is written as the filing's floor
    carmax = KeyFact("reserve_required", "stated", [(D("3526448.55"), "usd")])
    r = RULES["reserve_required"]
    assert classify("3526448.55", "USD", carmax, r, FILING) == "correct"
    assert classify("at least $3,526,448.55", "formula", carmax, r, FILING) == "correct"
    assert classify("at least $3,013,911.21", "formula", carmax, r, FILING) == "formula_not_value"


def test_rule_shaped_answer_against_a_stated_percentage_must_reduce_to_that_number():
    # Ally 2025-1: key 0.25%; the model wrote the whole "lesser of" sentence. The 2026-12-07 scorer
    # credited its FIRST number; the tightened scorer does not, because "lesser of 0.25% of the
    # initial pool and the notes" is a different amount once the notes pay down.
    ally = KeyFact("reserve_required", "stated", [(D("0.25"), "percent")])
    ans = "the lesser of at least 0.25% of the initial aggregate receivables principal balance and the notes"
    assert classify(ans, "formula", ally, RULES["reserve_required"], FILING) == "formula_not_value"
    assert classify(ans.replace("0.25%", "1.00%"), "formula", ally, RULES["reserve_required"], FILING) == "formula_not_value"
    # a floor with the one stated number still reduces to it
    assert classify("not less than 0.25% of the adjusted pool balance as of the cutoff date", "formula", ally,
                    RULES["reserve_required"], FILING) == "correct"
    # World Omni: "less the YSOC Amount" describes the adjusted pool, it is not a subtraction
    assert classify("0.25% of the aggregate starting principal balance less the YSOC Amount as of the Cutoff Date",
                    "formula", ally, RULES["reserve_required"], FILING) == "correct"


# ---- building the key: corrections are applied, and stale ones stop the run ------------------

def key_frame(value="4750000.00", unit="USD"):
    return pd.DataFrame([{"deal_id": "A", "field_id": "reserve_required", "value": value, "unit": unit,
                          "page": "", "source_quote": "q", "ambiguous": "", "notes": "", "verified_by_zaina": "",
                          "check_type": ""}])


EV_COLS = ["deal_id", "field_id", "value_type", "stated_forms", "rule_text", "derived_forms"]


def test_build_key_applies_label_corrections_and_evidence():
    corr = pd.DataFrame([{"deal_id": "A", "field_id": "reserve_required", "old_value": "4750000.00",
                          "new_value": "the lesser of (a) the amount deposited into the reserve account and (b) the notes",
                          "new_unit": "formula"}])
    evid = pd.DataFrame([["A", "reserve_required", "rule", "4750000.00 USD", "", "0.25 percent"]], columns=EV_COLS)
    key, facts = ev.build_key(key_frame(), corr, evid)
    f = facts[("A", "reserve_required")]
    assert key.value.iloc[0].startswith("the lesser of") and key.unit.iloc[0] == "formula"
    assert f.value_type == "rule" and f.exists
    assert f.stated == [(D("4750000.00"), "usd")] and f.derived == [(D("0.25"), "percent")]


def test_build_key_rejects_a_stale_correction():
    corr = pd.DataFrame([{"deal_id": "A", "field_id": "reserve_required", "old_value": "999",
                          "new_value": "NOT_FOUND", "new_unit": ""}])
    with pytest.raises(AssertionError, match="stale correction"):
        ev.build_key(key_frame(), corr, pd.DataFrame(columns=EV_COLS))


# ---- counting outcomes -------------------------------------------------------------------

def test_summarize_counts_strict_and_derived_accuracy():
    outcomes = ["correct", "correct_rule", "correct_derived", "missed", "correct_not_found"]
    df = pd.DataFrame({"version": "V1", "outcome": outcomes, "key_exists": [True, True, True, True, False]})
    m = ev.summarize(df, ["version"]).iloc[0]
    assert m.fields == 5 and m.disclosed_in_filing == 4
    assert m.accuracy == 0.75 and m.strict_accuracy == 0.5 and m.miss_rate == 0.25
    assert m.answer_correct == 0.8 and m.hallucination_rate == 0


# ---- paired tests ------------------------------------------------------------------------

def test_mcnemar_exact_p_values():
    assert cmp_.mcnemar_exact(0, 0) == 1.0
    assert cmp_.mcnemar_exact(2, 1) == 1.0
    assert round(cmp_.mcnemar_exact(6, 0), 4) == 0.0312        # V3 vs V2: six one-sided disagreements
    assert round(cmp_.mcnemar_exact(8, 1), 4) == 0.0391


def test_paired_counts_disagreements_and_bootstraps_by_deal():
    rows = []
    for d in range(4):
        for f in range(3):
            for v in ["V1", "V2", "V3"]:
                wrong = v == "V3" and f == 0                   # V3 wrong on one field in every deal
                rows.append({"deal_id": f"D{d}", "field_id": f"f{f}", "version": v,
                             "outcome": "missed" if wrong else "correct"})
    out = {r["comparison"]: r for r in cmp_.paired(pd.DataFrame(rows), {"correct"}, "t")}
    v3v2 = out["V3 minus V2"]
    assert v3v2["a_right_b_wrong"] == 4 and v3v2["a_wrong_b_right"] == 0
    assert v3v2["difference"] == round(8 / 12 - 1, 4)
    assert v3v2["boot_ci_low"] == v3v2["boot_ci_high"] == round(8 / 12 - 1, 4)  # same in every deal
    assert out["V2 minus V1"]["mcnemar_exact_p"] == 1.0


# ---- missing data stops the run instead of changing results (audit items 12 and 13) ---------

def test_missing_filing_stops_the_evaluator(tmp_path):
    with pytest.raises(FileNotFoundError, match="data/processed"):
        ev.filing_numbers("CARMX_2025-1", {}, tmp_path)


def test_token_accounting_explains_missing_data(monkeypatch, tmp_path):
    tok = load("token_accounting", "token_accounting.py")
    monkeypatch.setattr(tok.ex, "PROC_DIR", tmp_path / "processed")
    with pytest.raises(SystemExit, match="data archive"):
        tok.check_inputs()


# ---- regression: the saved run still gives the reported counts -------------------------------

def holdout_counts(df: pd.DataFrame) -> dict:
    h = df[(df.split == "holdout") & (df.key_exists.astype(str) == "True")]
    right = lambda g, col="outcome": int(g[col].isin({"correct", "correct_rule"}).sum())
    out = {v: right(h[h.version == v]) for v in ["V1", "V2", "V3"]}
    out["V3 before the gate"] = right(h[h.version == "V3"], "outcome_candidate")
    out["disclosed"] = len(h[h.version == "V1"])
    return out


HEADLINE = {"V1": 316, "V2": 315, "V3": 309, "V3 before the gate": 315, "disclosed": 317}         # submitted
STRICT_HEADLINE = {"V1": 314, "V2": 313, "V3": 306, "V3 before the gate": 312, "disclosed": 317}  # 2026-12-09


def test_saved_scores_give_the_reported_headline():
    scored = pd.read_csv(ROOT / "output" / "revised" / "scored.csv", dtype=str, keep_default_na=False)
    assert holdout_counts(scored) == HEADLINE
    strict = pd.read_csv(ROOT / "output" / "strict" / "scored.csv", dtype=str, keep_default_na=False)
    assert holdout_counts(strict) == STRICT_HEADLINE


@pytest.mark.skipif(not HAVE_DATA, reason="data/processed/ is not in git (see README, Data)")
@pytest.mark.parametrize("which", ["revised", "strict"])
def test_rescoring_the_saved_answers_reproduces_scored_csv(which):
    """The frozen scorer reproduces the submitted output/revised/ exactly; the current one output/strict/."""
    read = ev.read
    deals = read(ROOT / "config" / "deals.csv")[["deal_id", "split", "credit_tier"]]
    rules = {r["field_id"]: FieldRule.from_row(r) for r in read(ROOT / "config" / "scoring_rules.csv").to_dict("records")}
    gt = ROOT / "data" / "ground_truth"
    key, facts = ev.build_key(read(gt / "answer_key.csv"), read(gt / "label_corrections.csv"), read(gt / "key_evidence.csv"))
    scorer = ev.load_revised_scorer() if which == "revised" else ev.scoring
    df = ev.score(read(ROOT / "output" / "extractions.csv"), deals, rules, key, facts, scorer=scorer)
    saved = pd.read_csv(ROOT / "output" / which / "scored.csv", dtype=str, keep_default_na=False)
    assert list(df.outcome) == list(saved.outcome)
    assert list(df.outcome_candidate.fillna("")) == list(saved.outcome_candidate)
    assert holdout_counts(df) == (HEADLINE if which == "revised" else STRICT_HEADLINE)
