"""
Step 5 - SITE: turn the scored results into a small static website (Quarto).

Why it is built this way
------------------------
* The site shows PRE-COMPUTED results only. It never calls the AI, so it costs nothing to
  host, works offline, and always shows exactly the numbers in output/ (no surprises live).
* This script does all the data work in Python and writes plain Markdown/HTML pages into site/.
  Quarto then only has to turn Markdown into a styled website, so you need Quarto installed
  but NOT Jupyter or any plotting library. Charts are simple bar charts drawn as SVG by hand.
* Re-run it any time output/ changes (for example after the last holdout deal is added).

How to run
----------
    python scripts/05_build_site.py      # writes site/*.qmd
    cd site && quarto render             # builds site/_site/index.html
    quarto preview                       # opens it in your browser
"""

import html
from pathlib import Path

import pandas as pd

PROJECT_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = PROJECT_DIR / "output"
SITE = PROJECT_DIR / "site"

VERSIONS = {"V1": "V1 Full document", "V2": "V2 Retrieval", "V3": "V3 Retrieval + verification"}
COLORS = {"V1": "#4C6A92", "V2": "#5B9A8B", "V3": "#C98B3C"}
OUTCOME_LABEL = {"correct": "Correct", "correct_not_found": "Correct NOT_FOUND", "missed": "Missed",
                 "wrong_value": "Wrong value", "formula_not_value": "Formula, not value",
                 "hallucination": "Hallucination"}

# ---------- load ------------------------------------------------------------------------------
scored = pd.read_csv(OUT_DIR / "scored.csv", dtype=str, keep_default_na=False)
metrics = pd.read_csv(OUT_DIR / "metrics.csv")
deals = pd.read_csv(PROJECT_DIR / "config" / "deals.csv", dtype=str)
fields = pd.read_csv(PROJECT_DIR / "config" / "data_dictionary.csv", dtype=str).fillna("")
runlog = pd.read_csv(OUT_DIR / "run_log.csv")

hold = metrics[(metrics.split == "holdout")]
hold_v = hold[hold.level == "version"].set_index("version")
dev_v = metrics[(metrics.split == "development") & (metrics.level == "version")].set_index("version")
n_hold = scored[scored.split == "holdout"].deal_id.nunique()
n_dev = scored[scored.split == "development"].deal_id.nunique()

# Tokens: the latest prompt-v1 run of each scored deal and call (re-runs are logged more than once)
scored_deals = set(scored.deal_id)
tok = runlog[(runlog.prompt_version == "v1") & runlog.deal_id.isin(scored_deals)]
tok = tok.drop_duplicates(["deal_id", "version", "call"], keep="last")
tok_hold = tok[tok.deal_id.isin(scored[scored.split == "holdout"].deal_id)]
tokens = tok_hold.groupby("version").input_tokens.sum()


# ---------- small helpers ---------------------------------------------------------------------
def pct(x: float, d: int = 1) -> str:
    return f"{100 * x:.{d}f}%"


def bar_chart(values: dict, title: str, fmt=pct, xmax: float | None = None, width: int = 560) -> str:
    """A horizontal bar chart as inline SVG: one bar per version."""
    xmax = xmax or max(values.values()) or 1
    row, label_w, h = 34, 210, 34 * len(values) + 30
    parts = [f'<svg viewBox="0 0 {width} {h}" width="100%" role="img" aria-label="{html.escape(title)}">',
             f'<text x="0" y="14" font-size="13" font-weight="600" fill="currentColor">{html.escape(title)}</text>']
    for i, (k, v) in enumerate(values.items()):
        y = 26 + i * row
        w = (width - label_w - 70) * (v / xmax)
        parts += [f'<text x="0" y="{y + 17}" font-size="12" fill="currentColor">{html.escape(VERSIONS.get(k, k))}</text>',
                  f'<rect x="{label_w}" y="{y + 4}" width="{w:.1f}" height="18" rx="3" fill="{COLORS.get(k, "#888")}"/>',
                  f'<text x="{label_w + w + 6:.1f}" y="{y + 17}" font-size="12" fill="currentColor">{fmt(v)}</text>']
    parts.append("</svg>")
    return "\n".join(parts)


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(cols) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for r in df.itertuples(index=False):
        lines.append("| " + " | ".join(str(x) for x in r) + " |")
    return "\n".join(lines)


