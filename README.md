# VeriABS: Verified AI for Asset-Backed Securities

**Does retrieval and source verification improve the accuracy and reliability of generative AI extraction from auto asset-backed securities (ABS) disclosures?**

Auto ABS prospectuses run to hundreds of pages, and the numbers an analyst needs (pool FICO, APR, credit enhancement) sit in a handful of tables. Large language models can read these documents, but they can also return a confident number that is not in the filing. VeriABS measures how much two simple controls, *finding the right section first* and *making the model quote its source and checking that quote*, reduce those errors.

> Final project for *Generative AI and Textual Analysis in Finance*, MS in Business Analytics (Fintech track), Rutgers University. Built by Zaina Tamimi.

---

## Hypotheses

| | Hypothesis | Test |
|---|---|---|
| **H1** | Retrieving the relevant section before extraction improves accuracy. | Accuracy of V2 vs. V1 |
| **H2** | Requiring a source quote that is checked against the filing reduces hallucinated values. | Hallucination rate of V3 vs. V2 |

**Descriptive question:** which fields are hardest for the model to extract (simple pool statistics vs. structural terms such as reserve accounts and overcollateralization)?

A "no difference" result is still a valid finding: it would mean the extra steps did not measurably improve accuracy. (In the event, retrieval used 81.4% fewer extraction input tokens with one fewer correct answer; dollar cost, latency and analyst time were not measured.)

## Data

Public SEC EDGAR filings only. The prospectus (Form 424B5) of **30 auto ABS deals** issued in 2025, from 15 issuers (16 prime, 13 subprime, 1 near-prime):

| Split | Prime | Subprime |
|---|---|---|
| **Development** (prompts tuned here) | CarMax 2025-1, Honda 2025-1 | Santander Drive 2025-1 |
| **Holdout** (results reported here, 27 deals) | Toyota 2025-A/B, World Omni 2025-A, Hyundai 2025-A/B, Ally 2025-1, Nissan 2025-A, BMW 2025-A, Volkswagen 2025-1, GM Financial 2025-1, CarMax 2025-2, Honda 2025-2, Carvana 2025-P1, Capital One 2025-1 | Santander Drive 2025-2/3/4, Drive 2025-1/2, Exeter 2025-1/2/3/4, Exeter Select 2025-1 (near-prime), Bridgecrest 2025-1/2/3 |

The full list with EDGAR accession numbers is in [`config/deals.csv`](config/deals.csv).

**Scope:** the benchmark evaluates **deal-level prospectuses (Form 424B5)** only. Monthly servicer reports (10-D: delinquencies, losses) and loan-level data (ABS-EE) are future extensions and are not part of the results.
The three development issuers (CarMax, Honda, Santander) also have deals in the holdout, so the holdout tests new deals, not unseen issuers.

## Fields extracted (12)

Defined precisely, with units and NOT_FOUND rules, in [`config/data_dictionary.csv`](config/data_dictionary.csv).

- **Collateral:** initial pool balance, number of receivables, weighted average FICO, APR, original term, remaining term, average principal balance, share of new vehicles
- **Structure:** initial and target overcollateralization, initial and required reserve account

## Method: three versions, same model

| Version | What the model sees | What it must return |
|---|---|---|
| **V1 Baseline** | The full prospectus text, up to 1,000,000 characters (truncation is recorded; the longest filing, Carvana 2025-P1, is 997,702 characters, so none was cut) | Each field's value, or `NOT_FOUND` |
| **V2 Retrieval** | Only the top sections for each field group, chosen by keyword matching | Value or `NOT_FOUND` |
| **V3 Retrieval + Verification** | Same sections as V2 | Value **plus a verbatim source quote**, then checked |

**V3 verification runs in two steps:**
1. **Code check (objective, free):** is the quote actually in the filing, and is the number actually in the quote? A made-up quote fails here with certainty.
2. **Model check:** does the quote support this field's definition? → `Supported`, `Ambiguous`, or `Unsupported` (one retry).

**What each comparison changes.** V1 → V2 changes two things at once: the text the model sees (whole document vs retrieved sections) *and* the grouping (one 12-field call vs two calls covering eight collateral fields and four structural fields). V2 → V3 also changes two things: the model must write a quote, *and* a verification gate can withhold the answer. V3 is therefore scored twice, before and after the gate, to separate the two.

