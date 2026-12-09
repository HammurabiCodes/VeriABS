"""
Scoring rules for VeriABS (revised 2026-12-07, tightened 2026-12-09). Pure functions, no file
writing, so they can be tested. The 2026-12-07 version, which produced the submitted results in
output/revised/, is frozen at scripts/legacy/scoring_revised.py.

What the 2026-12-09 tightening changed, and why (scripts/07_compare_strict.py counts the effect)
--------------------------------------------------------------------------------------------------
A. The answer's UNIT is checked. The model returns a value and a unit label. Before, the label was
   ignored for every field except the reserves, so "7.82" labelled USD passed as an APR. Now the
   label and any symbol in the value ($, %) must agree with each other and with the field's unit
   (config/scoring_rules.csv, column kind). A mismatch is its own outcome, wrong_unit.
B. A scalar field needs ONE typed value. Before, the scorer compared only the FIRST number in the
   answer, so "9.40% or 12.00%" got credit for 9.40. Now an answer with zero or several numbers is
   not_single_value, unless it is a formula (unit "formula" or written as one), which goes to C.
C. Formulas are checked more closely: EVERY operator in the answer (sum, greater of, lesser of,
   minus, floor, cap), every operand (each percentage, what it is a percentage of and as of when, each
   dollar amount, the note balance and the closing deposit) and the timing of the note balance
   (before or after that date's payments). Before, only the first operator found was compared, a
   dollar amount other than the closing deposit was ignored, and a missing timing was let through.
   A formula given where the filing states a number earns credit only if it reduces to that number:
   exactly one number, equal to the stated value, and no operator other than a floor ("at least").
D. Evidence is checked apart from the value. evidence_check() looks at a quote and says what is
   wrong with it; classify() never sees the quote, so a weak quote cannot change a value's grade.

What the 2026-12-07 revision changed from the original scorer (scripts/legacy/04_evaluate_original.py)

------------------------------------------------------------------------------------------------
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


# What a unit label can say. Anything else ("bps", "x", "EUR") is an unknown unit and never matches.
_UNIT_WORDS = {
    "usd": "usd", "$": "usd", "dollar": "usd", "dollars": "usd",
    "percent": "percent", "%": "percent", "pct": "percent", "percentage": "percent",
    "count": "count", "number": "count", "receivables": "count", "contracts": "count",
    "score": "score", "fico": "score", "points": "score",
    "months": "months", "month": "months",
    "formula": "formula", "rule": "formula",
}


def declared_unit(pred: str, pred_unit: str) -> tuple[str | None, str]:
    """The unit an answer claims, from its label and any symbol in the value.

    Returns (unit, problem). unit is usd, percent, count, score, months, formula, or None when the
    answer gives neither a label nor a symbol. problem is "" or says why the unit cannot be trusted:
    an unknown label, or a label that contradicts a symbol ("1.00%" labelled USD)."""
    label = str(pred_unit).strip().lower()
    if label in ("", "not_found", "nan", "none"):
        lab = None
    else:
        lab = _UNIT_WORDS.get(label)
        if lab is None:
            return None, f"unknown unit label '{pred_unit}'"
    text = str(pred)
    syms = {u for ch, u in (("$", "usd"), ("%", "percent")) if ch in text}
    if lab == "formula":
        return "formula", ""                        # a formula may mix $ and % operands
    if len(syms) > 1:
        return None, "value has both $ and %"
    sym = next(iter(syms), None)
    if lab and sym and lab != sym:
        return None, f"label {lab} but the value is written in {sym}"
    return lab or sym, ""


def allowed_units(rule: FieldRule) -> set[str]:
    return {"usd", "percent"} if rule.kind == "percent_or_usd" else {rule.kind}


def check_unit(pred: str, pred_unit: str, rule: FieldRule) -> tuple[str | None, str]:
    """(unit to score in, problem). A missing label is filled in only where the field has one unit."""
    unit, problem = declared_unit(pred, pred_unit)
    if problem:
        return None, problem
    if unit is None:
        if rule.kind == "percent_or_usd":
            return None, "no unit: a reserve can be $ or %, so the answer must say which"
        return rule.kind, ""
    if unit == "formula" or unit in allowed_units(rule):
        return unit, ""
    return None, f"{unit} is not a unit of {rule.field_id} ({rule.kind})"


def answer_unit(pred: str, pred_unit: str, rule: FieldRule) -> str | None:
    """Unit of the number(s) in an answer: the checked unit, or for a formula the symbol it uses."""
    unit, problem = check_unit(pred, pred_unit, rule)
    if problem:
        return None
    if unit != "formula":
        return unit
    if rule.kind != "percent_or_usd":
        return rule.kind
    syms = {u for ch, u in (("$", "usd"), ("%", "percent")) if ch in str(pred)}
    return next(iter(syms)) if len(syms) == 1 else None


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
    op: str                       # the first operator found: sum, max, min, diff, floor, cap (kept for reading)
    components: tuple             # ("pct", Decimal, basis, of_what), ("usd", Decimal), ("ref", name, timing)
    ops: frozenset = frozenset()  # EVERY operator in the text: "lesser of ... at least ..." is {min, floor}


_OPS = [
    ("max", r"\bgreater of\b|\bhigher of\b|\bmaximum of\b|\blarger of\b"),
    ("min", r"\blesser of\b|\blower of\b|\bminimum of\b|\bsmaller of\b"),
    ("diff", r"\bminus\b|\bless\b(?! than)|\s[-−–]\s|\bsubtract"),
    ("sum", r"\bsum of\b|\bplus\b|\+|\btotal of\b"),
    ("floor", r"\bnot less than\b|\bat least\b|\bno less than\b|\bor more\b"),
    ("cap", r"\bnot more than\b|\bno more than\b|\bnot (?:to )?exceed\b|\bat most\b|\bcapped at\b"),
]
_CURRENT = r"collection period|current|end of the|last day of|as of each|then[- ]outstanding"
_CUTOFF = r"cut-?off|initial|closing date|original"
_AFTER = r"after giving effect|after (?:all |the )?(?:payments?|distributions?)|after .{0,40}payments? of principal"
_BEFORE = r"before giving effect|prior to giving effect|before (?:all |the |any )?(?:payments?|distributions?)|prior to (?:all |the |any )?(?:payments?|distributions?)"
_BASE_LESS = r"\bless (?:the )?(?:ysoc|yield supplement overcollateralization) amount"
_NOTES = r"outstanding principal (?:amount|balance) of the notes|note balance|principal amount of the notes"


def _timing(segment: str) -> str:
    """Whether a note balance is measured before or after that payment date's principal payments."""
    if re.search(_BEFORE, segment):
        return "before_payment"
    if re.search(_AFTER, segment):
        return "after_payment"
    return "unspecified"


