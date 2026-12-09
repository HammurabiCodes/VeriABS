"""
FROZEN COPY of the revised scorer (2026-12-07), kept unchanged so the submitted results in
output/revised/ can always be reproduced. The current scorer is scripts/scoring.py (tightened
2026-12-09); scripts/07_compare_strict.py compares the two.

Scoring rules for VeriABS (revised 2026-12-07). Pure functions, no file writing, so they can be tested.

What changed from the original scorer (scripts/legacy/04_evaluate_original.py), and why
--------------------------------------------------------------------------------------
1. Units and tolerances are set per field (config/scoring_rules.csv) instead of one loose rule
   for everything. The old rule also accepted "value x 100" for every field, so 583.35 matched a
   count of 58,335. Now a count must be a whole number and exactly equal, and a decimal is turned
   into a percentage only for percent fields, only when it is a bare fraction (at or below 1, no %).
2. Signs are kept. The old number reader dropped the minus sign, so -1 matched 1.
3. Formulas are compared by their operator (sum, greater of, lesser of, difference, floor) and their
   components (each percentage and what it is a percentage of). The old rule only checked that the
   key's numbers appeared, so "10.15% - 2.00%" matched "10.15% + 2.00%".
4. A reserve value in the other unit ($ vs %) counts only if the filing itself states that form for
   the same deposit and date (data/ground_truth/key_evidence.csv). A conversion through a pool
   balance is a DERIVED value and is reported as such. The old rule converted through the
   unadjusted pool balance with 2% slack, even when the filing's percentage was of the ADJUSTED pool.
5. Every key fact has a type: a stated value, a disclosed rule, a value that is only derivable, or
   not disclosed. Explicit zeros are stated values like any other.
6. "Hallucination" now means: a number in the answer that appears nowhere in the filing (exact
   match after formatting, sign kept). A real number used for a field the filing does not state is
   its own outcome (value_for_absent_field), and so is an answer V3's verifier withheld.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

NOT_FOUND_WORDS = {"NOT_FOUND", "", "NAN", "NONE", "N/A", "NULL"}

# ---------- reading numbers -------------------------------------------------------------------

# A sign counts only when it starts the number ("-1", "−1", "-$5"); the hyphen in "2025-1" does not.
_NUM = re.compile(r"(?<![\w.])([-−–])?\s?\$?\s?(\d+(?:\.\d+)?)")


def numbers(text: str) -> list[Decimal]:
    """All numbers in a string, sign kept: '$1,515,152,457.31' -> [1515152457.31]; '−1' -> [-1]."""
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", str(text))  # 1,515,152 -> 1515152 (only thousands commas)
    out = []
    for sign, digits in _NUM.findall(t):
        try:
            d = Decimal(digits)
        except InvalidOperation:
            continue
        out.append(-d if sign else d)
    return out


def is_not_found(value: str) -> bool:
    return str(value).strip().upper() in NOT_FOUND_WORDS


# ---------- field rules -----------------------------------------------------------------------

@dataclass
class FieldRule:
    field_id: str
    kind: str                 # usd, count, score, percent, months, percent_or_usd
    abs_tolerance: Decimal
    integer_exact: bool
    decimal_to_percent: bool
    evidence_terms: list[str] = field(default_factory=list)
    date_terms: list[str] = field(default_factory=list)

    @classmethod
    def from_row(cls, r: dict) -> "FieldRule":
        split = lambda s: [x.strip().lower() for x in str(s or "").split("|") if x.strip()]
        return cls(r["field_id"], r["kind"], Decimal(str(r["abs_tolerance"])), r["integer_exact"] == "yes",
                   r["decimal_to_percent"] == "yes", split(r.get("evidence_terms")), split(r.get("date_terms")))


USD_TOLERANCE = Decimal("1.00")
PCT_TOLERANCE = Decimal("0.005")


def answer_unit(pred: str, pred_unit: str, rule: FieldRule) -> str:
    """Which unit an answer is in: 'usd' or 'percent' for reserve fields, else the field's own kind."""
    if rule.kind != "percent_or_usd":
        return rule.kind
    u = str(pred_unit).strip().lower()
    if "$" in str(pred) or u in ("usd", "dollars", "$"):
        return "usd"
    if "%" in str(pred) or u in ("percent", "%", "pct"):
        return "percent"
    nums = numbers(pred)
    return "usd" if nums and abs(nums[0]) > 100 else "percent"


