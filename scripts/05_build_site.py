"""
Step 5 - SITE: turn the scored results into a small static website (Quarto).

Why it is built this way
------------------------
* The site shows PRE-COMPUTED results only. It never calls the AI, so it costs nothing to
  host, works offline, and always shows exactly the numbers in output/ (no surprises live).
* This script does all the data work in Python and writes plain Markdown/HTML pages into site/.
  Quarto then only has to turn Markdown into a styled website, so you need Quarto installed
  but NOT Jupyter or any plotting library. Charts are simple bar charts drawn as SVG by hand.
* Since 2026-12-07 the headline numbers come from the REVISED scoring (output/revised/, written by
  04_evaluate.py, 06_compare.py and token_accounting.py). The original benchmark (output/original/)
  is shown next to it for comparison, so nothing is hidden.

How to run
----------
    python scripts/04_evaluate.py && python scripts/06_compare.py && python scripts/token_accounting.py
    python scripts/05_build_site.py      # writes site/*.qmd
    cd site && quarto render             # builds site/_site/index.html
    quarto preview                       # opens it in your browser
"""

import html
import subprocess
import sys
from pathlib import Path

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_DIR / "output"
REV = OUT_DIR / "revised"
SITE = PROJECT_DIR / "site"

VERSIONS = {"V1": "V1 Full document", "V2": "V2 Retrieval", "V3": "V3 Retrieval + verification"}
COLORS = {"V1": "#4C6A92", "V2": "#5B9A8B", "V3": "#C98B3C", "V3_candidate": "#E0B577"}
OUTCOME_LABEL = {"correct": "Correct (stated value)", "correct_rule": "Correct (filing's rule)",
                 "correct_derived": "Correct (derived amount)", "correct_not_found": "Correct NOT_FOUND",
                 "missed": "Missed (model)", "withheld": "Withheld by verifier", "wrong_value": "Wrong value",
                 "wrong_rule": "Wrong rule", "formula_not_value": "Formula, not value",
                 "value_for_absent_field": "Value for a field not disclosed", "hallucination": "Hallucination"}
ERRORS = ["missed", "withheld", "wrong_value", "wrong_rule", "formula_not_value", "value_for_absent_field", "hallucination"]

# ---------- load ------------------------------------------------------------------------------
scored = pd.read_csv(REV / "scored.csv", dtype=str, keep_default_na=False)
metrics = pd.read_csv(REV / "metrics.csv")
comparison = pd.read_csv(REV / "comparison.csv")
stats = pd.read_csv(REV / "stats.csv")
tokens = pd.read_csv(REV / "token_usage.csv")
verifier = pd.read_csv(REV / "verifier.csv", keep_default_na=False)
changes = pd.read_csv(REV / "changes.csv", dtype=str, keep_default_na=False)
corrections = pd.read_csv(PROJECT_DIR / "data" / "ground_truth" / "label_corrections.csv", dtype=str)
key = pd.read_csv(PROJECT_DIR / "data" / "ground_truth" / "answer_key.csv", dtype=str, keep_default_na=False)
deals = pd.read_csv(PROJECT_DIR / "config" / "deals.csv", dtype=str)
fields = pd.read_csv(PROJECT_DIR / "config" / "data_dictionary.csv", dtype=str).fillna("")

hold = metrics[metrics.split == "holdout"]
hold_v = hold[hold.level == "version"].set_index("version")
dev_v = metrics[(metrics.split == "development") & (metrics.level == "version")].set_index("version")
n_hold = scored[scored.split == "holdout"].deal_id.nunique()
n_dev = scored[scored.split == "development"].deal_id.nunique()
H = scored[scored.split == "holdout"]
comp = comparison.set_index("version")
tok = tokens[tokens.split == "holdout"]
tok_in = tok.groupby("version").input_tokens.sum()
tok_total = tok.groupby("version").total_tokens.sum()
tok_ext_in = tok[tok.call_type == "extraction"].set_index("version").input_tokens
ver_h = verifier[verifier.split == "holdout"]
gate = ver_h.groupby("gate").answers.sum()
withheld_n = int(gate.get("withheld", 0))
withheld_right = int(ver_h[ver_h.gate == "withheld"].candidate_correct.sum())
st = stats.set_index(["scoring", "comparison"])
link = {r.deal_id: f"https://www.sec.gov/Archives/edgar/data/{r.trust_cik}/{r.accession_number.replace('-', '')}/{r.primary_document}"
        for r in deals.itertuples()}


# ---------- small helpers ---------------------------------------------------------------------
def pct(x: float, d: int = 1) -> str:
    return f"{100 * x:.{d}f}%"


