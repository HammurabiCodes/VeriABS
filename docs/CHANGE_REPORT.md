# VeriABS review: change report (December 7, 2026; updated December 8 after Zaina’s review)

This report lists what changed in the evaluator, the answer key and the claims, what was checked, and what is still missing. **No new API calls were made**: every number below comes from the saved model responses of the December 7 holdout run. The original scorer, key and results are kept unchanged and can still be reproduced.

## 1. Headline numbers, original vs revised (27 holdout deals)

**Updated after the audit on December 8 (section 9).** Floors and caps are now scored alike in every deal, so V1's Carvana 2025-P1 answer ($3,013,911.21, the printed amount the floor is defined by) counts like CarMax's "at least $X". With that, strict scoring and scoring with derived credit give the same counts, so there is one headline. All revised figures are post-hoc: rules and labels were revised after the holdout run and applied to the same saved responses.

| | Original scoring | Revised (headline) | Before the floors and caps rule (Dec 7–8) |
|---|---|---|---|
| Fields the filings disclose | 320 of 324 | 317 of 324 (3 labels became NOT_FOUND) | same |
| V1 full document | 97.5% (312) | **99.7% (316)** | 99.4% (315) |
| V2 retrieval | 97.2% (311) | **99.4% (315)** | 99.4% (315) |
| V3 retrieval + verification | 95.3% (305) | **97.5% (309)** | 97.5% (309) |
| V3 before the gate ("candidate") | not measured | 99.4% (315) | 99.4% (315) |
| Numbers absent from the filing ("hallucinations"), every version | 0 | 0 | 0 |
| Errors in 972 answers | 32 | 11 | 12 |
| V2 − V1 (McNemar p; bootstrap 95% CI) | −0.3 pts (1.00; −1.6 to +0.9) | −0.3 pts, 2 vs 1 (1.00; −1.3 to +0.6) | 0.0 pts, 2 vs 2 (1.00; −1.3 to +1.3) |
| V3 − V2 | −1.9 pts (0.031; −3.1 to −0.6) | −1.9 pts, 6 vs 0 (0.031; −3.2 to −0.6) | same |
| V3 − V1 | −2.2 pts (0.065; −4.1 to −0.3) | −2.2 pts, 8 vs 1 (0.039; −3.8 to −0.6) | −1.9 pts, 8 vs 2 (0.11; −3.8 to 0.0) |
| Extraction input tokens V1 / V2 / V3 | 5.65M / 1.05M / 1.05M | same (81.4% fewer for V2) | |
| Verifier tokens (V3) | not logged | 56,559 input, 183,261 total (recovered from saved responses) | |
| Total tokens V1 / V2 / V3 | not reported | 5.73M / 1.15M / 1.38M | |

No paired comparison passes a Bonferroni bar of 0.05 / 3 = 0.017. McNemar treats the 317 fields as independent; the deal-level bootstrap does not.

The 11 remaining errors are: 6 correct answers withheld by V3's verifier, 4 retrieval misses (World Omni 2025-A initial OC and Honda 2025-2 required reserve, each in V2 and V3), and 1 wrong value (V1, Exeter Select 2025-1 FICO 669 vs 645; the summary page also states a "credit bureau score" of 669).

**All of the accuracy gain comes from changing the answer key after seeing the outputs.** Of the 21 errors resolved, 20 trace to the 7 label corrections (11 formula answers that now match a rule, 9 misses that are now correct NOT_FOUND) and 1 to `key_evidence.csv` (GM Financial dollar reserve). The new scoring rules only relabelled answers that were already correct. Labels were re-examined only where a model disagreed with the key, so the revised accuracy may be optimistic because the post-run review focused on disagreements with the key.

Of the 69 answers whose outcome changed (`output/revised/changes.csv`):
- 42 were rule answers already scored correct, now labelled "correct rule" (no accuracy change; 3 of them development);
- 20 came from the 7 label corrections;
- 6 are V3 answers now counted as "withheld" instead of "missed";
- 1 was a dollar reserve the filing states in both units (GM Financial 2025-1).

## 2. Which conclusions changed, and why

- **Unchanged:** V3 last, V1 and V2 within one answer of each other, H1 not supported, H2 with no observed cases (the evaluator assigned zero responses to its numeric hallucination category), the 81.4% extraction input token saving.
- **Changed: where the errors come from.** The original "formula instead of a number" (11) and "zero read as not stated" (9) errors were mostly definitional. The key or the scorer treated a rule or an unstated zero as a number. Once the key states what each filing actually discloses, those are not model errors.
- **Changed: "structural fields are hard."** The lowest field accuracy went from 78% to 89% (V3, initial reserve, entirely from withheld answers). V1 is 100% on every structural field under the floors and caps rule (96% on the required reserve before it).
- **Changed: credit tier.** "Subprime filings were easier" no longer holds. V1 is 100% on prime and subprime alike (under the floors and caps rule), and V3's withheld answers are all on subprime deals. The verifier's different verdicts on similar reserve-floor language (section 9) are one visible factor; with 12 to 14 deals per tier, filing style is not ruled out and the pattern is not conclusive.
- **Changed: V3 vs V1.** p = 0.039 (8 vs 1; before the floors and caps rule 0.11); originally 0.065. None is below the Bonferroni bar, so I describe it as a small, consistent loss, not a firm result.
- **New: H2's only effect is the gate.** V2 and V3 had the same aggregate accuracy before the gate, at 315/317. The gate then withheld six candidates that matched the key.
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
- **The 52-row audit.** 52 sampled rows were marked reviewed and their recorded values were unchanged from the draft. **There is no separate audit log**; the workbook is the only record.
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
- **For future runs**, `scripts/llm.py` and `scripts/03_extract.py` now log verifier calls, thinking tokens, total tokens and latency to `output/run_log_v2.csv`. This was added but not yet exercised on a live call: in the cache-only re-run latency is blank. Prompts and cache keys are unchanged.

