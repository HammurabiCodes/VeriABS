"""
Step 6 - COMPARE the original benchmark (output/original/) with the revised scoring (output/revised/).

No AI calls. Writes output/revised/:
  comparison.csv   headline numbers per version, original vs revised, side by side
  changes.csv      every answer whose outcome changed, with the reason
  stats.csv        paired tests: original, revised strict (headline) and revised with derived credit

The paired tests (same method as the significance-test branch, applied to the revised outcomes):
  * McNemar's exact test: every field is answered by every version, so we compare versions on the
    SAME questions and only count disagreements (one version right, the other wrong). If two versions
    were equally good, those disagreements would split like coin flips.
  * Deal-level bootstrap: fields from one filing are not independent, so whole deals are resampled
    10,000 times to get a 95% interval for each accuracy difference. An interval containing 0 means
    the data are consistent with no difference.

    python scripts/06_compare.py
"""

from math import comb
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
ORIG, REV, GT = ROOT / "output" / "original", ROOT / "output" / "revised", ROOT / "data" / "ground_truth"
RIGHT_NEW = {"correct", "correct_rule", "correct_derived"}
SEED, N_BOOT = 2026, 10_000


def mcnemar_exact(a_only: int, b_only: int) -> float:
    n, k = a_only + b_only, min(a_only, b_only)
    return 1.0 if n == 0 else min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def paired(df: pd.DataFrame, right: set, label: str) -> list[dict]:
    """df: holdout rows where the filing discloses the value; one row per deal x field x version."""
    ok = df.assign(r=df.outcome.isin(right)).pivot_table(index=["deal_id", "field_id"], columns="version",
                                                         values="r", aggfunc="first").astype(bool)
    per_deal = ok.groupby(level="deal_id").agg(["sum", "count"])
    deals = per_deal.index.to_numpy()
    rng = np.random.default_rng(SEED)
    samples = [rng.choice(deals, len(deals)) for _ in range(N_BOOT)]
    acc = lambda v, d: per_deal[(v, "sum")].loc[d].sum() / per_deal[(v, "count")].loc[d].sum()
    rows = []
    for a, b in [("V1", "V2"), ("V2", "V3"), ("V1", "V3")]:
        a_only, b_only = int((ok[a] & ~ok[b]).sum()), int((~ok[a] & ok[b]).sum())
        lo, hi = np.percentile([acc(b, d) - acc(a, d) for d in samples], [2.5, 97.5])
        rows.append({"scoring": label, "comparison": f"{b} minus {a}", "n_fields": len(ok),
                     "accuracy_a": round(ok[a].mean(), 4), "accuracy_b": round(ok[b].mean(), 4),
                     "difference": round(ok[b].mean() - ok[a].mean(), 4),
                     "a_right_b_wrong": a_only, "a_wrong_b_right": b_only,
                     "mcnemar_exact_p": round(mcnemar_exact(a_only, b_only), 4),
                     "boot_ci_low": round(lo, 4), "boot_ci_high": round(hi, 4)})
    return rows


