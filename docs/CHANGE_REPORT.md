# VeriABS review: change report (December 7, 2026; updated December 8 after Zaina’s review)

This report lists what changed in the evaluator, the answer key and the claims, what was checked, and what is still missing. **No new API calls were made**: every number below comes from the saved model responses of the December 7 holdout run. The original scorer, key and results are kept unchanged and can still be reproduced.

## 1. Headline numbers, original vs revised (27 holdout deals)

**Headline = revised strict scoring** (stated values and rules only). Derived credit is a sensitivity check that changes one answer: V1's Carvana 2025-P1 required reserve, given as its $3,013,911.21 minimum where the filing defines a floor. All revised figures are post-hoc: rules and labels were revised after the holdout run and applied to the same saved responses.

| | Original scoring | Revised strict (headline) | Revised with derived credit |
|---|---|---|---|
| Fields the filings disclose | 320 of 324 | 317 of 324 (3 labels became NOT_FOUND) | same |
| V1 full document | 97.5% (312) | **99.4% (315)** | 99.7% (316) |
| V2 retrieval | 97.2% (311) | **99.4% (315)** | 99.4% (315) |
| V3 retrieval + verification | 95.3% (305) | **97.5% (309)** | 97.5% (309) |
| V3 before the gate ("candidate") | not measured | 99.4% (315) | 99.4% (315) |
| Numeric hallucinations (filing-wide rule), every version | 0 | 0 | 0 |
| Errors in 972 answers | 32 | 12 | 11 |
| V2 − V1 (McNemar p; bootstrap 95% CI) | −0.3 pts (1.00; −1.6 to +0.9) | 0.0 pts, 2 vs 2 (1.00; −1.3 to +1.3) | −0.3 pts (1.00; −1.3 to +0.6) |
| V3 − V2 | −1.9 pts (0.031; −3.1 to −0.6) | −1.9 pts, 6 vs 0 (0.031; −3.2 to −0.6) | same |
| V3 − V1 | −2.2 pts (0.065; −4.1 to −0.3) | −1.9 pts, 8 vs 2 (0.11; −3.8 to 0.0) | −2.2 pts, 8 vs 1 (0.039; −3.8 to −0.6) |
| Extraction input tokens V1 / V2 / V3 | 5.65M / 1.05M / 1.05M | same (81.4% fewer for V2) |
| Verifier tokens (V3) | not logged | 56,559 input, 183,261 total (recovered from saved responses) |
| Total tokens V1 / V2 / V3 | not reported | 5.73M / 1.15M / 1.38M |

No paired comparison passes a Bonferroni bar of 0.05 / 3 = 0.017.

Under strict scoring the 12 remaining errors are V1's Carvana reserve floor plus the 11 below. With derived credit, the 11 remaining errors are: 6 correct answers withheld by V3's verifier, 4 retrieval misses (World Omni 2025-A initial OC and Honda 2025-2 required reserve, each in V2 and V3), and 1 wrong value (V1, Exeter Select 2025-1 FICO 669 vs 645).

Of the 70 answers whose outcome changed (`output/revised/changes.csv`):
- 42 were rule answers already scored correct, now labelled "correct rule" (no accuracy change; 3 of them development);
- 21 came from the 7 label corrections;
- 6 are V3 answers now counted as "withheld" instead of "missed";
- 1 was a dollar reserve the filing states in both units (GM Financial 2025-1).

## 2. Which conclusions changed, and why

- **Unchanged:** V3 last, V1 and V2 tied or nearly tied (exactly tied under strict scoring), H1 not supported, H2 not supported, zero hallucinations, the 81% token saving.
- **Changed: where the errors come from.** The original "formula instead of a number" (11) and "zero read as not stated" (9) errors were mostly definitional. The key or the scorer treated a rule or an unstated zero as a number. Once the key states what each filing actually discloses, those are not model errors.
- **Changed: "structural fields are hard."** The lowest field accuracy went from 78% to 89% (V3, initial reserve, entirely from withheld answers). V1 is 100% on every structural field.
- **Changed: credit tier.** "Subprime filings were easier" no longer holds. V1 is 100% on prime and subprime alike, and V3's withheld answers are all on subprime deals.
- **Changed: V3 vs V1.** Under strict scoring p = 0.11 (bootstrap upper bound 0.0); with derived credit 0.039; originally 0.065. None is below the Bonferroni bar, so I describe it as a small, consistent loss, not a firm result.
- **New: H2's only effect is the gate.** V3's candidate answers are exactly as accurate as V2's, so asking for quotes did not change accuracy. The loss comes entirely from the gate withholding correct answers.
- **New caveats stated everywhere:**
  - V1 vs V2 changes both the context and the field grouping.
  - V3 adds both quotes and a gate.
  - All three development issuers (CarMax, Honda, Santander Drive) also appear in the holdout.
  - Time savings are a hypothesis; nothing was timed.