**Controls:** same model for all versions, temperature 0, fixed JSON output, every raw response saved, every run logged with model and prompt version.

## Scoring (rules revised 7 December 2026 after the holdout run; floors and caps rule and timing check added 8 December)

Each extraction is compared with the answer key using the rules in [`scripts/scoring.py`](scripts/scoring.py) and [`config/scoring_rules.csv`](config/scoring_rules.csv). Every key fact has a type: a **stated value**, a **disclosed rule** (for example "the lesser of the closing deposit and the note balance"), **derivable only** (for example "$0.00" when the field is a percentage), or **not disclosed**.

| Outcome | Meaning |
|---|---|
| Correct | The value the filing states for this field and date, in any form the filing states it |
| Correct (rule) | The filing's own rule, with the same operator and components |
| Correct (derived) | An amount worked out from stated inputs, reported separately |
| Correct NOT_FOUND | `NOT_FOUND`, and the filing does not state the value |
| Missed | `NOT_FOUND` although the filing states it (a model miss) |
| Withheld | V3 only: the model found a value, but the verifier withheld it |
| Wrong value / wrong rule / formula, not value | A real filing number or rule that is not this field's |
| **Hallucination** | A number that appears nowhere in the filing (exact match after formatting, sign kept) |

**Accuracy** = correct + correct rule, over the fields the filing discloses. **Accuracy with derived credit** also counts correct derived amounts; on the holdout it gives the same counts, because no answer is derived-only.

**Floors and caps are scored alike in every deal.** When a reserve is defined as "at least" or "the lesser of" an amount the filing prints, both the printed amount and the rule count as correct: CarMax 2025-2's "at least $3,526,448.55" and Carvana 2025-P1's "not less than the initial deposit" ($3,013,911.21) are treated the same way. When the key is a stated number, an answer counts if its **first number** is that value, even when the answer writes out the filing's rule (for example Ally 2025-1's "lesser of at least 0.25% ... and the notes"). Both rules are tested in `tests/test_pipeline.py`. This was decided on 2026-12-08, after the results were seen; under the earlier Carvana label V1 had 315/317, tied with V2.

**Hallucination is a low bar.** It means a number that appears nowhere in the filing, and it is checked only for answers that earned no credit. A number found elsewhere in the filing can still be wrong for the requested field; such an answer is counted as a wrong value, never a hallucination. Field-specific tolerances: counts must be whole and exact, dollars within $1, percentages within 0.005 points; decimals become percentages only for percent fields, only for a bare fraction; signs are kept.

**What changed, and when.** On 2026-12-07, before the holdout run, reserve values were accepted in either unit after converting through the unadjusted pool balance with 2% slack. After the holdout run (also 2026-12-07) formula answers were relabelled "formula, not value". A later revision, **also on 2026-12-07 and after the holdout results were seen,** replaces both: the other unit counts only if the filing states it for the same fact (`data/ground_truth/key_evidence.csv`), conversions through the filing's own denominator are reported as derived, and formulas are compared by the implemented operator and operand checks (including explicit timing conflicts: a note balance measured before vs after that payment date's principal payments; an answer that leaves timing unspecified is not penalized). Seven answer-key labels were corrected after seeing the outputs, each logged with its source ([`label_corrections.csv`](data/ground_truth/label_corrections.csv)). The original scorer and its results are kept in [`scripts/legacy/`](scripts/legacy/) and [`output/original/`](output/original/).

## Results (27 holdout deals, revised scoring, post-hoc)

These rescore the same saved answers with the field rules and seven label corrections introduced after the holdout run.

| Version | Right / disclosed | Accuracy | Missed | Withheld | Wrong value | Hallucination | Extraction input tokens | Total tokens* |
|---|---|---|---|---|---|---|---|---|
| V1 Full document | 316/317 | 99.7% | 0 | 0 | 1 | 0 | 5,645,815 | 5,730,095 |
| V2 Retrieval | 315/317 | 99.4% | 2 | 0 | 0 | 0 | 1,049,020 | 1,146,319 |
| V3 Retrieval + verification | 309/317 | 97.5% | 2 | 6 | 0 | 0 | 1,051,774 (+56,559 verifier) | 1,377,286 |
| V3 before the verifier | 315/317 | 99.4% | 2 | 0 | 0 | 0 | | |

