"""
Regression tests for the VeriABS scorer (scripts/scoring.py). No AI calls, no network.

    python -m pytest tests -q

Each test names a mistake the original scorer made (or could make) and checks the revised rule.
"""

import importlib.util
import sys
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from scoring import (FieldRule, KeyFact, check_unit, classify, evidence_check, evidence_supports,  # noqa: E402
                     numbers, parse_rule, rules_match, v3_final_outcome)

RULES = {r["field_id"]: FieldRule.from_row(r)
         for r in pd.read_csv(ROOT / "config" / "scoring_rules.csv", dtype=str, keep_default_na=False).to_dict("records")}
D = Decimal


def stated(field_id, *forms, derived=()):
    return KeyFact(field_id, "stated", [(D(v), u) for v, u in forms], derived=[(D(v), u) for v, u in derived])


def legacy():
    """The original scorer, loaded from scripts/legacy/, to show what it used to accept."""
    spec = importlib.util.spec_from_file_location("legacy", ROOT / "scripts" / "legacy" / "04_evaluate_original.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


FILING = {D("58335"), D("1"), D("-1"), D("9.40"), D("0.25"), D("4750000.00"), D("1.00"), D("10.15"), D("2.00")}


# ---- 1. counts are exact whole numbers ---------------------------------------------------------

def test_count_583_35_does_not_match_58335():
    key = stated("num_receivables", ("58335", "count"))
    assert classify("583.35", "count", key, RULES["num_receivables"], FILING) != "correct"
    assert classify("58,335", "count", key, RULES["num_receivables"], FILING) == "correct"


def test_legacy_scorer_accepted_583_35_for_58335():
    old = legacy()
    row = pd.Series({"value": "58335", "unit": "count", "field_id": "num_receivables", "source_quote": "", "pool": ""})
    assert old.matches("583.35", row)          # the bug the revised rule fixes


# ---- 2. signs are kept --------------------------------------------------------------------------

def test_minus_one_does_not_match_one():
    assert numbers("−1") == [D("-1")] and numbers("-1") == [D("-1")]
    assert numbers("2025-1") == [D("2025"), D("1")]          # a hyphen inside a name is not a sign
    key = stated("wa_original_term", ("1", "months"))
    assert classify("−1", "months", key, RULES["wa_original_term"], FILING) != "correct"
    assert classify("1", "months", key, RULES["wa_original_term"], FILING) == "correct"


def test_legacy_scorer_dropped_the_sign():
    old = legacy()
    row = pd.Series({"value": "1", "unit": "months", "field_id": "wa_original_term", "source_quote": "", "pool": ""})
    assert old.matches("−1", row)


# ---- 3. formulas: operator and components, not just shared numbers ------------------------------

ADD = "10.15% of current pool + 2.00% of cut-off pool"
SUB = "10.15% of current pool − 2.00% of cut-off pool"


def test_subtraction_formula_does_not_match_addition_formula():
    assert parse_rule(ADD).op == "sum" and parse_rule(SUB).op == "diff"
    key = KeyFact("target_oc_pct", "rule", [], ADD)
    assert classify(SUB, "formula", key, RULES["target_oc_pct"], FILING) == "wrong_rule"
    model_words = ("the sum of (i) 10.15% of the pool balance as of the last day of the related collection period "
                   "and (ii) 2.00% of the pool balance as of the cut-off date")
    assert classify(model_words, "formula", key, RULES["target_oc_pct"], FILING) == "correct_rule"


def test_legacy_scorer_matched_subtraction_to_addition():
    old = legacy()
    row = pd.Series({"value": ADD, "unit": "formula", "field_id": "target_oc_pct", "source_quote": "", "pool": ""})
    assert old.matches(SUB, row)


def test_formula_bases_must_match():
    swapped = "10.15% of cut-off pool + 2.00% of current pool"
    assert not rules_match(parse_rule(swapped), parse_rule(ADD))
    assert rules_match(parse_rule("greater of 12.00% of current pool and 1.50% of cutoff pool"),
                       parse_rule("the greater of (i) 1.50% of the Pool Balance as of the cutoff date and "
                                  "(ii) 12.00% of the Pool Balance as of the end of the related collection period"))


# ---- 4. decimal-to-percent only where the representation supports it ----------------------------

def test_fraction_to_percent_only_for_percent_fields():
    apr = stated("wa_apr", ("9.40", "percent"))
    assert classify("0.094", "percent", apr, RULES["wa_apr"], FILING) == "correct"
    assert classify("0.094%", "percent", apr, RULES["wa_apr"], FILING) != "correct"    # says %, so it is 0.094%
    term = stated("wa_original_term", ("9.40", "months"))
    assert classify("0.094", "months", term, RULES["wa_original_term"], FILING) != "correct"


# ---- 5. Toyota 2025-A: closing deposit, payment-date rule, derived amount ------------------------

TOYOTA_RULE = ("the lesser of (a) the amount deposited into the reserve account on the closing date and "
               "(b) the aggregate outstanding principal amount of the notes")


def toyota_required():
    # the rule, plus the printed amount it is defined by (floors and caps rule); the percentage is derived
    return KeyFact("reserve_required", "rule", [(D("4750000.00"), "usd")], TOYOTA_RULE,
                   derived=[(D("0.25"), "percent")], closing_deposit_usd=D("4750000.00"))


def test_toyota_closing_deposit_is_a_stated_value_in_either_stated_form():
    key = stated("reserve_initial", ("4750000.00", "usd"), ("0.25", "percent"))
    assert classify("4750000.00", "USD", key, RULES["reserve_initial"], FILING) == "correct"
    assert classify("0.25", "percent", key, RULES["reserve_initial"], FILING) == "correct"


def test_toyota_payment_date_rule_printed_amount_and_derived_percent_are_told_apart():
    key = toyota_required()
    model_rule = ("lesser of (a) the amount deposited into the reserve account on the closing date and (b) the "
                  "aggregate outstanding principal amount of the notes after giving effect to all payments")
    assert classify(model_rule, "formula", key, RULES["reserve_required"], FILING) == "correct_rule"
    assert classify("4750000.00", "USD", key, RULES["reserve_required"], FILING) == "correct"
    assert classify("0.25", "percent", key, RULES["reserve_required"], FILING) == "correct_derived"
    wrong_op = model_rule.replace("lesser", "greater")
    assert classify(wrong_op, "formula", key, RULES["reserve_required"], FILING) == "wrong_rule"


def test_before_and_after_payment_timing_are_told_apart():
    # BMW 2025-A: the payment adjustment belongs to the note balance, the first operand
    bmw = ("the lesser of (a) the aggregate outstanding principal amount of the notes after giving effect to all "
           "payments of principal on that payment date and (b) the amount deposited into the reserve account on the "
           "closing date")
    key = KeyFact("reserve_required", "rule", [], bmw)
    before = bmw.replace("after giving effect to", "before giving effect to")
    assert classify(bmw, "formula", key, RULES["reserve_required"], FILING) == "correct_rule"
    assert classify(before, "formula", key, RULES["reserve_required"], FILING) == "wrong_rule"
    prior = bmw.replace("after giving effect to all payments of principal", "prior to any payments of principal")
    assert classify(prior, "formula", key, RULES["reserve_required"], FILING) == "wrong_rule"
    # Toyota: the same rule with the operands in the other order still matches
    toyota_order = ("lesser of (a) the amount deposited into the reserve account on the closing date and (b) the "
                    "aggregate outstanding principal amount of the notes after giving effect to all payments of "
                    "principal on that payment date")
    assert classify(toyota_order, "formula", key, RULES["reserve_required"], FILING) == "correct_rule"
    # tightened 2026-12-09: the key states the timing, so an answer that leaves it out is not the same rule
    no_timing = ("the lesser of (a) the aggregate outstanding principal amount of the notes and (b) the amount "
                 "deposited into the reserve account on the closing date")
    assert classify(no_timing, "formula", key, RULES["reserve_required"], FILING) == "wrong_rule"


def test_reserve_in_other_unit_needs_the_filing_to_state_it():
    only_pct = stated("reserve_initial", ("1.00", "percent"))          # filing states only 1.00%
    assert classify("22487571.11", "USD", only_pct, RULES["reserve_initial"], FILING | {D("22487571.11")}) == "wrong_value"
    both = stated("reserve_initial", ("1.00", "percent"), ("22487571.11", "usd"))
    assert classify("22487571.11", "USD", both, RULES["reserve_initial"], FILING) == "correct"
    derived = stated("reserve_initial", ("3787881.14", "usd"), derived=[("0.25", "percent")])
    assert classify("0.25", "percent", derived, RULES["reserve_initial"], FILING) == "correct_derived"


def test_dollar_tolerance_is_one_dollar_not_two_percent():
    key = stated("reserve_initial", ("3983502.75", "usd"))
    assert classify("3983502", "USD", key, RULES["reserve_initial"], FILING) == "correct"
    assert classify("3900000", "USD", key, RULES["reserve_initial"], FILING | {D("3900000")}) == "wrong_value"


# ---- 6. explicit zero, absent disclosure, model miss, verifier rejection ------------------------

def test_explicit_zero_absent_miss_and_withheld():
    zero = stated("initial_oc_pct", ("0.00", "percent"))
    absent = KeyFact("initial_oc_pct", "not_disclosed", [])
    r = RULES["initial_oc_pct"]
    assert classify("0", "percent", zero, r, FILING) == "correct"
    assert classify("NOT_FOUND", "", zero, r, FILING) == "missed"
    assert classify("NOT_FOUND", "", absent, r, FILING) == "correct_not_found"
    assert classify("1.00", "percent", absent, r, FILING) == "value_for_absent_field"
    assert classify("7.77", "percent", absent, r, FILING) == "hallucination"
    assert v3_final_outcome("missed", "NOT_FOUND", "0.00", "UNSUPPORTED") == "withheld"
    assert v3_final_outcome("missed", "NOT_FOUND", "NOT_FOUND", "NOT_FOUND") == "missed"


def test_derivable_only_fact_accepts_not_found_and_the_derived_value():
    key = KeyFact("initial_oc_pct", "derivable_only", [], derived=[(D("0.00"), "percent")])
    assert not key.exists
    assert classify("NOT_FOUND", "", key, RULES["initial_oc_pct"], FILING) == "correct_not_found"
    assert classify("0.00", "percent", key, RULES["initial_oc_pct"], FILING) == "correct_derived"


# ---- 7. evidence must name the field and the date ------------------------------------------------

def test_quote_must_belong_to_the_field_and_date():
    r = RULES["reserve_required"]
    closing = "On the closing date, the depositor will cause to be deposited at least $4,750,000.00 into the reserve account"
    payment = "The specified reserve account balance is, on any payment date, $3,255,209.92"
    assert not evidence_supports(closing, "4750000.00", r)       # closing deposit is not the payment-date requirement
    assert evidence_supports(payment, "3255209.92", r)
    assert not evidence_supports("Percent of Aggregate Principal Balance | 9.83% | 90.17%", "9.83", RULES["pct_new_vehicles"])


# ---- 8. one row per deal, field and version ------------------------------------------------------

def test_validation_reports_missing_and_duplicate_rows():
    spec = importlib.util.spec_from_file_location("evaluate", ROOT / "scripts" / "04_evaluate.py")
    ev = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ev)
    deals = pd.DataFrame({"deal_id": ["A"], "split": ["holdout"], "credit_tier": ["prime"]})
    rows = [{"deal_id": "A", "field_id": "f1", "version": v} for v in ["V1", "V2", "V3"]]
    ext = pd.DataFrame(rows + [rows[0]])                       # V1 duplicated, f2 missing everywhere
    lines, ok = ev.validate(ext, deals, ["f1", "f2"])
    assert not ok
    assert "Duplicate rows: 2" in lines and "Missing rows: 3" in lines