def bar_chart(values: dict, title: str, fmt=pct, xmax: float | None = None, width: int = 560, labels=None) -> str:
    """A horizontal bar chart as inline SVG: one bar per version."""
    labels = labels or {**VERSIONS, "V3_candidate": "V3 before the verifier"}
    xmax = xmax or max(values.values()) or 1
    row, label_w, h = 34, 210, 34 * len(values) + 30
    parts = [f'<svg viewBox="0 0 {width} {h}" width="100%" role="img" aria-label="{html.escape(title)}">',
             f'<text x="0" y="14" font-size="13" font-weight="600" fill="currentColor">{html.escape(title)}</text>']
    for i, (k, v) in enumerate(values.items()):
        y = 26 + i * row
        w = (width - label_w - 70) * (v / xmax)
        parts += [f'<text x="0" y="{y + 17}" font-size="12" fill="currentColor">{html.escape(labels.get(k, k))}</text>',
                  f'<rect x="{label_w}" y="{y + 4}" width="{w:.1f}" height="18" rx="3" fill="{COLORS.get(k, "#888")}"/>',
                  f'<text x="{label_w + w + 6:.1f}" y="{y + 17}" font-size="12" fill="currentColor">{fmt(v)}</text>']
    parts.append("</svg>")
    return "\n".join(parts)


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for r in df.itertuples(index=False):
        lines.append("| " + " | ".join(str(x).replace("|", "\\|") for x in r) + " |")
    return "\n".join(lines)


def write(name: str, title: str, body: str) -> None:
    (SITE / name).write_text(f'---\ntitle: "{title}"\n---\n\n{body.strip()}\n', encoding="utf-8")


def n_right(v: str) -> int:
    """Right with derived credit (sensitivity check)."""
    return int(comp.loc[v, "rev_correct_any"])


def n_strict(v: str) -> int:
    """Right under strict scoring (stated values and rules only): the headline."""
    return int(hold_v.loc[v, ["correct", "correct_rule"]].sum())


SITE.mkdir(exist_ok=True)

# ---------- _quarto.yml -----------------------------------------------------------------------
(SITE / "_quarto.yml").write_text("""project:
  type: website
  output-dir: _site

website:
  title: "VeriABS"
  navbar:
    left:
      - href: index.qmd
        text: Home
      - href: results.qmd
        text: Results
      - href: errors.qmd
        text: Error analysis
      - href: walkthrough.qmd
        text: Walkthrough
      - href: explorer.qmd
        text: Deal explorer
      - href: method.qmd
        text: Method & code
  page-footer: "VeriABS · Zaina Tamimi · Rutgers MSBA · Public SEC EDGAR data only. Not investment advice."

format:
  html:
    theme:
      light: cosmo
      dark: darkly
    toc: true
    css: styles.css
""", encoding="utf-8")

(SITE / "styles.css").write_text("""
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:1rem 0 1.5rem}
.kpi{border:1px solid rgba(128,128,128,.35);border-radius:8px;padding:12px 14px}
.kpi .v{font-size:1.7rem;font-weight:700;line-height:1.1}
.kpi .l{font-size:.85rem;opacity:.8}
table.deal td,table.deal th{font-size:.85rem;padding:4px 6px;vertical-align:top}
.o-correct,.o-correct_not_found,.o-correct_rule{background:rgba(60,160,90,.18)}
.o-correct_derived{background:rgba(60,160,90,.10)}
.o-missed,.o-withheld{background:rgba(220,170,40,.25)}
.o-wrong_value,.o-formula_not_value,.o-wrong_rule,.o-value_for_absent_field{background:rgba(230,120,40,.25)}
.o-hallucination{background:rgba(210,50,50,.28)}
pre.walk{font-size:.78rem;white-space:pre-wrap}
details{margin:.4rem 0}
""", encoding="utf-8")

# ---------- Home ------------------------------------------------------------------------------
v1, v2, v3, v3c = (hold_v.loc[v] for v in ("V1", "V2", "V3", "V3_candidate"))
disc = int(v1.disclosed_in_filing)
total_answers = int(hold_v.loc[["V1", "V2", "V3"]].fields.sum())
p_v3v2 = st.loc[("revised_strict", "V3 minus V2"), "mcnemar_exact_p"]
p_v2v1 = st.loc[("revised_strict", "V2 minus V1"), "mcnemar_exact_p"]
ext_saving = 1 - tok_ext_in["V2"] / tok_ext_in["V1"]

