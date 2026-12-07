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

A "no difference" result is still a valid finding: it would mean the extra steps are not worth their cost.

## Data

Public SEC EDGAR filings only. The prospectus (Form 424B5) of **30 auto ABS deals** issued in 2025, from 15 issuers (16 prime, 13 subprime, 1 near-prime):

| Split | Prime | Subprime |
|---|---|---|
| **Development** (prompts tuned here) | CarMax 2025-1, Honda 2025-1 | Santander Drive 2025-1 |
| **Holdout** (results reported here, 27 deals) | Toyota 2025-A/B, World Omni 2025-A, Hyundai 2025-A/B, Ally 2025-1, Nissan 2025-A, BMW 2025-A, Volkswagen 2025-1, GM Financial 2025-1, CarMax 2025-2, Honda 2025-2, Carvana 2025-P1, Capital One 2025-1 | Santander Drive 2025-2/3/4, Drive 2025-1/2, Exeter 2025-1/2/3/4, Exeter Select 2025-1 (near-prime), Bridgecrest 2025-1/2/3 |

The full list with EDGAR accession numbers is in [`config/deals.csv`](config/deals.csv).
Monthly servicer reports (10-D) and loan-level data (ABS-EE) are stretch goals.

## Fields extracted (12)

Defined precisely, with units and NOT_FOUND rules, in [`config/data_dictionary.csv`](config/data_dictionary.csv).

- **Collateral:** initial pool balance, number of receivables, weighted average FICO, APR, original term, remaining term, average principal balance, share of new vehicles
- **Structure:** initial and target overcollateralization, initial and required reserve account

## Method: three versions, same model

| Version | What the model sees | What it must return |
|---|---|---|
| **V1 Baseline** | The full prospectus text, up to the model's input limit (truncation is recorded) | Each field's value, or `NOT_FOUND` |
| **V2 Retrieval** | Only the top sections for each field group, chosen by keyword matching | Value or `NOT_FOUND` |
| **V3 Retrieval + Verification** | Same sections as V2 | Value **plus a verbatim source quote**, then checked |

**V3 verification runs in two steps:**
1. **Code check (objective, free):** is the quote actually in the filing, and is the number actually in the quote? A made-up quote fails here with certainty.
2. **Model check:** does the quote support this field's definition? → `Supported`, `Ambiguous`, or `Unsupported` (one retry).

**Controls:** same model for all versions, temperature 0, fixed JSON output, every raw response saved, every run logged with model and prompt version.

## Scoring

Each extraction is compared with a human-verified answer key (value, page, verbatim quote, ambiguity flag), after normalizing formats (`1.00%` = `0.01` = `1 percent`).

| Outcome | Meaning |
|---|---|
| Correct | Matches the answer key |
| Wrong value | A value that is in the filing, but the wrong one (e.g. target reserve instead of initial) |
| **Hallucination** | A value that does not appear in the filing at all |
| Missed | `NOT_FOUND` when the value exists |
| Correct NOT_FOUND | `NOT_FOUND` when the value really is absent |
| Formula, not value | The filing's rule written in words ("the lesser of ...") where the key is a number: an error, but not a hallucination |

**Accuracy** is computed only over fields that exist in the filing, so a correct `NOT_FOUND` is never penalized.

**Reserve fields** are defined "as stated: a percentage or a dollar amount", so a reserve value is also correct when it is the same deposit in the other unit (converted through the deal's initial pool balance, within 2%). This rule was set on 2026-12-07 from development results, before any holdout run.

**Formula answers** get their own outcome, `formula_not_value`, because the model quoted the filing's real rule instead of inventing a number. This relabeling was decided on 2026-12-07 after the holdout run; it does not change accuracy, only which error type those rows count as.

## Research rules

1. **Development vs. holdout.** Prompts are tuned on the 3 development deals only, then frozen. Headline results come from the 27 holdout deals.
   **Frozen on 2026-12-07** before the holdout run: prompts v1 (`prompts/`), retrieval settings (top_k_sections 7, max_section_chars 30000, keywords) and the scoring rules.
2. **The data dictionary freezes with the prompts.** Any later change is documented and applied to every deal.
3. **Ambiguity is decided while building the answer key**, before any model output is seen.
4. **Stopping rule.** If a deal cannot be completed in time, the sample is capped at completed deals and this is reported.
5. **Human in the loop.** The system flags fields for analyst review; it does not replace the analyst.

## Project structure

```
VeriABS/
├── config/            deals.csv · data_dictionary.csv · settings.yaml
├── data/
│   ├── raw/           downloaded filings, never edited (not in git)
│   ├── processed/     clean text split into sections
│   └── ground_truth/  answer_key.csv (built by hand)
├── prompts/           versioned prompts for V1, V2, V3
├── scripts/           01_acquire · 02_parse · 03_extract · 04_evaluate
├── output/            raw responses · extractions.csv · metrics.csv · run_log.csv
└── site/              Quarto website (pre-computed results, no live AI calls)
```

Each step reads only files the previous step saved, so a fix in one step never requires re-downloading or re-parsing.

## How to run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # then add SEC_USER_AGENT (your name + email) and GEMINI_API_KEY
python scripts/01_acquire.py                       # download the 30 prospectuses from EDGAR
python scripts/02_parse.py                         # clean text + sections
python scripts/llm.py                              # one-word health check of the Gemini key
python scripts/03_extract.py --split development   # V1/V2/V3 on the 3 tuning deals
python scripts/04_evaluate.py                      # score against the answer key
# after freezing prompts:
python scripts/03_extract.py --split holdout && python scripts/04_evaluate.py
# results website (needs Quarto from quarto.org; no AI calls, no extra Python packages):
python scripts/05_build_site.py && cd site && quarto preview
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
| Dec 7 | Holdout run and scoring (26 of 27 deals; last one pending API spend cap) | 🔄 |
| Dec 7–8 | Quarto website and presentation | 🔄 |
| **Dec 9** | **Presentation** | |
| **Dec 16** | **Final report** | |

## Disclaimer

For research and educational purposes. AI-extracted data may contain errors. Not investment advice. Uses only public SEC filings.