## 6. Files changed

**New**
- `scripts/scoring.py`, `config/scoring_rules.csv`, `scripts/06_compare.py`, `scripts/token_accounting.py`, `scripts/find_evidence.py`, `scripts/demo_walkthrough.py`
- `scripts/legacy/04_evaluate_original.py`: the original scorer, writing to `output/original/`
- `tests/test_scoring.py`: 18 tests (17 before the walkthrough test); `tests/test_pipeline.py`: 12 more (section 9)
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

- `python -m pytest tests -q`: 18 passed on December 7 (30 after section 9). They cover 583.35 ≠ 58,335, −1 ≠ 1, subtraction ≠ addition, formula bases, the fraction rule, the Toyota stated / rule / derived cases, other units, the dollar tolerance, zero vs absent vs missed vs withheld, evidence dates, validation, and the walkthrough output. Three tests show that the legacy scorer had each bug.
- `python scripts/legacy/04_evaluate_original.py` reproduces the original metrics exactly.
- `python scripts/04_evaluate.py`, `06_compare.py` and `token_accounting.py` run with no API calls.
- `python scripts/05_build_site.py` writes 6 pages, then `quarto render` builds them without errors. I checked all pages and the navigation in a browser.
- All 30 EDGAR filing links on the site return HTTP 200.
- `python scripts/demo_walkthrough.py` matches `examples/toyota_2025a/expected_output.txt`.

## 8. Missing evidence and what I need from you

Resolved on December 8:
- **Label corrections:** Zaina confirmed all seven against the SEC prospectuses (recorded in `label_corrections.csv` and `key_evidence.csv`). The Toyota and BMW rules now keep the payment timing ("after giving effect to all payments of principal on that payment date"), and the Carvana rule is recorded as a floor. Its dollar amount first counted only with derived credit; section 9 changes that.
- **Numbers for Dec 9:** the revised slides lead with strict scores, with derived credit and the original scores in the footnote and the rescore labelled post-hoc. The cost slide now describes the grouping as one 12-field call versus two calls covering eight collateral fields and four structural fields (the earlier "two calls of 6" was wrong, and was fixed in the README, site and report too). The error slide labels its 11 as the count with derived credit (12 strict). *(Historical: those counts describe the Dec 8 revision; in the final rescore after the floors and caps rule, the count is 11 under both treatments.)*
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

## 9. Audit fixes (December 8, evening)

An independent audit of PR 2 (39 items) found that every headline number reproduces, and listed wording, labelling and reproducibility problems. Fixed here, with no new API calls:

- **Floors and caps scored alike (audit item 21, decided after the results were seen).** Carvana's "not less than the initial deposit" was a rule whose printed dollar amount got no strict credit, while CarMax's and Capital One's "at least $X" were stated values. Now, when a reserve is defined as "at least" or "the lesser of" an amount the filing prints, both the amount and the rule count (`key_evidence.csv` stated forms for Carvana, Toyota 2025-A/B and BMW 2025-A; `scoring.classify`). Only one outcome changes: V1's Carvana answer, so V1 is 316/317. When the key is a stated number, an answer counts if its first number is that value, even written as a rule (nine holdout answers, for example Ally's "lesser of at least 0.25% ..."); this policy is now written down and tested.
- **A fresh clone no longer changes results silently.** `04_evaluate.filing_numbers` stops with a message when a filing is missing (before, it used an empty set and V1's wrong FICO became a "hallucination"); `token_accounting.py` checks its inputs first. The parsed filings and saved responses are published as `veriabs-data.zip` on the GitHub release.
- **Tests: 18 → 30.** `tests/test_pipeline.py` covers the floors rule, the stated-key policy, `build_key` (corrections applied, stale ones rejected), `summarize`, McNemar and the deal bootstrap, the two missing-data guards, the headline counts in `scored.csv`, and a full re-score of the saved answers that must reproduce `scored.csv` exactly (skipped when the data archive is absent). A GitHub Action runs the tests on every push.
- **Evidence log checked by script.** `scripts/check_key_evidence.py` confirms that every stated number in 72 of the 73 `key_evidence.csv` rows appears in its filing; the 73rd is BMW's rule, a paraphrase Zaina confirmed by hand. This checks the numbers exist, not that they belong to the field, so 66 rows remain unconfirmed by a person and the report says so.
- **Report built from the outputs.** `report/revise_report.py` now reads every number from `output/revised/` and stops if the results no longer match its wording. The report also now states: the gain comes from post-hoc key changes; the one-sided label review; that six of the seven later corrections were in rows marked reviewed (a count from targeted follow-up, not an estimated error rate); the 52-row audit as the workbook records it (all 52 sampled rows marked reviewed, recorded values unchanged from the draft, no separate audit log); the verifier's inconsistent verdicts; why "zero hallucinations" is a low bar; McNemar's independence assumption; the 1,000,000-character limit; where the data archive is. `build.js` is superseded by `revise_report.py`.
- **Wording.** "Better spent on field definitions than on verification layers" became "precise definitions matter at least as much as verification layers", because only the key changed, not the model's answers. "None invented" became "no number absent from the filing; one quote was stitched from two passages".
- **Site and slides** use the same numbers (`scripts/05_build_site.py`, `presentation/deck_revised/`).

Still open: 66 of 73 evidence rows are not confirmed by a person; the hosted site and repository visibility are Zaina's decision; PR 2 is not merged.