def same_number(p: Decimal, k: Decimal, unit: str, rule: FieldRule, pred_text: str = "") -> bool:
    """Is answer number p the key number k, under this field's unit and tolerance?"""
    if rule.integer_exact:
        return p == p.to_integral_value() and p == k
    tol = {"usd": USD_TOLERANCE, "percent": PCT_TOLERANCE}.get(unit, rule.abs_tolerance) \
        if rule.kind == "percent_or_usd" else rule.abs_tolerance
    if abs(p - k) <= tol:
        return True
    # 0.094 for 9.40%: only a bare fraction (no % sign, at or below 1) in a percent field
    if rule.decimal_to_percent and unit == "percent" and "%" not in pred_text and abs(p) <= 1 and p != 0:
        return abs(p * 100 - k) <= tol
    return False


# ---------- formulas (rules) ------------------------------------------------------------------

@dataclass(frozen=True)
class Rule:
    op: str                       # sum, max, min, diff, floor
    components: tuple             # ("pct", Decimal, basis) or ("ref", name, timing)


_OPS = [
    ("max", r"\bgreater of\b|\bhigher of\b|\bmaximum of\b|\blarger of\b"),
    ("min", r"\blesser of\b|\blower of\b|\bminimum of\b|\bsmaller of\b"),
    ("diff", r"\bminus\b|\bless\b(?! than)|\s[-−–]\s|\bsubtract"),
    ("sum", r"\bsum of\b|\bplus\b|\+|\btotal of\b"),
    ("floor", r"\bnot less than\b|\bat least\b|\bno less than\b"),
]
_CURRENT = r"collection period|current|end of the|last day of|as of each|then[- ]outstanding"
_CUTOFF = r"cut-?off|initial|closing date|original"
_AFTER = r"after giving effect|after (?:all |the )?(?:payments?|distributions?)|after .{0,40}payments? of principal"
_BEFORE = r"before giving effect|prior to giving effect|before (?:all |the |any )?(?:payments?|distributions?)|prior to (?:all |the |any )?(?:payments?|distributions?)"


def _timing(segment: str) -> str:
    """Whether a note balance is measured before or after that payment date's principal payments."""
    if re.search(_BEFORE, segment):
        return "before_payment"
    if re.search(_AFTER, segment):
        return "after_payment"
    return "unspecified"


def _basis(segment: str) -> str:
    s = segment.lower()
    if re.search(_CURRENT, s):
        return "current_pool"
    if re.search(_CUTOFF, s):
        return "cutoff_pool"
    return "unspecified"


def parse_rule(text: str, closing_deposit_usd: Decimal | None = None) -> Rule | None:
    """Read a formula written in words into (operator, components). None if it is not a formula."""
    t = " " + str(text).lower() + " "
    op = next((name for name, rx in _OPS if re.search(rx, t)), None)
    if op is None:
        return None
    comps = []
    pct = list(re.finditer(r"([-−]?\d+(?:\.\d+)?)\s?%", t))
    for i, m in enumerate(pct):
        end = pct[i + 1].start() if i + 1 < len(pct) else len(t)
        comps.append(("pct", Decimal(m.group(1).replace("−", "-")), _basis(t[m.end():end][:160])))
    if re.search(r"deposited into the reserve|initial deposit|amount deposited|reserve account initial", t):
        comps.append(("ref", "closing_deposit", ""))
    elif closing_deposit_usd is not None and any(abs(n - closing_deposit_usd) <= USD_TOLERANCE
                                                  for n in numbers(re.sub(r"\d+(?:\.\d+)?\s?%", "", t))):
        comps.append(("ref", "closing_deposit", ""))  # "lesser of (a) $4,487,179.49 and (b) ..."
    notes = re.search(r"outstanding principal (amount|balance) of the notes|note balance|principal amount of the notes", t)
    if notes:                                         # timing is read from the words after the note balance
        comps.append(("ref", "notes_balance", _timing(t[notes.end():notes.end() + 120].split(" and (")[0])))
    if not comps:
        return None
    if op != "diff":                                  # order does not matter for sum/max/min/floor
        comps = sorted(comps, key=lambda c: (c[0], str(c[1]), str(c[2]) if len(c) > 2 else ""))
    return Rule(op, tuple(comps))


def rules_match(pred: Rule | None, key: Rule | None) -> bool:
    if pred is None or key is None or pred.op != key.op or len(pred.components) != len(key.components):
        return False
    for a, b in zip(pred.components, key.components):
        if a[0] != b[0]:
            return False
        if a[0] == "ref" and a[1] != b[1]:
            return False
        if a[0] == "ref" and "unspecified" not in (a[2], b[2]) and a[2] != b[2]:
            return False                              # note balance before vs after that payment date's payments
        if a[0] == "pct" and (abs(a[1] - b[1]) > PCT_TOLERANCE or a[2] != b[2]):
            return False
    return True


def looks_like_rule(pred: str, pred_unit: str) -> bool:
    if str(pred_unit).strip().lower() == "formula":
        return True
    return bool(re.search(r"[a-z]{4,}", str(pred).lower())) and parse_rule(pred) is not None