home = f"""
**Do retrieval and source-quote verification make a large language model more accurate when it reads auto asset-backed securities (ABS) prospectuses?**

VeriABS asks Google Gemini to pull 12 deal-level numbers and terms (pool balance, FICO, APR, reserve account, overcollateralization...)
from SEC prospectuses (Form 424B5) in three ways, and scores every answer against an answer key checked against the filings.

<div class="kpis">
<div class="kpi"><div class="v">{n_hold}</div><div class="l">holdout deals scored ({n_dev} more used for tuning)</div></div>
<div class="kpi"><div class="v">{total_answers}</div><div class="l">holdout answers scored</div></div>
<div class="kpi"><div class="v">{n_strict('V1')}/{disc}</div><div class="l">disclosed fields right, full document (V1)</div></div>
<div class="kpi"><div class="v">{int(hold_v.loc[['V1', 'V2', 'V3']].hallucination.sum())}</div><div class="l">responses the evaluator assigned to its numeric hallucination category, all versions</div></div>
</div>

## Findings (revised scoring, post-hoc)

These results rescore the saved answers of the holdout run with revised field rules and seven logged answer-key
corrections, made after the holdout results were seen. **All of the gain over the original scoring comes from those
answer-key changes; the model's answers did not change.** Labels were re-examined only where a model disagreed with the
key, so the revised accuracy may be optimistic because the post-run review focused on disagreements with the key.


1. **H1, retrieval improves accuracy: not supported in this sample.** Reading the whole prospectus (V1, {n_strict('V1')}/{disc})
   and reading only retrieved sections (V2, {n_strict('V2')}/{disc}) were within one answer of each other (paired test p = {p_v2v1:.2f}).
   V2 sent {pct(ext_saving)} fewer extraction input tokens. V1 and V2 differ in two ways at once (the text they see, and
   one 12-field call versus two calls covering eight collateral fields and four structural fields), so this compares two
   designs, not retrieval alone.
2. **H2, verification reduces hallucination: no observed cases under the implemented metric.** The evaluator
   assigned zero responses to its numeric hallucination category, so there was nothing to remove. That is a low bar: a number found elsewhere in
   the filing can still be wrong for the requested field, and it counts as a wrong value, not a hallucination. The V3 gate withheld {withheld_n} candidates and {withheld_right} of the {withheld_n} matched the
   key, so V3's final answers ({n_strict('V3')}/{disc}) were less accurate than its own answers before the gate
   ({n_strict('V3_candidate')}/{disc};
   V3 vs V2 p = {p_v3v2:.3f}). The gate also issued different verdicts on similar supporting excerpts: it accepted,
   flagged or rejected similar "not less than" reserve-floor language depending on the deal.
3. **Most of the original "structural" errors were about definitions, not reading.** With rules, zeros and
   dollar/percent forms scored as the filing states them, every version answers the required reserve and
   overcollateralization almost perfectly. What remains is small: one FICO confusion (V1), two misses in V2/V3, and the
   verifier's {withheld_n} withheld answers.

**What this means in practice:** in this sample of 27 standardized prospectuses, and after post-hoc answer-key
corrections, full-document extraction achieved high measured accuracy on this benchmark. Retrieval used
{pct(ext_saving)} fewer extraction input tokens, with one fewer correct answer; dollar cost, latency and analyst time
were not measured. Quotes make answers auditable, but an automatic gate removed correct
values. These results come from issuers that also appear in the development set, so they say little about unseen issuers.

{bar_chart({k: hold_v.loc[k].strict_accuracy for k in ['V1', 'V2', 'V3', 'V3_candidate']}, "Holdout accuracy (revised scoring)", xmax=1)}

*{n_hold} holdout deals, 12 fields each, gemini-3.5-flash at temperature 0. Prompts were tuned on {n_dev} development deals
and frozen before the holdout run. The original benchmark (V1 312/320, V2 311/320, V3 305/320) is kept for comparison on the
[Results](results.qmd) page. Floors and caps are scored alike in every deal (decided on 8 December, after the
results were seen); under the earlier Carvana 2025-P1 label V1 had 315/{disc}, tied with V2.*
"""
write("index.qmd", "VeriABS: Verified AI for Asset-Backed Securities", home)

# ---------- Results ---------------------------------------------------------------------------
vt_disp = pd.DataFrame({
    "Version": [VERSIONS.get(v, "V3 before the verifier") for v in ["V1", "V2", "V3", "V3_candidate"]],
    "Right, strict": [f"{n_strict(v)}/{int(hold_v.loc[v].disclosed_in_filing)}" for v in ["V1", "V2", "V3", "V3_candidate"]],
    "Strict accuracy": [pct(hold_v.loc[v].strict_accuracy) for v in ["V1", "V2", "V3", "V3_candidate"]],
    "With derived credit": [pct(hold_v.loc[v].accuracy) for v in ["V1", "V2", "V3", "V3_candidate"]],
    "Missed": [int(hold_v.loc[v].missed) for v in ["V1", "V2", "V3", "V3_candidate"]],
    "Withheld": [int(hold_v.loc[v].withheld) for v in ["V1", "V2", "V3", "V3_candidate"]],
    "Hallucination": [int(hold_v.loc[v].hallucination) for v in ["V1", "V2", "V3", "V3_candidate"]],
})
counts = pd.DataFrame({"Version": [VERSIONS[v] for v in VERSIONS],
                       **{OUTCOME_LABEL[c]: [int(hold_v.loc[v, c]) for v in VERSIONS] for c in OUTCOME_LABEL}})
counts = counts.loc[:, (counts != 0).any(axis=0)]