def main() -> None:
    o = pd.read_csv(ORIG / "scored.csv", dtype=str, keep_default_na=False)
    r = pd.read_csv(REV / "scored.csv", dtype=str, keep_default_na=False)
    rm = pd.read_csv(REV / "metrics.csv")
    om = pd.read_csv(ORIG / "metrics.csv")

    # ---- headline, side by side
    rows = []
    for v in ["V1", "V2", "V3"]:
        oh = o[(o.split == "holdout") & (o.version == v)]
        rh = r[(r.split == "holdout") & (r.version == v)]
        om_v = om[(om.level == "version") & (om.split == "holdout") & (om.version == v)].iloc[0]
        rm_v = rm[(rm.level == "version") & (rm.split == "holdout") & (rm.version == v)].iloc[0]
        rows.append({"version": v,
                     "orig_correct": int((oh.outcome == "correct").sum()), "orig_disclosed": int(om_v.exist_in_filing),
                     "orig_accuracy": om_v.accuracy, "orig_hallucinations": int(om_v.hallucination),
                     "orig_missed": int(om_v.missed), "orig_formula_not_value": int(om_v.formula_not_value),
                     "orig_wrong_value": int(om_v.wrong_value),
                     "rev_correct_any": int(rh.outcome.isin(RIGHT_NEW).sum()), "rev_disclosed": int(rm_v.disclosed_in_filing),
                     "rev_accuracy": rm_v.accuracy, "rev_strict_accuracy": rm_v.strict_accuracy,
                     "rev_correct_derived": int(rm_v.correct_derived), "rev_hallucinations": int(rm_v.hallucination),
                     "rev_missed": int(rm_v.missed), "rev_withheld": int(rm_v.withheld),
                     "rev_wrong_value": int(rm_v.wrong_value), "rev_wrong_rule": int(rm_v.wrong_rule),
                     "rev_formula_not_value": int(rm_v.formula_not_value),
                     "rev_value_for_absent_field": int(rm_v.value_for_absent_field)})
    cand = rm[(rm.level == "version") & (rm.split == "holdout") & (rm.version == "V3_candidate")].iloc[0]
    rows.append({"version": "V3_candidate (before verifier)", "rev_disclosed": int(cand.disclosed_in_filing),
                 "rev_correct_any": int(cand.correct + cand.correct_rule + cand.correct_derived),
                 "rev_accuracy": cand.accuracy, "rev_strict_accuracy": cand.strict_accuracy,
                 "rev_missed": int(cand.missed), "rev_hallucinations": int(cand.hallucination)})
    comp = pd.DataFrame(rows)
    comp.to_csv(REV / "comparison.csv", index=False)

    # ---- every changed outcome, with the reason
    corr = pd.read_csv(GT / "label_corrections.csv", dtype=str)
    ev = pd.read_csv(GT / "key_evidence.csv", dtype=str, keep_default_na=False)
    corrected = set(zip(corr.deal_id, corr.field_id))
    multi_form = set(zip(ev.deal_id, ev.field_id))
    m = r.merge(o[["deal_id", "field_id", "version", "outcome"]], on=["deal_id", "field_id", "version"],
                suffixes=("", "_original"))
    ch = m[m.outcome != m.outcome_original].copy()

    def reason(x) -> str:
        if (x.deal_id, x.field_id) in corrected:
            return "label correction (data/ground_truth/label_corrections.csv)"
        if x.outcome == "withheld":
            return "verifier rejection now counted apart from a model miss"
        if x.outcome_original == "correct" and x.outcome == "correct_rule":
            return "relabel only: formula answer matched by operator and components"
        if (x.deal_id, x.field_id) in multi_form and x.outcome == "correct":
            return "other unit accepted because the filing states it for the same fact (key_evidence.csv)"
        return "revised scoring rule"
    ch["reason"] = ch.apply(reason, axis=1)
    ch[["split", "deal_id", "field_id", "version", "value", "unit", "value_key", "unit_key", "outcome_original",
        "outcome", "reason"]].to_csv(REV / "changes.csv", index=False)

    # ---- paired tests, holdout, fields the filing discloses
    hr = r[(r.split == "holdout") & (r.key_exists == "True")]
    ho = o[(o.split == "holdout") & (o.outcome != "correct_not_found")]
    # headline: strict (stated values and rules); sensitivity: also credit derived amounts
    stats = pd.DataFrame(paired(ho, {"correct"}, "original") +
                         paired(hr, {"correct", "correct_rule"}, "revised_strict") +
                         paired(hr, RIGHT_NEW, "revised_with_derived_credit"))
    stats.to_csv(REV / "stats.csv", index=False)

    print(comp.to_string(index=False))
    print("\nChanged outcomes:", len(ch))
    print(ch.groupby(["split", "reason"]).size().to_string())
    print()
    print(stats.to_string(index=False))


if __name__ == "__main__":
    main()