def _basis(segment: str) -> str:
    """As of when a percentage is measured: the current pool or the pool at the cut-off date."""
    s = segment.lower()
    if re.search(_CURRENT, s):
        return "current_pool"
    if re.search(_CUTOFF, s):
        return "cutoff_pool"
    return "unspecified"


def _of_what(segment: str) -> str:
    """What a percentage is a percentage OF: the notes, the adjusted pool, or the pool."""
    s = segment.lower()[:120]
    if re.search(r"\bnotes?\b", s) and not re.search(r"receivable|pool|contract|loan", s.split("note")[0]):
        return "notes"
    if re.search(r"adjusted pool|less the ysoc|yield supplement", s):
        return "adjusted_pool"
    if re.search(r"pool|receivable|contract|loan|principal balance", s):
        return "pool"
    return "unspecified"


def parse_rule(text: str, closing_deposit_usd: Decimal | None = None) -> Rule | None:
    """Read a formula written in words into (operators, operands). None if it is not a formula."""
    t = " " + str(text).lower() + " "
    # "the pool balance less the YSOC Amount" names the adjusted pool (what a percentage is OF); it is
    # not a subtraction from the result, so it is not read as an operator (see _of_what)
    t_ops = re.sub(_BASE_LESS, " ", t)
    ops = frozenset(name for name, rx in _OPS if re.search(rx, t_ops))
    op = next((name for name, rx in _OPS if re.search(rx, t_ops)), None)
    if op is None:
        return None
    comps = []
    # percentages: the number, as of when, and of what
    pct = list(re.finditer(r"([-−]?\d+(?:\.\d+)?)\s?%", t))
    for i, m in enumerate(pct):
        end = pct[i + 1].start() if i + 1 < len(pct) else len(t)
        seg = t[m.end():end][:160]
        comps.append(("pct", Decimal(m.group(1).replace("−", "-")), _basis(seg), _of_what(seg)))
    # the closing deposit, by name or by its printed dollar amount; any other dollar amount is an operand too
    deposit = bool(re.search(r"deposited into the reserve|initial deposit|amount deposited|reserve account initial", t))
    no_pct = re.sub(r"\d+(?:\.\d+)?\s?%", " ", t)
    for m in re.finditer(r"(\$)?\s?(\d[\d,]*(?:\.\d+)?)", no_pct):
        n = numbers(m.group(2))
        if not n:
            continue
        n = n[0]
        if closing_deposit_usd is not None and abs(n - closing_deposit_usd) <= USD_TOLERANCE:
            deposit = True                            # "lesser of (a) $4,487,179.49 and (b) ..."
        elif m.group(1) or n >= 10000:                # a dollar amount; small bare numbers are clause labels or years
            comps.append(("usd", n, "", ""))
    if deposit:
        comps.append(("ref", "closing_deposit", "", ""))
    notes = re.search(_NOTES, t)
    if notes:                                         # timing is read from the words after the note balance
        comps.append(("ref", "notes_balance", _timing(t[notes.end():notes.end() + 120].split(" and (")[0]), ""))
    if not comps:
        return None
    if op != "diff":                                  # order does not matter for sum/max/min/floor
        comps = sorted(comps, key=lambda c: tuple(str(x) for x in c))
    return Rule(op, tuple(comps), ops)