def write(name: str, title: str, body: str) -> None:
    (SITE / name).write_text(f'---\ntitle: "{title}"\n---\n\n{body.strip()}\n', encoding="utf-8")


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
.o-correct,.o-correct_not_found{background:rgba(60,160,90,.18)}
.o-missed{background:rgba(220,170,40,.25)}
.o-wrong_value,.o-formula_not_value{background:rgba(230,120,40,.25)}
.o-hallucination{background:rgba(210,50,50,.28)}
details{margin:.4rem 0}
""", encoding="utf-8")

# ---------- Home ------------------------------------------------------------------------------
v1, v2, v3 = (hold_v.loc[v] for v in ("V1", "V2", "V3"))
total_answers = int(hold_v.fields.sum())
withheld = scored[(scored.split == "holdout") & (scored.version == "V3") & (scored.verification_status == "UNSUPPORTED")]
withheld_right = (withheld.outcome == "missed").sum()
# How many collateral fields were perfect in all three versions (computed, so the sentence stays true)
_f = hold[hold.level == "field"].pivot(index="field_id", columns="version", values="accuracy")
coll_ids = fields[fields.group == "collateral"].field_id
n_perfect_coll = int((_f.loc[coll_ids].min(axis=1) == 1).sum())

home = f"""
**Do retrieval and source-quote verification make a large language model more accurate when it reads auto asset-backed securities (ABS) prospectuses?**

VeriABS asks Google Gemini to pull 12 numbers (pool balance, FICO, APR, reserve account, overcollateralization...)
from SEC prospectuses in three ways, and scores every answer against an answer key checked by hand.

<div class="kpis">
<div class="kpi"><div class="v">{n_hold}</div><div class="l">holdout deals scored ({n_dev} more used for tuning)</div></div>
<div class="kpi"><div class="v">{total_answers}</div><div class="l">holdout answers scored</div></div>
<div class="kpi"><div class="v">{pct(v1.accuracy)}</div><div class="l">accuracy, full document (V1)</div></div>
<div class="kpi"><div class="v">{int(hold_v.hallucination.sum())}</div><div class="l">invented numbers, all versions</div></div>
</div>

## Findings

1. **H1, retrieval improves accuracy: not supported.** Reading the whole prospectus (V1, {pct(v1.accuracy)})
   was as accurate as reading only the retrieved sections (V2, {pct(v2.accuracy)}).
   Retrieval's real benefit is cost: it sent about {tokens.get('V1', 0) / max(tokens.get('V2', 1), 1):.0f}x fewer input tokens.
2. **H2, verification reduces hallucination: not supported.** No version invented a number, so there was nothing to catch.
   The V3 checker withheld {len(withheld)} answers as unsupported and {withheld_right} of them were in fact correct,
   which lowered V3's accuracy to {pct(v3.accuracy)}.
3. **The hard fields are the structural ones.** {n_perfect_coll} of the 8 pool statistics were 100% correct in every
   version. The errors concentrate in reserve accounts, overcollateralization and the share of new vehicles, where
   filings state rules, formulas or several competing numbers.

**What this means in practice:** for standardized disclosures like auto ABS prospectuses, a current long-context model
reading the full document is already reliable. The extra pipeline is worth it for cost and for auditability
(every V3 answer arrives with a quote you can click to check), not for accuracy.

{bar_chart({k: hold_v.loc[k].accuracy for k in VERSIONS}, "Holdout accuracy by version", xmax=1)}

*{n_hold} holdout deals, 12 fields each, model gemini-3.5-flash at temperature 0. Prompts were tuned on {n_dev} development deals and frozen before the holdout run.*
"""
write("index.qmd", "VeriABS: Verified AI for Asset-Backed Securities", home)

# ---------- Results ---------------------------------------------------------------------------
vt = hold_v[["accuracy", "hallucination_rate", "formula_rate", "miss_rate", "correct", "missed", "wrong_value",
             "formula_not_value", "hallucination", "correct_not_found"]].copy()
vt_disp = pd.DataFrame({
    "Version": [VERSIONS[v] for v in vt.index],
    "Accuracy": [pct(x) for x in vt.accuracy],
    "Hallucination": [pct(x) for x in vt.hallucination_rate],
    "Formula, not value": [pct(x) for x in vt.formula_rate],
    "Missed": [pct(x) for x in vt.miss_rate],
    "Input tokens": [f"{int(tokens.get(v, 0)):,}" for v in vt.index],
})
counts = pd.DataFrame({"Version": [VERSIONS[v] for v in vt.index],
                       **{OUTCOME_LABEL[c]: vt[c].astype(int).values for c in
                          ["correct", "correct_not_found", "missed", "wrong_value", "formula_not_value", "hallucination"]}})

ft = hold[hold.level == "field"].pivot(index="field_id", columns="version", values="accuracy")
ft = ft.reindex(fields.field_id)
ft_disp = pd.DataFrame({"Field": fields.set_index("field_id").loc[ft.index, "field_name"].values,
                        "Group": fields.set_index("field_id").loc[ft.index, "group"].values,
                        **{v: [pct(x, 0) for x in ft[v]] for v in VERSIONS}})

ct = hold[hold.level == "credit_tier"]
ct_disp = ct.assign(Version=ct.version.map(VERSIONS), Tier=ct.credit_tier,
                    Deals=(ct.fields // 12).astype(int), Accuracy=ct.accuracy.map(pct),
                    Missed=ct.miss_rate.map(pct))[["Tier", "Version", "Deals", "Accuracy", "Missed"]]

dv = dev_v
results = f"""
All numbers on this page are from the **{n_hold} holdout deals**, which were not used while building the prompts.