**All of the gain over the original scoring comes from changing the answer key after seeing the outputs:** of the 21 errors resolved, 20 trace to the seven label corrections and 1 to the evidence log. The model's answers did not change. Labels were re-examined only where a model disagreed with the key, so the revised accuracy may be optimistic because the post-run review focused on disagreements with the key.

\*Total tokens include thinking tokens and V3's verifier calls, recovered from the saved responses (`scripts/token_accounting.py`); the original run log left both out. Latency and dollar cost were not measured.

- **H1 not supported in this sample:** V1 316, V2 315 (2 vs 1 disagreements, McNemar p = 1.00, deal bootstrap −1.3 to +0.6 points); V2 used 81.4% fewer logged extraction input tokens (80.0% fewer total tokens).
- **H2: no observed cases under the implemented metric.** The evaluator assigned zero responses to its numeric hallucination category, so there was nothing to remove. (The filing-wide check runs only on answers that earned no credit; when an answer receives credit through the numeric-match route, the scorer checks its first number and not later ones.) The gate withheld 6 candidates that matched the key (V3 vs V2: 6 vs 0 disagreements, p = 0.031; V3 vs V1: 8 vs 1, p = 0.039; with three comparisons, none below 0.05/3). At temperature 0 the verifier also issued different verdicts on similar supporting excerpts (similar "not less than" reserve-floor language was accepted, flagged or rejected depending on the deal).
- Zero numeric hallucinations does not mean every quote supports its field. 292 of the 309 answers V3 kept pass an automated quote check that looks for number, field and date cues.
- **Scorer sensitivity (follow-up work, post-hoc):** a stricter scorer applied to the same saved outputs gives V1 314, V2 313 and V3 306 of 317. The ranking is unchanged, but V3 vs V2 (7 vs 0, McNemar p = 0.016) falls below the 0.05/3 threshold. The outputs are on a follow-up branch, not on `main`: [`output/strict/` at commit 5456b7f](https://github.com/HammurabiCodes/VeriABS/tree/5456b7f5c132e52cb3f2946f2492034439b56ad5/output/strict). See the report, Section 8.

**Original benchmark, kept for comparison:** V1 312/320 (97.5%), V2 311/320 (97.2%), V3 305/320 (95.3%). The ranking is unchanged. What changed is the reading of the errors: most original "structural" errors were rules, zeros and dollar/percent forms the scorer or the key handled differently from the filing, not misreadings. Full comparison: [`output/revised/comparison.csv`](output/revised/comparison.csv), every changed answer: [`output/revised/changes.csv`](output/revised/changes.csv), report: [`docs/CHANGE_REPORT.md`](docs/CHANGE_REPORT.md).

## Research rules

1. **Development vs. holdout.** Prompts are tuned on the 3 development deals only, then frozen. Headline results come from the 27 holdout deals.
   **Frozen on 2026-12-07** before the holdout run: prompts v1 (`prompts/`), retrieval settings (top_k_sections 7, max_section_chars 30000, keywords) and the scoring rules. The prompts and retrieval settings never changed afterwards; the scoring rules and seven key labels did (see Scoring).
2. **The data dictionary freezes with the prompts.** Any later change is documented and applied to every deal.
3. **Ambiguity is decided while building the answer key**, before any model output is seen. Corrections made later (2026-12-07, after the holdout run) are logged with source and reason, applied to every version, and disclosed as post-hoc.
4. **Stopping rule.** If a deal cannot be completed in time, the sample is capped at completed deals and this is reported.
5. **Human in the loop.** The system flags fields for analyst review; it does not replace the analyst.

## Project structure

```
VeriABS/
├── config/            deals.csv · data_dictionary.csv · settings.yaml
├── data/
│   ├── raw/           downloaded filings, never edited (not in git)
│   ├── processed/     clean text split into sections (not in git: see Data archive)
│   └── ground_truth/  answer_key.csv (frozen) · label_corrections.csv · key_evidence.csv · spot_checks.csv
├── prompts/           versioned prompts for V1, V2, V3
├── scripts/           01_acquire · 02_parse · 03_extract · 04_evaluate (+ scoring.py) · 05_build_site · 06_compare
│                      token_accounting · check_key_evidence · find_evidence · demo_walkthrough · legacy/04_evaluate_original
├── report/            revise_report.py builds the report .docx from output/revised/
├── tests/             scoring rules, key building, metrics, paired tests, missing-data guards, headline counts
├── examples/          toyota_2025a: offline walkthrough with expected output
├── output/            extractions.csv · run_log.csv · original/ (first benchmark) · revised/ (current results)
│                      raw_responses/ (saved model responses, not in git: see Data archive)
└── site/              Quarto website (pre-computed results, no live AI calls)
```

Each step reads only files the previous step saved, so a fix in one step never requires re-downloading or re-parsing.

### Data archive (needed to reproduce the results)

`data/processed/` (parsed filings, 42 MB) and `output/raw_responses/` (every saved Gemini response, 33 MB) are too large for git. They are attached to the repository's GitHub release as **`veriabs-data.zip`**; unzip it in the project folder. With them, every step from parsing to the headline re-runs offline: `03_extract.py` serves all 498 calls from the saved responses and makes no API call. Without them, `04_evaluate.py` and `token_accounting.py` stop with a message instead of producing different numbers (a missing filing would otherwise turn a wrong value into a "hallucination").

**Run log totals.** `output/run_log.csv` has six rows for Exeter Select 2025-1 marked `cached = True` (re-runs served from the cache). Drop those rows before summing tokens; `token_accounting.py` does this by counting each saved response once.

## How to run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add SEC_USER_AGENT (your name + email) and GEMINI_API_KEY
python scripts/01_acquire.py                       # download the 30 prospectuses from EDGAR
python scripts/02_parse.py                         # clean text + sections
python scripts/llm.py                              # one-word health check of the Gemini key
python scripts/03_extract.py --split development   # V1/V2/V3 on the 3 tuning deals
python scripts/04_evaluate.py                      # score against the answer key (writes output/revised/)
# after freezing prompts:
python scripts/03_extract.py --split holdout && python scripts/04_evaluate.py
python scripts/06_compare.py                       # original vs revised scoring, paired tests
python scripts/token_accounting.py                 # token usage per call, verifier included
python scripts/check_key_evidence.py               # checks the evidence log against the filings
python scripts/legacy/04_evaluate_original.py      # re-create the original benchmark (output/original/)
python -m pytest tests -q                          # 30 tests (pip install pytest); also run on every push
python report/revise_report.py                     # rebuild the report .docx from the outputs
# results website (needs Quarto from quarto.org; no AI calls, no extra Python packages):
python scripts/05_build_site.py && cd site && quarto preview
```

**Offline example (no API key, no network, no downloads):**

```bash
python scripts/demo_walkthrough.py     # Toyota 2025-A: disclosure -> evidence -> answer -> review decision
python scripts/demo_walkthrough.py > /tmp/walk.txt && diff /tmp/walk.txt examples/toyota_2025a/expected_output.txt
```

Model: `gemini-3.5-flash`, temperature 0, for all three versions (`config/settings.yaml`).
Prompts are plain text files in `prompts/`, so every word the model sees is visible and versioned.

## Timeline

| Date | Milestone | Status |
|---|---|---|
| Dec 2 | Repository, deal list, data dictionary, downloader | ✅ |
| Dec 3 | Parse filings into sections | ✅ |
| Dec 3–7 | Answer key for 30 deals, verified and frozen | ✅ |
| Dec 7 | V1/V2/V3 built and tuned on development deals; prompts frozen | ✅ |
| Dec 7 | Holdout run and scoring (27 of 27 deals) | ✅ |
| Dec 7–8 | Quarto website and presentation | ✅ |
| Dec 7 (after the holdout run) | Scoring review: field rules, label corrections, rescoring of saved outputs (no new API calls) | ✅ |
| Dec 8 | Audit fixes: floors and caps rule, missing-data guards, more tests, report built from the outputs | ✅ |
| **Dec 9** | **Presentation** | |
| **Dec 16** | **Final report** | |

## Disclaimer

For research and educational purposes. AI-extracted data may contain errors. Not investment advice. Uses only public SEC filings.