def _same_detail(answer: str, key: str) -> bool:
    """A detail the key states (basis, of what, timing) must be stated the same way in the answer.
    Where the key itself leaves it unspecified, the answer is not held to it."""
    return key == "unspecified" or answer == key


def rules_match(pred: Rule | None, key: Rule | None) -> bool:
    """Same operators, and the operands pair up one to one with the same value and details."""
    if pred is None or key is None or pred.ops != key.ops or len(pred.components) != len(key.components):
        return False
    for a, b in zip(pred.components, key.components):
        if a[0] != b[0]:
            return False
        if a[0] == "ref" and (a[1] != b[1] or not _same_detail(a[2] or "unspecified", b[2] or "unspecified")):
            return False                              # e.g. note balance before vs after that date's payments
        if a[0] == "pct" and (abs(a[1] - b[1]) > PCT_TOLERANCE or not _same_detail(a[2], b[2])
                              or not _same_detail(a[3], b[3])):
            return False
        if a[0] == "usd" and abs(a[1] - b[1]) > USD_TOLERANCE:
            return False
    return True


def looks_like_rule(pred: str, pred_unit: str) -> bool:
    if str(pred_unit).strip().lower() in ("formula", "rule"):
        return True
    return bool(re.search(r"[a-z]{4,}", str(pred).lower())) and parse_rule(pred) is not None


