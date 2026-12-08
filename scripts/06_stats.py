"""Step 6: are the accuracy differences between versions bigger than chance?

Reads output/scored.csv (written by 04_evaluate.py) and writes output/stats.csv.
No AI calls, standard library + pandas + numpy only.

Two tests, both on the 27 HOLDOUT deals and only on fields the filing actually states
(the same rows that accuracy is computed on):

1. McNemar's exact test (paired). Every field is answered by all three versions, so we compare
   versions on the SAME questions. Only the "discordant" pairs matter: questions one version got
   right and the other got wrong. If the versions were equally good, those disagreements would
   split 50/50, like coin flips; the exact binomial p-value says how surprising the observed split is.

2. Deal-level bootstrap (95% interval for the accuracy difference). Fields from the same deal are
   not independent (one badly parsed filing can cause several errors), so we resample whole DEALS
   with replacement 10,000 times and recompute the difference each time. The middle 95% of those
   differences is the interval. If it contains 0, the data are consistent with "no difference".
"""
from math import comb
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SEED = 2026          # fixed so the intervals are reproducible
N_BOOT = 10_000
PAIRS = [("V1", "V2"), ("V2", "V3"), ("V1", "V3")]


def mcnemar_exact(a_only: int, b_only: int) -> float:
    """Two-sided exact McNemar p-value from the two discordant counts."""
    n, k = a_only + b_only, min(a_only, b_only)
    if n == 0:
        return 1.0
    return min(1.0, 2 * sum(comb(n, i) for i in range(k + 1)) / 2 ** n)


def main() -> None:
    s = pd.read_csv(ROOT / "output" / "scored.csv")
    h = s[(s.split == "holdout") & (s.outcome != "correct_not_found")]
    # one row per (deal, field), one column per version: True if that version was correct
    correct = (h.pivot_table(index=["deal_id", "field_id"], columns="version",
                             values="outcome", aggfunc="first") == "correct")
    per_deal = correct.groupby(level="deal_id").agg(["sum", "count"])
    deals = per_deal.index.to_numpy()
    rng = np.random.default_rng(SEED)
    samples = [rng.choice(deals, len(deals)) for _ in range(N_BOOT)]

    def acc(version, d):
        return per_deal[(version, "sum")].loc[d].sum() / per_deal[(version, "count")].loc[d].sum()

    rows = []
    for a, b in PAIRS:
        a_only = int((correct[a] & ~correct[b]).sum())
        b_only = int((~correct[a] & correct[b]).sum())
        diffs = np.array([acc(b, d) - acc(a, d) for d in samples])
        lo, hi = np.percentile(diffs, [2.5, 97.5])
        rows.append({"comparison": f"{b} minus {a}", "n_fields": len(correct),
                     "accuracy_a": round(correct[a].mean(), 4), "accuracy_b": round(correct[b].mean(), 4),
                     "difference": round(correct[b].mean() - correct[a].mean(), 4),
                     "a_right_b_wrong": a_only, "a_wrong_b_right": b_only,
                     "mcnemar_exact_p": round(mcnemar_exact(a_only, b_only), 4),
                     "boot_ci_low": round(lo, 4), "boot_ci_high": round(hi, 4)})
    out = pd.DataFrame(rows)
    out.to_csv(ROOT / "output" / "stats.csv", index=False)
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()