## 3. Evaluator changes (`scripts/04_evaluate.py`, `scripts/scoring.py`, `config/scoring_rules.csv`)

- **Field-specific rules:**
  - counts must be exact integers;
  - dollars within $1;
  - percents within 0.005 points;
  - signs are kept;
  - a fraction is read as a percent only for percent fields and only when the answer has no "%".
- **Reserves:**
  - an answer in the other unit counts only if the filing states that form for the same fact (`data/ground_truth/key_evidence.csv`, with accession, section, page and table);
  - a conversion through the filing's own denominator is reported as "correct, derived";
  - the old 2% slack is gone.
- **Formulas** are compared by operator (sum, max, min, difference, floor) and components (percent plus base, or a reference to the closing deposit or the note balance), not by shared numbers. A subtraction no longer matches an addition. Since December 8 the note balance also carries its timing: the check catches explicit timing conflicts: before versus after that payment date's principal payments is a different rule when both texts state it (`tests/test_scoring.py`); an answer that omits the timing is not penalized. Rescoring with this check changed no saved outcome (every rule answer the models gave says "after", as the filings do).
- **Outcomes:**
  - right: correct, correct rule, correct derived, correct NOT_FOUND;
  - wrong: missed, withheld, formula not value, wrong rule, wrong value, value for absent field, hallucination.
  - An explicit zero is a stated value, an absent disclosure is NOT_FOUND, a model miss is "missed", and a verifier rejection is "withheld".
- **V3 scoring:** V3 is scored twice, once on the candidate (before the gate) and once on the final answer. `output/revised/verifier.csv` reports accepted / flagged / withheld counts and how often each was right.
  - Holdout: accepted 215, flagged 94, withheld 6, no candidate 9.
  - Every withheld answer matched the key.
  - A separate evidence rule (the quote names the field and its date) passes 292 of the 309 answers V3 kept.
- **Validation runs first.** It checks for one row per deal × field × version and stops on duplicates. Result: 1,080 rows, 0 missing, 0 duplicate (`output/revised/validation.txt`).
- **Toyota 2025-A worked example:**
  - The **stated value** is the closing deposit, $4,750,000.00 (about 0.25%).
  - The **disclosed formula** for the payment-date requirement is "the lesser of (a) the amount deposited on the closing date and (b) the note balance".
  - The **derived value** is the $4.75M that the rule gives at closing.
  - See `examples/toyota_2025a/` and the website's Walkthrough page.

## 4. Answer key

- **Counts confirmed.** 360 rows: 206 reviewed, 154 not sampled, 23 ambiguous. The review workbook matches `answer_key.csv` cell for cell.
- **The 52-row audit.** All 52 rows are marked reviewed, and none of their values differ from the draft, so the audit found 0 errors. **There is no separate audit log**; the workbook is the only record.
- **Seven label corrections** (`data/ground_truth/label_corrections.csv`) were made after seeing the model outputs. Each is applied to all versions and disclosed as post-hoc.
  - Toyota 2025-A and 2025-B initial OC: 0.00 → NOT_FOUND. The filing states it only as $0.00, and the dictionary asks for a percent.
  - Carvana 2025-P1 share of new vehicles: 0.00 → NOT_FOUND. The filing does not state it.
  - Required reserve → the filing's rule for Toyota 2025-A and 2025-B, BMW 2025-A, and Carvana 2025-P1. The old BMW value came from the weighted-average-life modelling assumptions.
- **29 spot checks** against the parsed 424B5s (`data/ground_truth/spot_checks.csv`), each with accession, section, printed page, table header and result. Explicit zeros (World Omni, Carvana and Capital One initial OC) and absent disclosures (Honda 2025-1/2 OC, Nissan 2025-A and Volkswagen 2025-1 target OC) are recorded in `key_evidence.csv`.
- **Scope:** 424B5 prospectuses only. 10-D and ABS-EE are named as future extensions in the README, report and site.

## 5. Token accounting

`scripts/token_accounting.py` rebuilds every prompt, finds its saved response and reads the usage. Every call was found in the cache, so no API call was needed.

- `output/revised/token_usage.csv` (by split, version and call type) and `token_calls.csv` (per call) label what was measured:
  - extraction input, output and thinking tokens;
  - verifier tokens;
  - totals.