def reduces_to_one_value(pred: str) -> bool:
    """A formula that is really one number: exactly one number and no operator except a floor
    ("at least $3,526,448.55", "not less than 0.25% of the adjusted pool"). "lesser of 0.25% of the
    pool and the notes" does not: on later dates it is a different amount."""
    r = parse_rule(pred)
    return len(numbers(pred)) == 1 and (r is None or r.ops <= {"floor"})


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
    """One outcome per answer, from the value and its unit only (never the quote: see evidence_check).
    See the module docstring and README, Scoring."""
    if is_not_found(pred):
        return "missed" if key.exists else "correct_not_found"
    nums = numbers(pred)
    is_rule = looks_like_rule(pred, pred_unit)

    # A) the unit must be one this field can have, and the label must agree with the value's symbol
    _, unit_problem = check_unit(pred, pred_unit, rule)
    # B) a scalar answer must be exactly one number ("9.40% or 12.00%" is not an answer)
    if unit_problem or (not is_rule and len(nums) != 1):
        if nums and not in_filing(pred, filing_numbers, rule):
            return "hallucination"                    # an invented number is the worse error; report that
        return "wrong_unit" if unit_problem else "not_single_value"

    unit = answer_unit(pred, pred_unit, rule)

    def hits(forms):
        # compare only with forms in the answer's own unit ($ with $, % with %), using the ONE number
        return len(nums) == 1 and unit is not None and any(
            same_number(nums[0], k, unit, rule, pred) for k, u in forms if u == unit)

    # 1) the value the filing states, in any form the filing states it for this field and date.
    #    A formula counts only if it reduces to that one number (a floor such as "at least $X").
    #    For a floor or cap ("not less than the initial deposit"), the amount it is defined by counts
    #    too when the filing prints it (key_evidence.csv stated_forms), so every floor is scored alike.
    if key.value_type in ("stated", "rule") and (not is_rule or reduces_to_one_value(pred)) and hits(key.stated):
        return "correct"
    # 2) the disclosed rule: same operators, operands and timing (C)
    if key.value_type == "rule" and is_rule:
        if rules_match(parse_rule(pred, key.closing_deposit_usd), parse_rule(key.rule_text, key.closing_deposit_usd)):
            return "correct_rule"
    # 3) an amount derived from stated inputs (e.g. the reserve rule worked out on the first payment date)
    if not is_rule and hits(key.derived):
        return "correct_derived"
    if not key.exists:
        return "value_for_absent_field" if in_filing(pred, filing_numbers, rule) or is_rule else "hallucination"
    if is_rule:
        return "formula_not_value" if key.value_type != "rule" else "wrong_rule"
    return "wrong_value" if in_filing(pred, filing_numbers, rule) else "hallucination"


def v3_final_outcome(final_outcome: str, final_value: str, candidate_value: str, verification_status: str) -> str:
    """V3's final answer is NOT_FOUND because the verifier rejected a real candidate: that is a
    verifier rejection ("withheld"), not a model miss, and is counted separately."""
    if is_not_found(final_value) and not is_not_found(candidate_value) and verification_status == "UNSUPPORTED":
        return "withheld"
    return final_outcome


# ---------- evidence: does a quote support this field and date? (D: kept apart from the value) ---

def evidence_check(quote: str, pred: str, rule: FieldRule) -> str:
    """A transparent, rule-based check of a quote (not the model's own judgment). Returns
    "supports" or the first thing wrong: no_quote, value_not_in_quote, field_not_named,
    date_not_named. It is reported next to the value's grade and never changes it. A heuristic,
    reported as such: it can miss a table header that sits outside the quoted row."""
    q = str(quote).lower()
    if not q.strip():
        return "no_quote"
    qn = set(numbers(q))
    pn = numbers(pred)
    if pn and not all(n in qn or (rule.decimal_to_percent and n * 100 in qn) for n in pn):
        return "value_not_in_quote"
    if rule.evidence_terms and not any(t in q for t in rule.evidence_terms):
        return "field_not_named"
    if rule.date_terms and not any(t in q for t in rule.date_terms):
        return "date_not_named"
    return "supports"


def evidence_supports(quote: str, pred: str, rule: FieldRule) -> bool:
    return evidence_check(quote, pred, rule) == "supports"