## By version

{md_table(vt_disp)}

{bar_chart({k: tokens.get(k, 0) for k in VERSIONS}, "Input tokens sent to the model (holdout)", fmt=lambda x: f"{x / 1e6:.2f}M")}

**Accuracy** = correct / fields the filing actually states. **Hallucination** = a number that does not appear anywhere in the filing.
**Formula, not value** = the model wrote the filing's rule in words ("the lesser of ...") where the answer key has a number.

### Outcome counts

{md_table(counts)}

## By field

{md_table(ft_disp)}

## By credit tier

{md_table(ct_disp)}

## Development deals (tuning set, for reference)

On the {n_dev} development deals, after tuning, all three versions scored {pct(dv.loc['V1'].accuracy)},
{pct(dv.loc['V2'].accuracy)} and {pct(dv.loc['V3'].accuracy)}.
Before tuning, V2 and V3 scored 82%: retrieval was missing the sections that held the answers, which led to two fixes
(the parser was skipping text in some filings, and retrieval now passes 7 sections instead of 5).
"""
write("results.qmd", "Results", results)

# ---------- Error analysis --------------------------------------------------------------------
errs = scored[(scored.split == "holdout") & ~scored.outcome.isin(["correct", "correct_not_found"])].copy()
errs["Field"] = errs.field_id.map(fields.set_index("field_id").field_name)
blocks = []
for outcome in ["formula_not_value", "missed", "wrong_value", "hallucination"]:
    e = errs[errs.outcome == outcome]
    if e.empty:
        continue
    tbl = pd.DataFrame({"Deal": e.deal_id, "Field": e.Field, "Version": e.version,
                        "Model answer": e.raw_value.where(e.raw_value != "", e.value_pred).str.slice(0, 90),
                        "Answer key": e.value_key + " " + e.unit_key,
                        "V3 check": e.verification_status})
    blocks.append(f"### {OUTCOME_LABEL[outcome]} ({len(e)})\n\n{md_table(tbl)}")

errors = f"""
Every holdout answer that was not correct, grouped by type. Of {total_answers} holdout answers,
{len(errs)} were errors.

## What went wrong, in plain words

- **Formula instead of a number.** For the *required* reserve, some filings define the amount as a rule
  ("the lesser of the closing deposit and the note balance"). The model reported that rule; the answer key has the
  dollar amount it works out to at closing. This is a definition problem, not an invented number.
- **Missed.** In V2 and V3 the right section sometimes was not retrieved, so the model honestly said NOT_FOUND.
  In V3, the checker also withheld {len(withheld)} answers it judged unsupported, and {withheld_right} of those were correct.
- **Wrong value.** One reserve deposit (GM Financial) was given in dollars where the key has a percentage of an
  *adjusted* pool balance, so the conversion was 3% off and outside the 2% tolerance.

## Did verification catch anything?

The code check (is the quote really in the filing, and is the number in the quote?) passed
{(scored[(scored.split == 'holdout') & (scored.version == 'V3')].code_check == 'PASS').sum()} of
{(scored[(scored.split == 'holdout') & (scored.version == 'V3')].code_check != '').sum()} answers with a value.
Because the model never invented a number, there was nothing for verification to catch, and its only measurable effect
was withholding correct answers. This is the main evidence against H2.

## All errors