# ---- 9. the offline walkthrough still produces its expected output -----------------------------

def test_offline_walkthrough_matches_expected_output():
    import subprocess
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "demo_walkthrough.py")], capture_output=True,
                         text=True, check=True).stdout
    assert out == (ROOT / "examples" / "toyota_2025a" / "expected_output.txt").read_text(encoding="utf-8")


# ==== tightened 2026-12-09 ======================================================================
# Each test below plants a mistake the 2026-12-07 scorer accepted (scripts/legacy/scoring_revised.py)
# and checks that the current scorer rejects it.

def revised():
    spec = importlib.util.spec_from_file_location("scoring_revised", ROOT / "scripts" / "legacy" / "scoring_revised.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["scoring_revised"] = mod
    spec.loader.exec_module(mod)
    return mod


APR = stated("wa_apr", ("7.82", "percent"))
POOL = stated("initial_pool_balance", ("1515152457.31", "usd"))
NUMS = FILING | {D("7.82"), D("15.64"), D("1515152457.31")}


# ---- A. units ----------------------------------------------------------------------------------

def test_a_percentage_labelled_usd_is_a_wrong_unit():
    r = RULES["wa_apr"]
    assert revised().classify("7.82", "USD", APR, r, NUMS) == "correct"      # the old loophole
    assert classify("7.82", "USD", APR, r, NUMS) == "wrong_unit"
    assert classify("7.82", "percent", APR, r, NUMS) == "correct"
    assert classify("7.82%", "", APR, r, NUMS) == "correct"                  # no label: the field has one unit


def test_label_and_symbol_must_agree():
    assert check_unit("1.00%", "USD", RULES["reserve_initial"])[1] != ""
    assert check_unit("$7.82", "percent", RULES["wa_apr"])[1] != ""
    assert classify("$7.82", "percent", APR, RULES["wa_apr"], NUMS) == "wrong_unit"
    assert classify("1515152457.31%", "USD", POOL, RULES["initial_pool_balance"], NUMS) == "wrong_unit"


def test_unknown_label_and_unlabelled_reserve_are_rejected():
    assert classify("7.82", "bps", APR, RULES["wa_apr"], NUMS) == "wrong_unit"
    res = stated("reserve_initial", ("1.00", "percent"))
    assert revised().classify("1.00", "", res, RULES["reserve_initial"], NUMS) == "correct"
    assert classify("1.00", "", res, RULES["reserve_initial"], NUMS) == "wrong_unit"   # $ or %? it must say


def test_an_invented_number_is_still_a_hallucination_whatever_its_unit():
    assert classify("6.66", "USD", APR, RULES["wa_apr"], NUMS) == "hallucination"


# ---- B. one typed value --------------------------------------------------------------------------

def test_first_number_of_several_gets_no_credit():
    r = RULES["wa_apr"]
    for ans in ["7.82% or 15.64%", "7.82 to 15.64", "between 7.82% and 15.64%"]:
        assert revised().classify(ans, "percent", APR, r, NUMS) == "correct"   # the old loophole
        assert classify(ans, "percent", APR, r, NUMS) == "not_single_value"
    assert classify("approximately 7.82%", "percent", APR, r, NUMS) == "correct"   # words are fine, one number
    assert classify("see the table", "percent", APR, r, NUMS) == "not_single_value"


# ---- C. formulas: every operator, every operand, timing -------------------------------------------

def test_every_operator_counts_not_just_the_first():
    key = "greater of 12.00% of current pool and 1.50% of cutoff pool"
    extra = ("the greater of 12.00% of the pool balance as of the end of the collection period and 1.50% of the "
             "pool balance as of the cutoff date, but not more than the note balance")
    assert parse_rule(extra).ops == {"max", "cap"}
    assert not rules_match(parse_rule(extra), parse_rule(key))


def test_a_dollar_operand_must_match():
    key = "the greater of 1.00% of the current pool balance and $5,000,000"
    assert rules_match(parse_rule("greater of $5,000,000 and 1.00% of the pool as of the end of the collection period"),
                       parse_rule(key))
    assert not rules_match(parse_rule("greater of $3,000,000 and 1.00% of the current pool balance"), parse_rule(key))
    assert not rules_match(parse_rule("1.00% of the current pool balance"), parse_rule(key))


def test_what_a_percentage_is_of_must_match():
    key = "not less than 0.25% of the adjusted pool balance as of the cutoff date"
    assert rules_match(parse_rule(key), parse_rule(key))
    assert not rules_match(parse_rule("not less than 0.25% of the outstanding notes as of the cutoff date"),
                           parse_rule(key))


def test_a_cap_is_not_a_floor():
    key = KeyFact("reserve_required", "rule", [(D("3013911.21"), "usd")],
                  "an amount not less than the Reserve Account Initial Deposit", closing_deposit_usd=D("3013911.21"))
    assert classify("an amount not more than the Reserve Account Initial Deposit", "formula", key,
                    RULES["reserve_required"], FILING) == "wrong_rule"


# ---- D. evidence is checked on its own ----------------------------------------------------------

def test_evidence_check_says_what_is_wrong_and_never_changes_the_grade():
    r = RULES["reserve_required"]
    assert evidence_check("", "1.00", r) == "no_quote"
    assert evidence_check("the reserve account on each payment date, 2.00%", "1.00", r) == "value_not_in_quote"
    assert evidence_check("on each payment date, 1.00%", "1.00", r) == "field_not_named"
    assert evidence_check("the reserve account will be 1.00%", "1.00", r) == "date_not_named"
    assert evidence_check("on each payment date the reserve account will be 1.00%", "1.00", r) == "supports"
    # classify() has no quote argument: a weak quote cannot turn a right value wrong or a wrong one right
    import inspect
    assert "quote" not in inspect.signature(classify).parameters