# ---------- the key fact ----------------------------------------------------------------------

@dataclass
class KeyFact:
    field_id: str
    value_type: str                               # stated, rule, derivable_only, not_disclosed
    stated: list[tuple[Decimal, str]]             # every form the filing states: (number, unit)
    rule_text: str = ""
    derived: list[tuple[Decimal, str]] = field(default_factory=list)
    closing_deposit_usd: Decimal | None = None

    @property
    def exists(self) -> bool:
        """Is the field's value disclosed (as a number or as a rule)? Accuracy is computed over these."""
        return self.value_type in ("stated", "rule")


def parse_forms(text: str) -> list[tuple[Decimal, str]]:
    """'1.00 percent; 22487571.11 USD' -> [(1.00, 'percent'), (22487571.11, 'usd')]."""
    out = []
    for part in str(text or "").split(";"):
        n = numbers(part)
        if n:
            unit = part.strip().split()[-1].lower()
            out.append((n[0], {"usd": "usd", "percent": "percent"}.get(unit, unit)))
    return out


# ---------- classifying one answer ------------------------------------------------------------

CORRECT = {"correct", "correct_rule", "correct_derived", "correct_not_found"}


def in_filing(pred: str, filing_numbers: set[Decimal], rule: FieldRule) -> bool:
    """Do ALL numbers in the answer appear in the filing? (exact, sign kept; 9.4 equals 9.40)"""
    nums = numbers(pred)
    if not nums:
        return False
    for n in nums:
        ok = n in filing_numbers
        if not ok and rule.decimal_to_percent and "%" not in pred and abs(n) <= 1 and n != 0:
            ok = (n * 100) in filing_numbers
        if not ok:
            return False
    return True


def classify(pred: str, pred_unit: str, key: KeyFact, rule: FieldRule, filing_numbers: set[Decimal]) -> str:
    """One outcome per answer. See the module docstring and docs/scoring_rules.md."""
    if is_not_found(pred):
        return "missed" if key.exists else "correct_not_found"
    unit = answer_unit(pred, pred_unit, rule)
    nums = numbers(pred)
    def hits(forms):
        # reserve fields: compare only with forms in the answer's own unit ($ with $, % with %)
        return bool(nums) and any(same_number(nums[0], k, unit, rule, pred) for k, u in forms
                                  if rule.kind != "percent_or_usd" or u == unit)

    # 1) the value the filing states, in any form the filing states it for this field and date.
    #    For a floor or cap ("not less than the initial deposit"), the amount it is defined by counts
    #    too when the filing prints it (key_evidence.csv stated_forms), so every floor is scored alike.
    if key.value_type in ("stated", "rule") and hits(key.stated):
        return "correct"
    # 2) the disclosed rule: same operator and same components
    if key.value_type == "rule" and looks_like_rule(pred, pred_unit):
        if rules_match(parse_rule(pred, key.closing_deposit_usd), parse_rule(key.rule_text, key.closing_deposit_usd)):
            return "correct_rule"
    # 3) an amount derived from stated inputs (e.g. the reserve rule worked out on the first payment date)
    if hits(key.derived):
        return "correct_derived"
    if not key.exists:
        return "value_for_absent_field" if in_filing(pred, filing_numbers, rule) or looks_like_rule(pred, pred_unit) \
            else "hallucination"
    if looks_like_rule(pred, pred_unit):
        return "formula_not_value" if key.value_type != "rule" else "wrong_rule"
    return "wrong_value" if in_filing(pred, filing_numbers, rule) else "hallucination"


def v3_final_outcome(final_outcome: str, final_value: str, candidate_value: str, verification_status: str) -> str:
    """V3's final answer is NOT_FOUND because the verifier rejected a real candidate: that is a
    verifier rejection ("withheld"), not a model miss, and is counted separately."""
    if is_not_found(final_value) and not is_not_found(candidate_value) and verification_status == "UNSUPPORTED":
        return "withheld"
    return final_outcome


# ---------- evidence: does a quote support this field and date? -------------------------------

def evidence_supports(quote: str, pred: str, rule: FieldRule) -> bool:
    """A transparent, rule-based check of V3's quote (not the model's own judgment):
    the answer's numbers are in the quote, the quote names the field, and, where the field has a
    date (closing vs payment date), the quote names that date. A heuristic, reported as such."""
    q = str(quote).lower()
    if not q.strip():
        return False
    qn = set(numbers(q))
    pn = numbers(pred)
    if pn and not all(n in qn or (rule.decimal_to_percent and n * 100 in qn) for n in pn):
        return False
    if rule.evidence_terms and not any(t in q for t in rule.evidence_terms):
        return False
    if rule.date_terms and not any(t in q for t in rule.date_terms):
        return False
    return True