ft = hold[hold.level == "field"].pivot(index="field_id", columns="version", values="strict_accuracy").reindex(fields.field_id)
ft_disp = pd.DataFrame({"Field": fields.set_index("field_id").loc[ft.index, "field_name"].values,
                        "Group": fields.set_index("field_id").loc[ft.index, "group"].values,
                        **{v: [pct(x, 0) for x in ft[v]] for v in VERSIONS}})

ct = hold[(hold.level == "credit_tier") & hold.version.isin(VERSIONS)]
ct_disp = ct.assign(Version=ct.version.map(VERSIONS), Tier=ct.credit_tier, Deals=(ct.fields // 12).astype(int),
                    Accuracy=ct.strict_accuracy.map(pct))[["Tier", "Version", "Deals", "Accuracy", "missed", "withheld"]] \
    .rename(columns={"missed": "Missed", "withheld": "Withheld"})

orig_rows = []
for v in VERSIONS:
    c = comp.loc[v]
    orig_rows.append({"Version": VERSIONS[v],
                      "Original: correct": f"{int(c.orig_correct)}/{int(c.orig_disclosed)} ({pct(c.orig_accuracy)})",
                      "Original: errors": f"{int(c.orig_missed)} missed, {int(c.orig_formula_not_value)} formula, {int(c.orig_wrong_value)} wrong",
                      "Revised: right, strict": f"{n_strict(v)}/{int(c.rev_disclosed)} ({pct(c.rev_strict_accuracy)})",
                      "Revised: with derived credit": f"{int(c.rev_correct_any)}/{int(c.rev_disclosed)} ({pct(c.rev_accuracy)})",
                      "Revised: errors": f"{int(c.rev_missed)} missed, {int(c.rev_withheld)} withheld, {int(c.rev_wrong_value)} wrong"})
chg = changes[changes.split == "holdout"].groupby("reason").size().reset_index(name="Answers").rename(columns={"reason": "Why the outcome changed"})

tok_disp = []
for v in VERSIONS:
    t = tok[tok.version == v]
    e, vr = t[t.call_type == "extraction"], t[t.call_type == "verifier"]
    tok_disp.append({"Version": VERSIONS[v], "Extraction calls": int(e.calls_found.sum()),
                     "Extraction input tokens": f"{int(e.input_tokens.sum()):,}",
                     "Verifier calls": int(vr.calls_found.sum() - vr.shared_prompts.sum()) if len(vr) else 0,
                     "Verifier input tokens": f"{int(vr.input_tokens.sum()):,}" if len(vr) else "0",
                     "Thinking tokens": f"{int(t.thinking_tokens.sum()):,}",
                     "Total tokens": f"{int(t.total_tokens.sum()):,}"})
st_disp = stats[stats.scoring == "revised_strict"][["comparison", "a_right_b_wrong", "a_wrong_b_right", "difference",
                                             "mcnemar_exact_p", "boot_ci_low", "boot_ci_high"]]
st_disp = st_disp.assign(comparison=st_disp.comparison.map(lambda c: "{1} vs {0} (reference: {0})".format(*c.split(" minus ")[::-1])),
                         difference=st_disp.difference.map(lambda x: f"{100 * x:+.1f} pts"),
                         interval=[f"{100 * a:+.1f} to {100 * b:+.1f} pts" for a, b in zip(st_disp.boot_ci_low, st_disp.boot_ci_high)])
st_disp = st_disp[["comparison", "a_right_b_wrong", "a_wrong_b_right", "difference", "mcnemar_exact_p", "interval"]].rename(
    columns={"comparison": "Comparison", "a_right_b_wrong": "Reference only correct", "a_wrong_b_right": "Comparison only correct",
             "difference": "Difference", "mcnemar_exact_p": "McNemar p", "interval": "95% deal bootstrap"})

results = f"""
All numbers on this page are from the **{n_hold} holdout deals**, which were not used while building the prompts.
They use the **revised scoring** (rules and labels revised on 7 and 8 December 2026, after the holdout run); the original numbers are in the comparison table below.

## By version

{md_table(vt_disp)}

**Strict accuracy** (the headline) = answers that give the value or rule the filing states, divided by the {disc} fields
the filings disclose. For a floor or cap ("at least $3,526,448.55", "not less than the initial deposit"), both the printed
amount and the rule count, in every deal. **With derived credit** also counts an amount correctly worked out from stated
inputs; on the holdout no answer is derived-only, so the two columns are the same.
Both rescore the same saved answers with rules and labels revised after the holdout run.
**Hallucination** = a number that appears nowhere in the filing (the scorer's filing-wide rule). The rule is applied
only to answers that earned no credit: when an answer receives credit through the numeric-match route, the scorer checks
its first number and does not check later numbers on that route. The rule does *not* say whether a number belongs to the
field: a real number from the wrong line is a wrong value, and V3's quotes are checked separately ([Error analysis](errors.qmd)).
**V3 before the verifier** scores the answer V3's model gave before its verification gate.

### Outcome counts

{md_table(counts)}

## Paired tests (revised scoring)

Each version answered the same questions, so the tests compare them question by question.

{md_table(st_disp)}

With three comparisons, a cautious reader would ask for p below about 0.017 (0.05 / 3); none of the differences passes that bar.
McNemar treats every field as independent; the deal-level bootstrap resamples whole deals and does not.
The direction is consistent, though: the verification gate is the only step that lowered accuracy.

## Original versus revised scoring

{md_table(pd.DataFrame(orig_rows))}

{md_table(chg)}

The original scorer and its results are kept (`scripts/legacy/04_evaluate_original.py`, `output/original/`).
Seven answer-key labels were corrected after the holdout run, each logged with its source in
`data/ground_truth/label_corrections.csv`; see [Method](method.qmd#answer-key).

## Cost: tokens measured from the saved responses

{md_table(pd.DataFrame(tok_disp))}

Extraction input tokens match the run log exactly. The verifier's calls were not in the run log; they are recovered here from
the saved responses ({int(tok[tok.call_type == 'verifier'].calls_found.sum())} answers, of which
{int(tok[tok.call_type == 'verifier'].shared_prompts.sum())} shared an identical prompt, so they were one call each).
Thinking tokens are reported by Gemini separately from visible output and were not in the original log.
**Latency was not recorded and cost was not computed**; new runs now log both tokens and latency for every call.

{bar_chart({k: tok_total.get(k, 0) for k in VERSIONS}, "Total tokens incl. thinking and verifier (holdout)", fmt=lambda x: f"{x / 1e6:.2f}M")}

## By field (strict accuracy)

{md_table(ft_disp)}

## By credit tier (strict accuracy)

{md_table(ct_disp)}

## Development deals (tuning set, for reference)

On the {n_dev} development deals, after tuning, all three versions scored {pct(dev_v.loc['V1'].accuracy)},
{pct(dev_v.loc['V2'].accuracy)} and {pct(dev_v.loc['V3'].accuracy)}. The development issuers (CarMax, Honda, Santander)
also issued holdout deals, so the holdout is not a test on unseen issuers.
"""
write("results.qmd", "Results", results)

# ---------- Error analysis --------------------------------------------------------------------
errs = H[H.outcome.isin(ERRORS)].copy()
errs["Field"] = errs.field_id.map(fields.set_index("field_id").field_name)
blocks = []
for outcome in ERRORS:
    e = errs[errs.outcome == outcome]
    if e.empty:
        continue
    tbl = pd.DataFrame({"Deal": e.deal_id, "Field": e.Field, "Version": e.version,
                        "Model answer": e.candidate_value.where(e.candidate_value != "", e.value).str.slice(0, 90),
                        "Answer key": (e.value_key + " " + e.unit_key).str.slice(0, 70),
                        "V3 check": e.verification_status + " " + e.code_check.where(e.code_check != "PASS", "")})
    blocks.append(f"### {OUTCOME_LABEL[outcome]} ({len(e)})\n\n{md_table(tbl)}")

ver_disp = ver_h.assign(Gate=ver_h.gate, Reason=ver_h.reason.where(ver_h.reason != "", "")).rename(
    columns={"answers": "Answers", "candidate_correct": "Candidate matched the key",
             "quote_supports_field": "Quote names field and date"})[["Gate", "Reason", "Answers", "Candidate matched the key",
                                                                     "Quote names field and date"]]
kept = ver_h[ver_h.gate.isin(["accepted", "flagged (kept, needs review)"])]
v3n = int(ver_h.answers.sum())

errors = f"""
Every holdout answer that was not right under the revised scoring, grouped by type. Of {total_answers} holdout answers,
{len(errs)} were errors. The evaluator assigned none of them to its numeric hallucination category; one quote (Exeter 2025-3) was stitched from two passages.

## What went wrong, in plain words

- **Withheld by the verifier ({int(hold_v.loc['V3'].withheld)}).** V3's model found the right value, but the gate removed it.
  Three times the filing says the initial reserve is "not less than 1.00%" and the checker read a floor as "not the value"
  (it accepted the same wording for all three Bridgecrest deals and flagged it for Santander Drive 2025-2 and 2025-3);
  twice the quote was a table row without its "New | Used | Total" header, so the checker could not see that 9.83% was the
  new-vehicle column; once the quote was stitched from two sentences and failed the exact-text check.
- **Missed ({int(hold_v.loc[['V1', 'V2', 'V3']].missed.sum())}).** V2 and V3 both missed World Omni 2025-A's explicit
  "approximately 0.00%" initial overcollateralization and Honda 2025-2's payment-date reserve (the same definition gives a
  closing-date dollar amount and a payment-date percentage).
- **Wrong value ({int(hold_v.loc[['V1', 'V2', 'V3']].wrong_value.sum())}).** V1 gave Exeter Select 2025-1's weighted average
  credit bureau score (669) instead of its weighted average FICO (645). Both numbers are in the filing, so this is a
  real number in the wrong field, not an invented one. (The key uses the FICO table because the field is defined as the
  weighted average FICO.)

## The verification gate

Of {v3n} V3 answers, the gate accepted {int(gate.get('accepted', 0))} ({pct(gate.get('accepted', 0) / v3n)}),
kept but flagged {int(gate.get('flagged (kept, needs review)', 0))} ({pct(gate.get('flagged (kept, needs review)', 0) / v3n)}) for review,
withheld {withheld_n} ({pct(withheld_n / v3n)}), and had no candidate for {int(gate.get('no candidate', 0))}.
**{withheld_right} of the {withheld_n} withheld answers matched the answer key.**

{md_table(ver_disp)}

**Zero numeric hallucinations is not the same as "the evidence supports the field".** The scorer's filing-wide rule only
asks whether the numbers in an uncredited answer appear somewhere in the filing. A separate automated quote check looks for number,
field and date cues: it asks whether V3's quote contains the number and names the field and its date (for example "closing date" for the initial reserve, "payment date" or "specified"
for the required reserve). {int(kept.quote_supports_field.sum())} of the {int(kept.answers.sum())} answers V3 kept pass it.
The ones that do not are mostly table rows quoted without the header that says what the column is, which is exactly where
an analyst should look.

## All errors

{chr(10).join(blocks)}
"""
write("errors.qmd", "Error analysis", errors)

# ---------- Walkthrough -----------------------------------------------------------------------
demo = subprocess.run([sys.executable, str(PROJECT_DIR / "scripts" / "demo_walkthrough.py")], capture_output=True,
                      text=True, check=True).stdout
excerpt = (PROJECT_DIR / "examples" / "toyota_2025a" / "filing_excerpt.txt").read_text(encoding="utf-8")
walk = f"""
One structural term, followed from the EDGAR filing to a review decision: Toyota Auto Receivables 2025-A's reserve account
([prospectus on EDGAR]({link['TAOT_2025-A']}), Form 424B5, accession 0000929638-25-000276).

## 1. The disclosure

The prospectus states two different facts about the reserve account, on the same page:

- **At closing**, the depositor puts in "at least $4,750,000.00 ... approximately 0.25% of the adjusted pool balance as of the
  cutoff date". This is a stated number, in two forms, and the percentage is of the *adjusted* pool, not the full pool.
- **On every payment date after that**, the required balance is a rule: "the lesser of (a) the amount deposited into the
  reserve account on the closing date and (b) the aggregate outstanding principal amount of the notes".

The capitalization table on page 49 also lists "Initial Overcollateralization | $ 0.00": a zero, but in dollars only.

## 2. Why an analyst reviews this term

A pool statistic such as weighted average APR is one number in one table. A structural term like the required reserve is a
rule with inputs and a date. Writing "$4,750,000" in the required-reserve box would be right on the first payment date and
wrong later, once the notes pay down below that amount and the cap binds. The original answer key did exactly that; all three
model versions instead reported the rule, and the original scorer counted it as an error. The revised key keeps the rule,
the date, and the inputs needed to compute the amount.

## 3. From parsed evidence to a decision

The excerpt below is what the parser produced (`data/processed/TAOT_2025-A`, section headings and printed pages kept).

<pre class="walk">{html.escape(excerpt)}</pre>

The saved answers from the real run, checked step by step (output of `python scripts/demo_walkthrough.py`):

<pre class="walk">{html.escape(demo)}</pre>

## 4. Run it yourself (offline)

```bash
source .venv/bin/activate          # or: pip install pandas pyyaml requests python-dotenv
python scripts/demo_walkthrough.py
python scripts/demo_walkthrough.py > /tmp/walk.txt && diff /tmp/walk.txt examples/toyota_2025a/expected_output.txt && echo "matches"
```

No API key, network or downloaded filing is needed: the example reads `examples/toyota_2025a/` (the excerpt, the saved answers
and the hand-checked key) and the same scoring code as the full evaluation. `tests/test_scoring.py` checks that the output still
matches `expected_output.txt`.

**About time savings:** the pipeline puts the source sentence next to every V3 answer, which should make review faster. This
project did not time a manual review against the pipeline, so any time saving is a hypothesis to test, not a result.
"""
write("walkthrough.qmd", "Walkthrough: from disclosure to review decision", walk)

# ---------- Deal explorer ---------------------------------------------------------------------
sections = []
for d in deals.itertuples():
    sd = scored[scored.deal_id == d.deal_id]
    rows = []
    for f in fields.itertuples():
        cells = []
        k = sd[sd.field_id == f.field_id].head(1)
        kv = (k.value_key.iloc[0] + " " + k.unit_key.iloc[0])[:80] if len(k) else ""
        ktype = k.key_type.iloc[0] if len(k) else ""
        for v in VERSIONS:
            r = sd[(sd.field_id == f.field_id) & (sd.version == v)]
            if r.empty:
                cells.append("<td></td>")
                continue
            r = r.iloc[0]
            val = html.escape((r.candidate_value or r.value)[:60])
            tip = html.escape(r.source_quote[:300]) if r.source_quote else ""
            extra = f"<br><small>{html.escape(r.verification_status)}</small>" if v == "V3" and r.verification_status else ""
            cells.append(f'<td class="o-{r.outcome}" title="{tip}">{val}{extra}</td>')
        rows.append(f"<tr><td>{html.escape(f.field_name)}</td><td>{html.escape(kv)}<br><small>{ktype}</small></td>{''.join(cells)}</tr>")
    right = sd.outcome.isin(["correct", "correct_rule", "correct_derived"]).sum()
    acc = right / max((sd.key_exists == "True").sum(), 1)
    sections.append(f"""## {d.trust_name}

{d.credit_tier.title()} · {d.split} · filed {d.filing_date} · [prospectus on EDGAR]({link[d.deal_id]}) · accession {d.accession_number} · {pct(acc, 0)} of disclosed fields right (all versions)

<table class="deal"><thead><tr><th>Field</th><th>Answer key</th><th>V1</th><th>V2</th><th>V3</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table>
""")
explorer = """
Each deal's 12 fields: the answer key (with its type: stated, rule, derivable only, not disclosed) next to what each version
returned. Green = right, yellow = missed or withheld, orange = wrong value or rule, red = hallucination.
Hover a V3 cell to see the quote the model gave as its source. V3 cells show the model's answer before the verifier.

""" + "\n".join(sections)
write("explorer.qmd", "Deal explorer", explorer)

# ---------- Method & code ---------------------------------------------------------------------
fd = fields[["field_name", "group", "definition", "unit"]].rename(columns=str.title)
rc = corrections.assign(Change=corrections.old_value.str.slice(0, 30) + " → " + corrections.new_value.str.slice(0, 60))[
    ["deal_id", "field_id", "Change", "printed_page"]].rename(columns={"deal_id": "Deal", "field_id": "Field", "printed_page": "Page"})
audit = key.check_type.value_counts()
method = f"""
## Scope

The benchmark scores **deal-level prospectuses (Form 424B5)** only: pool statistics as of the cutoff date and the
credit-enhancement terms set at issuance. Monthly servicer reports (10-D, delinquencies and losses) and loan-level data (ABS-EE)
are future extensions, not part of these results.

## Pipeline

| Step | Script | What it does |
|---|---|---|
| 1 Acquire | `scripts/01_acquire.py` | Downloads each prospectus (Form 424B5) from SEC EDGAR, at a polite rate |
| 2 Parse | `scripts/02_parse.py` | HTML → clean text; tables become `label \\| value` lines; splits into sections with printed page numbers |
| 3 Extract | `scripts/03_extract.py` | Runs V1, V2 and V3 with Gemini (structured JSON output, temperature 0); logs every call, verifier included |
| 4 Evaluate | `scripts/04_evaluate.py` | Validates rows, then scores every answer with the rules in `scripts/scoring.py` |
| 6 Compare | `scripts/06_compare.py` | Original vs revised scoring, every changed answer with its reason, paired tests |
| Tokens | `scripts/token_accounting.py` | Recovers token usage of every call, verifier included, from the saved responses |
| 5 Site | `scripts/05_build_site.py` | Builds this website from the saved results (no AI calls) |
| Evidence | `scripts/find_evidence.py` | Finds a phrase in a parsed filing with its section and printed page (used for spot checks) |
| Demo | `scripts/demo_walkthrough.py` | The offline [walkthrough](walkthrough.qmd) |
| Tests | `tests/test_scoring.py` | Regression tests for the scoring rules (`python -m pytest tests`) |

## The three versions, and what each comparison changes

| Version | The model sees | It must return |
|---|---|---|
| V1 Full document | The whole prospectus (≈120k–250k tokens), all 12 fields in one call | Value or NOT_FOUND |
| V2 Retrieval | The 7 sections with the most keyword hits, in two calls (8 collateral fields, 4 structural fields) | Value or NOT_FOUND |
| V3 Retrieval + verification | The same 7 sections and grouping | Value **and a verbatim quote**, then a code check and a model check |

- **V1 → V2** changes two things at once: the text the model sees (whole document vs retrieved sections) *and* the grouping
  (one 12-field call vs two calls covering eight collateral fields and four structural fields). A difference between them cannot be put on retrieval alone.
- **V2 → V3** also changes two things: the model must write a quote, *and* a verification gate can withhold the answer.
  Scoring V3's answer before the gate separates the two: before the gate V3 matched V2 exactly ({n_strict('V3_candidate')}/{disc});
  all of V3's loss came from the gate.

## Scoring rules (revised 8 December 2026)

- **Units and tolerances per field** (`config/scoring_rules.csv`): counts must be whole numbers and exactly equal; dollars within $1;
  percentages within 0.005 points; FICO within half a point. A decimal is read as a percentage (0.094 → 9.4%) only for percent
  fields and only if it is a bare fraction. Signs are kept.
- **Formulas** are compared by operator (sum, greater of, lesser of, difference, floor) and by each component, including what
  each percentage is a percentage of (current pool vs cut-off pool) and, for a note balance, whether it is measured before
  or after that payment date's principal payments. This is what "strict" checks for a rule: the implemented operator and
  operand checks. The timing check catches explicit timing conflicts (before vs after); an answer that leaves the timing
  unspecified is not penalized, and other wording is not compared.
- **Every key fact has a type**: a stated value; a disclosed rule; derivable only (for example "$0.00" when the field is a
  percentage); or not disclosed. Explicit zeros ("approximately 0.00%") are stated values.
- **Dollars vs percent:** an answer in the other unit counts as correct only if the filing states that form for the same fact
  and date. A conversion through a pool balance is reported as a derived amount, using the denominator the filing names
  (often the *adjusted* pool balance). This replaces the earlier rule (decided 7 December, before the holdout run) that accepted
  either unit after converting through the unadjusted pool with 2% slack.
- **Formula answers** are no longer one error bucket: a rule that matches the filing's rule is correct; a rule where the filing
  states a number is "formula, not value"; a different rule is "wrong rule". This replaces the 7 December relabeling.
- **V3 is scored twice** (before and after the gate), and a withheld answer is counted apart from a model miss.

## Answer key {{#answer-key}}

360 rows (12 fields × 30 deals). In the committed key, {int((key.verified_by_zaina == 'yes').sum())} rows are marked
reviewed and {int(audit.get('not_sampled', 0))} were outside the manual sample; {int((key.ambiguous == 'yes').sum())} carry
an ambiguity flag set before any model output existed. By check type: {int(audit.get('full_check', 0))} full check (first 10 deals),
{int(audit.get('must_find', 0))} found by hand, {int(audit.get('random_sample', 0))} random audit, {int(audit.get('not_sampled', 0))} not sampled.
The review workbook (`answer_key_review.xlsx`) matches the CSV cell for cell.

**The 52-row random audit:** all 52 rows are marked reviewed, and none of their values differs from the draft key, so the
recorded result is 0 corrections in 52. The project has no separate audit log (who checked, when, what was compared), so that
result rests on the review flags alone.

**Spot checks and corrections (8 December 2026).** 29 labels that could change the conclusions (reserve and
overcollateralization, explicit zeros, ambiguous rows, model disagreements) were checked against the parsed 424B5
(`data/ground_truth/spot_checks.csv`, with accession, section, printed page and table headers). Seven were corrected,
each logged with its source and reason in `data/ground_truth/label_corrections.csv`. These corrections were made **after**
the model outputs were seen; they are applied to every version the same way, and the original key and results are kept.

{md_table(rc)}

## Research rules

- Prompts and retrieval settings were tuned on {n_dev} development deals only, then frozen on 2026-12-07, before the holdout run.
  They never changed afterwards. The scoring rules and seven answer-key labels were revised after the run (post-hoc, logged).
  The three development issuers (CarMax, Honda, Santander) also have deals in the holdout.
- Every model response is saved, and every call is logged with model, temperature and prompt version.
- The revised scoring used only the saved responses: no new API calls.

## Limitations

- {n_hold + n_dev} deals, all 2025 auto ABS prospectuses, from issuers that overlap between tuning and holdout: results may not carry
  over to unseen issuers, other asset classes or less standardized documents.
- One model (gemini-3.5-flash). A smaller-context or older model could benefit more from retrieval.
- 154 answer-key rows were not checked one by one. The 52 sampled audit rows were marked reviewed and their recorded
  values were unchanged from the draft; no separate audit log was retained. Six of the seven later corrections were in
  rows marked reviewed, a count found during targeted follow-up, not an estimated error rate.
- The revised accuracy may be optimistic because the post-run review focused on disagreements with the key.
- The evidence log (`key_evidence.csv`) is confirmed by hand for 7 of 73 rows; a script confirms the numbers in 72 of them
  appear in the filing, not that they belong to the field.
- "Hallucination" means a number absent from the whole filing, checked only for answers that earned no credit, so a
  number found elsewhere in the filing but wrong for the field is never counted as one.
- The evidence check on V3's quotes is a keyword rule, not a reading by a person.
- Latency and dollar cost were not measured for the holdout run.

## Fields

{md_table(fd)}

Code: [github.com/HammurabiCodes/VeriABS](https://github.com/HammurabiCodes/VeriABS) (private; access on request). The parsed
filings and saved model responses are in the release's data archive (`veriabs-data.zip`).
"""
write("method.qmd", "Method & code", method)

print(f"Wrote {len(list(SITE.glob('*.qmd')))} pages to {SITE}. Next: cd site && quarto render")