- Latency is "not recorded" and cost is "not computed (no billing export)".
- **For future runs**, `scripts/llm.py` and `scripts/03_extract.py` now log verifier calls, thinking tokens, total tokens and latency to `output/run_log_v2.csv`. Prompts and cache keys are unchanged.

## 6. Files changed

**New**
- `scripts/scoring.py`, `config/scoring_rules.csv`, `scripts/06_compare.py`, `scripts/token_accounting.py`, `scripts/find_evidence.py`, `scripts/demo_walkthrough.py`
- `scripts/legacy/04_evaluate_original.py`: the original scorer, writing to `output/original/`
- `tests/test_scoring.py`: 17 tests
- `data/ground_truth/key_evidence.csv`, `label_corrections.csv`, `spot_checks.csv`
- `examples/toyota_2025a/`: offline example with expected output
- `output/original/`: the original scored results; `output/revised/`: the revised results, comparison, changes, stats, verifier, validation, key audit and tokens
- `site/walkthrough.qmd`
- `presentation/deck_revised/`: revised slides
- `report/revise_report.py`, which writes `report/VeriABS_Final_Report_revised.docx`
- `docs/CHANGE_REPORT.md`

**Edited**
- `scripts/04_evaluate.py` (rewritten), `scripts/05_build_site.py`, `scripts/03_extract.py`, `scripts/llm.py`
- `README.md`, `requirements.txt` (adds openpyxl and pytest)
- the site pages and `site/styles.css`

**Unchanged on purpose**
- `data/ground_truth/answer_key.csv`: corrections are applied on top of it, never in place.
- The data dictionary and prompts, so the saved responses stay valid.
- `output/scored.csv` and `output/metrics.csv`.
- The original report .docx and the original 14-slide deck.
- Site deployment and repo visibility.

## 7. Checks run

- `python -m pytest tests -q`: 17 passed. They cover 583.35 ≠ 58,335, −1 ≠ 1, subtraction ≠ addition, formula bases, the fraction rule, the Toyota stated / rule / derived cases, other units, the dollar tolerance, zero vs absent vs missed vs withheld, evidence dates, validation, and the walkthrough output. Three tests show that the legacy scorer had each bug.
- `python scripts/legacy/04_evaluate_original.py` reproduces the original metrics exactly.
- `python scripts/04_evaluate.py`, `06_compare.py` and `token_accounting.py` run with no API calls.
- `python scripts/05_build_site.py` writes 6 pages, then `quarto render` builds them without errors. I checked all pages and the navigation in a browser.
- All 30 EDGAR filing links on the site return HTTP 200.
- `python scripts/demo_walkthrough.py` matches `examples/toyota_2025a/expected_output.txt`.

## 8. Missing evidence and what I need from you

Resolved on December 8:
- **Label corrections:** Zaina confirmed all seven against the SEC prospectuses (recorded in `label_corrections.csv` and `key_evidence.csv`). The Toyota and BMW rules now keep the payment timing ("after giving effect to all payments of principal on that payment date"), and the Carvana rule is recorded as a floor whose dollar amount counts only with derived credit. Rescoring with this wording changes no outcome.
- **Numbers for Dec 9:** the revised slides lead with strict scores, with derived credit and the original scores in the footnote and the rescore labelled post-hoc. The cost slide now describes the grouping as one 12-field call versus two calls covering eight collateral fields and four structural fields (the earlier "two calls of 6" was wrong, and was fixed in the README, site and report too). The error slide labels its 11 as the count with derived credit (12 strict).
- **Report:** strict scores first everywhere, the audit described as documented, the verification claim narrowed, and the reproducibility statement corrected (see `report/revise_report.py`).

Still open:
1. **Layout.** The revised slides are HTML replacements; the assembled deck was not available here for a layout check. The error slide gained one line.
2. **Final Word pass on the revised report.** `report/VeriABS_Final_Report_revised.docx` was made from your .docx with python-docx. The report's build script (`build.js`) needs Node, which is not installed here, so `build.js` itself was not updated.
3. **The 52-row audit has no log of its own.** If you have notes from it, add them; otherwise the report says the workbook is the only record.
4. **Not measured:** latency, dollar cost and analyst time savings. The report calls time savings a hypothesis.
5. **Not in git:**
   - `data/processed/` (42 MB, needed for the hallucination check) and `output/raw_responses/` (33 MB, needed for token accounting) are untracked, as before. The report now says they are retained separately, outside the repository.
   - The report .docx files are untracked, as the original was.
6. **Decision changed.** The earlier rules (reserves in either $ or % with 2% slack, and a "formula, not value" category) are replaced by the rules in section 3. The original results remain available for comparison.