{chr(10).join(blocks)}
"""
write("errors.qmd", "Error analysis", errors)

# ---------- Deal explorer ---------------------------------------------------------------------
link = {r.deal_id: f"https://www.sec.gov/Archives/edgar/data/{r.trust_cik}/{r.accession_number.replace('-', '')}/{r.primary_document}"
        for r in deals.itertuples()}
sections = []
for d in deals.itertuples():
    sd = scored[scored.deal_id == d.deal_id]
    if sd.empty:
        sections.append(f"## {d.trust_name}\n\n*Not scored yet.*\n")
        continue
    rows = []
    for f in fields.itertuples():
        cells = []
        key = sd[(sd.field_id == f.field_id)].head(1)
        kv = key.value_key.iloc[0] + " " + key.unit_key.iloc[0] if len(key) else ""
        for v in VERSIONS:
            r = sd[(sd.field_id == f.field_id) & (sd.version == v)]
            if r.empty:
                cells.append("<td></td>")
                continue
            r = r.iloc[0]
            val = html.escape((r.raw_value or r.value_pred)[:60])
            tip = html.escape(r.source_quote_pred[:300]) if r.source_quote_pred else ""
            extra = f"<br><small>{html.escape(r.verification_status)}</small>" if v == "V3" and r.verification_status else ""
            cells.append(f'<td class="o-{r.outcome}" title="{tip}">{val}{extra}</td>')
        rows.append(f"<tr><td>{html.escape(f.field_name)}</td><td>{html.escape(kv)}</td>{''.join(cells)}</tr>")
    acc = (sd.outcome == "correct").sum() / max((sd.value_key != "NOT_FOUND").sum(), 1)
    sections.append(f"""## {d.trust_name}

{d.credit_tier.title()} · {d.split} · filed {d.filing_date} · [prospectus on EDGAR]({link[d.deal_id]}) · {pct(acc, 0)} of answers correct (all versions)

<table class="deal"><thead><tr><th>Field</th><th>Answer key</th><th>V1</th><th>V2</th><th>V3</th></tr></thead>
<tbody>
{chr(10).join(rows)}
</tbody></table>
""")
explorer = """
Each deal's 12 fields: the hand-checked answer key next to what each version returned.
Green = correct, yellow = missed, orange = wrong value or formula, red = hallucination.
Hover a V3 cell to see the quote the model gave as its source.

""" + "\n".join(sections)
write("explorer.qmd", "Deal explorer", explorer)

# ---------- Method & code ---------------------------------------------------------------------
fd = fields[["field_name", "group", "definition", "unit"]].rename(columns=str.title)
method = f"""
## Pipeline

| Step | Script | What it does |
|---|---|---|
| 1 Acquire | `scripts/01_acquire.py` | Downloads each prospectus (Form 424B5) from SEC EDGAR, at a polite rate |
| 2 Parse | `scripts/02_parse.py` | HTML → clean text; tables become `label \\| value` lines; splits into sections with printed page numbers |
| 3 Extract | `scripts/03_extract.py` | Runs V1, V2 and V3 with Gemini (structured JSON output, temperature 0) |
| 4 Evaluate | `scripts/04_evaluate.py` | Scores every answer against the answer key and writes the metrics |
| 5 Site | `scripts/05_build_site.py` | Builds this website from the saved results (no AI calls) |
| Check | `scripts/check_retrieval.py` | Measures retrieval on its own: was the answer even in the text sent to the model? |

## The three versions

| Version | The model sees | It must return |
|---|---|---|
| V1 Full document | The whole prospectus (≈120k–250k tokens) | Value or NOT_FOUND |
| V2 Retrieval | The 7 sections with the most keyword hits, per field group | Value or NOT_FOUND |
| V3 Retrieval + verification | The same 7 sections | Value **and a verbatim quote**, then a code check and a model check |

**Why keyword retrieval, not embeddings?** It is transparent (you can see exactly why a section was picked), free,
and prospectuses use very standard vocabulary. The separate retrieval check found the answer inside the retrieved text
for 100% of development fields and 88% of holdout fields.

## Answer key

360 rows (12 fields × 30 deals), each with value, printed page and verbatim source quote. The first 10 deals were checked
in full by hand; for the other 20, every value the text search could not locate was found by hand, and a random 25%
of the rest was audited (0 errors in 52 rows). The key was frozen before any model output existed.

## Research rules

- Prompts and retrieval settings were tuned on {n_dev} development deals only, then frozen on 2026-12-07, before the holdout run.
- Every model response is saved, and every call is logged with model, temperature and prompt version.
- Two scoring rules were added and documented: reserve values may be given in dollars or percent (decided before the holdout run),
  and formula answers are labelled separately from hallucinations (decided after; it does not change accuracy).

## Limitations

- {n_hold + n_dev} deals, all 2025 auto ABS prospectuses: results may not carry over to other asset classes or longer, less standardized documents.
- One model (gemini-3.5-flash). A smaller-context or older model could benefit more from retrieval.
- 154 answer-key rows on the added deals were covered by the random audit rather than checked one by one.

## Fields

{md_table(fd)}

Code: [github.com/HammurabiCodes/VeriABS](https://github.com/HammurabiCodes/VeriABS) (private).
"""
write("method.qmd", "Method & code", method)

print(f"Wrote {len(list(SITE.glob('*.qmd')))} pages to {SITE}. Next: cd site && quarto render")
