"""
Make report/VeriABS_Final_Report_revised.docx from report/VeriABS_Final_Report.docx with the revised
scoring (output/revised/). The original .docx is never modified.

    python report/revise_report.py

Each replaced paragraph keeps its first run's formatting (bold lead-ins stay bold); table cells keep
their formatting. Paragraph numbers refer to the original document's paragraph order.
"""

import copy
from pathlib import Path

import docx

ROOT = Path(__file__).resolve().parent
SRC, DST = ROOT / "VeriABS_Final_Report.docx", ROOT / "VeriABS_Final_Report_revised.docx"

# paragraph index -> (bold lead-in or None, body text)
PARAS = {
    8: (None,
        "Analysts who buy or rate auto asset-backed securities (ABS) still copy pool statistics and structural terms "
        "out of long prospectuses by hand. Large language models (LLMs) can read these documents, but they may also "
        "return a confident number that is not in the filing. I test whether two widely recommended controls make LLM "
        "extraction more reliable: retrieving the relevant sections before extraction (H1), and requiring a verbatim "
        "source quote that is checked against the filing (H2). Using the SEC Form 424B5 prospectuses of 30 auto ABS "
        "deals issued in 2025 by 15 issuers, I extract 12 fields with the same model (Gemini 3.5 Flash, temperature 0) "
        "in three versions: the full document (V1), keyword retrieval (V2), and retrieval plus a two-step verification "
        "(V3). Prompts were tuned on 3 development deals and frozen; results come from the 27 holdout deals, scored "
        "against an answer key of 360 values, of which 206 were marked reviewed by hand. After the holdout run I "
        "revised the scoring rules and corrected seven logged labels, and rescored the same saved responses. Under "
        "strict revised scoring, V1 and V2 each got 315 of the 317 disclosed holdout values right (99.4%), and V3 got "
        "309 (97.5%); V3's answers before its verification gate were also 315. The first scoring gave 97.5%, 97.2% and "
        "95.3%. The scorer flagged zero numeric hallucinations under its filing-wide rule. Retrieval did not change "
        "accuracy, but it used 81% fewer extraction input tokens. The verification gate withheld six candidates that "
        "matched the key. Neither hypothesis is supported. Most errors in the first scoring came from how fields were "
        "defined and scored (formulas, zero values, units), not from the model, which suggests that for a strong "
        "current model the analyst's effort is better spent on precise field definitions than on verification layers."),
    15: (None,
         "I treat a \"no difference\" result as a real finding, because it tells a practitioner that the extra steps "
         "are not worth their cost for this kind of document. That turned out to be the main result. My contributions "
         "are modest but concrete: a small, reproducible benchmark of 30 deals with an answer key checked against the filings; "
         "a controlled comparison of three pipeline designs; and an error analysis that separates invented numbers "
         "from errors of definition, which matter differently to an analyst. The designs are not single-variable "
         "changes: V2 changes both the text the model reads and how fields are grouped into calls, and V3 adds both a "
         "quote requirement and a gate that can withhold answers (Section 4.2)."),
    34: ("Random audit",
         " of 25% of the remaining rows on the added deals (52 rows, fixed random seed). I set a rule in advance: if "
         "more than 2 of the 52 were wrong, I would check all the rest. In the end, 206 of the 360 rows were marked "
         "reviewed. All 52 sampled rows were marked reviewed, and their recorded values were unchanged from the draft. "
         "No separate audit log was retained, so the review workbook is the only record of the audit. The other 154 "
         "rows were accepted on the strength of the audit."),
    35: (None,
         "The key was frozen on December 7, 2026, before the holdout run. In the first version, six of the 360 values "
         "were genuinely absent from their filing (for example, a deal with no target overcollateralization), so the "
         "correct answer for those is NOT_FOUND. After the holdout run I reviewed the key against the filings and "
         "corrected seven labels, each logged with its accession, section, page and reason "
         "(data/ground_truth/label_corrections.csv), and I confirmed each against the SEC prospectus. Three values that "
         "the filing never states as a percentage became NOT_FOUND: Toyota 2025-A and 2025-B initial "
         "overcollateralization, which the capitalization tables give only in dollars ($0.00 and $235.59), and "
         "Carvana 2025-P1's share of new vehicles, which is inferred from a used-vehicle pool. A rounded 0.00% is kept "
         "as a derived value. Four required-reserve values became the rule the filing actually discloses. For Toyota "
         "2025-A and 2025-B and BMW 2025-A, that is the lesser of the closing deposit and the outstanding note "
         "principal after the principal payments on that payment date; the closing deposit (for example $4,750,000.59 "
         "for Toyota 2025-B) is one input. For Carvana 2025-P1 it is a floor: at least the initial deposit of "
         "$3,013,911.21. Because I had seen the model outputs before making these corrections, they are post-hoc; they "
         "are applied to every version alike, and the original key and scores are kept. The revised key has 9 "
         "NOT_FOUND values, 7 of them on holdout deals."),
    47: (None,
         "Each answer is compared with the key using rules for its field (config/scoring_rules.csv): counts must "
         "match exactly as whole numbers; dollar amounts within $1; percentages within 0.005 points; signs are kept; "
         "a decimal such as 0.094 is read as 9.4% only for a percentage field and only when the answer has no % sign; "
         "and a reserve answer in the other unit counts only if the filing states that form for the same fact. "
         "Rules (\"the lesser of ...\") are compared by their structure, the operator and each component, not by "
         "shared numbers; for a note balance, the check also catches explicit timing conflicts (before versus after "
         "that payment date's principal payments), though an answer that leaves the timing unspecified is not "
         "penalized. Each answer is assigned one outcome:"),
    49: ("Accuracy",
         " is the share of right answers among the fields that the filing actually discloses (317 of 324 holdout fields "
         "after the corrections, 320 in the first scoring), so a correct NOT_FOUND is never penalized. The headline is "
         "strict accuracy, which counts a stated value or the filing's rule. As a sensitivity check I also report "
         "accuracy with derived credit, which also counts an amount correctly worked out from stated inputs; this "
         "changes one answer (V1 gave Carvana 2025-P1's minimum required reserve in dollars, where the filing defines a "
         "floor). The hallucination rate uses the strict definition above, a number with no source anywhere in the "
         "filing, which is the failure that matters most in credit work. It is a filing-wide rule: it does not show "
         "that the evidence supports the field, which I check separately (Section 6)."),
    50: ("Scoring decisions",
         " need to be stated openly, because they changed. In the first scoring, made before the holdout run, a "
         "reserve was accepted in either dollars or percent if the two converted through the deal's pool balance "
         "within 2%, and after seeing the holdout results I labeled 11 rule answers \"formula, not value\" instead of "
         "hallucination. On review, both rules were too loose in one place and too strict in another: the 2% slack "
         "could accept a wrong number, and several rule answers were the correct reading of a field the filing "
         "defines as a rule. The revised scorer replaces both, using the field rules described above: the other unit counts only if the "
         "filing states it, an amount worked out from a rule is reported as \"correct, derived\", and a rule answer "
         "is right when its operator and components match the filing's rule. This revision was made after the "
         "holdout results were seen. The original scorer and its outputs are kept unchanged (scripts/legacy/, "
         "output/original/), and the outcome of every answer that changed is listed with its reason "
         "(output/revised/changes.csv)."),
    52: (None,
         "Because all three versions answer exactly the same 317 questions, I compare them with paired tests rather "
         "than comparing two separate percentages. McNemar's exact test (McNemar, 1947) uses only the questions on "
         "which the two versions disagree: if the versions were equally good, those disagreements should split roughly "
         "50/50, like coin flips, and the test reports how surprising the observed split is. Because fields from the "
         "same deal are not independent (one badly formatted filing can cause several errors), I also compute a "
         "deal-level bootstrap (Efron and Tibshirani, 1993): I resample the 27 deals with replacement 10,000 times, "
         "recompute the accuracy difference each time, and take the middle 95% as a confidence interval. If the "
         "interval contains zero, the data are consistent with no difference. Because I make three comparisons, I "
         "also note whether a p-value is below 0.05 / 3 = 0.017 (a Bonferroni correction). Both are computed by "
         "scripts/06_compare.py."),
    56: (None,
         "All versions also returned 7 correct NOT_FOUND answers. Strict = stated values and rules only; derived credit "
         "adds amounts worked out from stated inputs (one answer, V1's Carvana 2025-P1 reserve floor). The V3 "
         "candidate row is V3's answer before the verification gate. All revised figures rescore the same saved "
         "responses with rules and labels introduced after the holdout run. Input tokens are extraction calls only. "
         "V3's verification calls, recovered from the saved responses, added 56,559 input tokens (183,261 total); total "
         "tokens per version were 5.73 million (V1), 1.15 million (V2) and 1.38 million (V3). Latency and cost were "
         "not recorded for this run."),
    57: ("H1 (retrieval improves accuracy): not supported.",
         " Under strict revised scoring, V1 and V2 were tied at 315 of 317. They disagreed on 4 questions, 2 each "
         "(McNemar p = 1.00), and the bootstrap interval for the difference runs from −1.3 to +1.3 points. With derived "
         "credit V1 is 0.3 points ahead, which does not change the reading. What retrieval did change is cost: V2 sent "
         "1.05 million extraction input tokens to the model across the holdout deals, against 5.65 million for V1, 81% "
         "fewer. Two cautions apply. V2 also groups fields differently from V1 (one 12-field call versus two calls "
         "covering eight collateral fields and four structural fields), so the comparison tests the retrieval design "
         "as a whole, not retrieval alone. And all three development issuers also appear among the holdout deals, so "
         "the holdout is new deals, not new issuers."),
    58: ("H2 (verification reduces hallucination): not supported, because there was nothing to reduce.",
         " The scorer flagged zero numeric hallucinations under its filing-wide rule, in every version, including V1 "
         "with no retrieval and no quotes. Verification still had an effect, and it was negative. Before the gate, "
         "V3's candidate answers were exactly as accurate as V2's (315 of 317). The gate withheld six candidates that "
         "matched the key. V3 was 1.9 points less accurate than V2; V3 was never right where V2 was wrong (6 to 0, "
         "McNemar p = 0.031), and the bootstrap interval of −3.2 to −0.6 points excludes zero. Compared with V1, V3 was "
         "also 1.9 points lower (8 to 2, McNemar p = 0.11, bootstrap −3.8 to 0.0; with derived credit 8 to 1, p = "
         "0.039). No p-value is below the Bonferroni bar of 0.017, so I read this as a consistent but small loss. "
         "Because V3 adds both the quote requirement and the gate, the comparison cannot say whether asking for quotes "
         "alone changes accuracy; the candidate answers suggest it does not."),
    60: ("Which fields are hard.",
         " Seven of the twelve fields were extracted perfectly by all three versions on all 27 deals, including all of "
         "the simple pool statistics (balance, count, APR, terms, average balance) and the target "
         "overcollateralization. Under strict scoring the remaining errors were in the required reserve account (96%, "
         "96% and 93% accuracy for V1, V2 and V3), the initial reserve (100%, 100%, 89%), the share of new vehicles "
         "(100%, 100%, 92%), the initial overcollateralization (100%, 96%, 96%) and one FICO score. In the first "
         "scoring the structural fields looked much harder (as low as 78%), but most of that gap came from how the key "
         "and the scorer defined those fields, not from the model."),
    62: ("Credit tier.",
         " Under strict revised scoring, V1 was 99.4% accurate on the 14 prime deals (its one miss was Carvana's "
         "reserve floor) and 100% on the 12 subprime deals; its wrong FICO value was on the single near-prime deal "
         "(Exeter Select 2025-1). V2 and V3 each missed two values on prime deals (98.8%), and V3's six withheld "
         "answers were all on subprime deals (95.8%), because subprime filings tend to state the reserve as \"not less "
         "than\" a percentage or in tables without column headers. The first scoring suggested that prime filings were "
         "harder; that pattern came from the formula and zero-value definitions and does not survive the revision. "
         "With 12 to 14 deals per tier, none of these patterns is conclusive."),
    64: (None,
         "Across 972 holdout answers (324 per version), 12 were errors under strict revised scoring (11 with derived "
         "credit), against 32 in the first scoring. I read every one. The revisions resolved 20 errors under strict "
         "scoring and 21 with derived credit. The 21 were definitional: 11 rule answers that match the filing's own "
         "rule, 9 zero or not-stated values that the corrected key now treats the way the filing does, and one dollar "
         "reserve that the filing states in both units. Under strict scoring, one answer that the first scoring "
         "counted as correct becomes an error (V1's Carvana reserve floor), which is why the strict figure is 20. None "
         "of the remaining errors is an invented number. They fall into three groups, and I discuss what verification "
         "flagged separately."),
    65: ("1. Correct answers withheld by verification (6 errors, V3 only).",
         " The model check rated five correct values UNSUPPORTED: three were reserves stated as \"not less than "
         "1.00%\" (Drive 2025-1 and 2025-2, Santander Drive 2025-4), where the checker doubted that a minimum is the "
         "value, and two were shares of new vehicles whose quoted table row lacked its column header (Exeter 2025-1 "
         "and 2025-2). The code check rejected one correct value whose quote had been stitched together from two "
         "places (Exeter 2025-3 required reserve). The checker was being reasonable about the quote, but the value "
         "was right."),
    66: ("2. Retrieval misses (4 errors, V2 and V3).",
         " Retrieval did not return the right text for two fields, each missed by both V2 and V3 and found by V1 "
         "reading the whole document: World Omni 2025-A's initial overcollateralization, which the filing states "
         "explicitly as approximately 0.00%, and Honda 2025-2's required reserve."),
    67: ("3. One wrong value and one derived amount (V1).",
         " For Exeter Select 2025-1, V1 reported a FICO score of 669 where the pool table states 645; V2 and V3, "
         "reading the retrieved table, were correct. For Carvana 2025-P1, V1 gave the required reserve as "
         "$3,013,911.21, which is the minimum the filing sets, not the requirement itself; it counts only with derived "
         "credit."),
    68: ("What verification flagged.",
         " Besides the 6 withheld answers, V3 rated 94 answers AMBIGUOUS and kept them with a review flag; all 94 "
         "matched the key. In total the gate accepted 215 of V3's 324 holdout answers (66%), flagged 94 (29%) and "
         "withheld 6 (2%), and 9 had no candidate. A withheld candidate matched the key every time. As a separate "
         "check, an automated quote check looks for number, field and date cues in each kept quote (for example, the "
         "closing-date deposit versus the payment-date requirement); 292 of the 309 kept answers pass it. The 17 that "
         "do not are values that match the key but have thin evidence, which is a reason to keep a human review step "
         "for structural fields."),
    69: (None,
         "The same code check that was meant to catch fabricated quotes passed every V3 quote but one. The model, "
         "given the whole filing or a part of it, consistently copied numbers rather than inventing them."),
    71: ("Why didn't retrieval help?",
         " RAG was designed for models that could not read a whole document. Gemini 3.5 Flash reads an entire "
         "prospectus of up to about 500,000 tokens, and on this task it did not get \"lost in the middle\": V1 was "
         "the most accurate version. Retrieval can only remove information, so its accuracy is capped by its "
         "coverage; both of V2's misses were values that the retrieved sections did not contain. Its real value is "
         "cost: 81% fewer extraction input tokens. I did not record latency, so any speed benefit is untested. If I "
         "were building this for a team, I would use retrieval for routine runs and fall back to the full document "
         "for any field that comes back NOT_FOUND."),
    72: ("Why didn't verification help?",
         " Verification protects against one failure, an invented number, and this model did not produce that "
         "failure on this task. What remained in the first scoring were errors of meaning (formula versus value, "
         "zero versus missing), which a quote check cannot see. Meanwhile, the model check behaved like a cautious "
         "junior analyst: it flagged almost a third of the answers and withheld six correct ones. That is not "
         "useless, because a review flag on a structural field is a reasonable workflow, but it adds cost (183,261 "
         "more tokens) and lowers measured accuracy without catching anything."),
    73: ("What this means for an analyst.",
         " From my underwriting experience, the result is familiar. Most mistakes in a credit file are not made-up "
         "numbers; they come from reading the wrong line or applying a different definition. This project showed the "
         "same thing about the benchmark itself: once the answer key and the scorer defined the structural fields "
         "precisely (a rule versus a number, a stated zero versus an absent value, which unit the filing states), "
         "nearly two thirds of the errors disappeared. The most valuable investment is a precise data dictionary and a "
         "well-built answer key, not more verification layers. Verification still has a place as an audit trail: a "
         "quote and a page number make every answer easy to check, which matters for model risk management even when "
         "accuracy is already high. Whether that saves an analyst time is a hypothesis I did not measure."),
    75: ("Sample.",
         " 30 deals of one asset class from one year. With 27 holdout deals, a one-point difference is about three "
         "answers, so small effects cannot be detected. The holdout deals are new deals but not all new issuers: "
         "CarMax, Honda and Santander Drive appear in both sets. Longer or less standardized documents (CLOs, "
         "commercial real estate, private credit agreements) and other filings (monthly 10-D reports, ABS-EE "
         "loan-level data) could behave differently; this study covers 424B5 prospectuses only."),
    77: ("Answer key.",
         " 154 of the 360 rows on the added deals were covered by a random audit rather than checked one by one. All "
         "52 sampled rows were marked reviewed with their values unchanged, but no separate audit log was retained. An audit of 52 rows with no recorded changes does not prove that the "
         "unchecked rows are perfect. Seven labels were corrected after the holdout run, with the model outputs in "
         "view, and I then confirmed all seven against the SEC prospectuses; I spot-checked 29 key values against the parsed filings and logged each with its source "
         "(data/ground_truth/spot_checks.csv)."),
    78: ("Scoring decisions made after the results.",
         " The revised scoring rules and the label corrections were introduced after the holdout run. They are "
         "applied to all three versions alike, and the original scorer, key and results are kept and reported side "
         "by side (Table 3 and output/revised/comparison.csv). V3 is last under both, V1 and V2 tie under strict "
         "scoring, and the conclusions about H1 and H2 are the same."),
    80: ("Cost not fully measured.",
         " The original run log did not record verification calls, thinking tokens or latency. I recovered "
         "verification token counts from the saved model responses, and the pipeline now logs all three for future "
         "runs. Dollar cost and latency for this run were not measured."),
    83: (None,
         "I asked whether retrieval and source verification make generative AI extraction from auto ABS prospectuses "
         "more accurate and reliable. On 27 holdout deals, the answer was no on both counts. Under strict revised "
         "scoring, a single call over the full document and retrieval were tied (315 of 317 each; 97.5% and 97.2% in "
         "the first scoring), retrieval with verification was lower (309, 97.5%; first scoring 95.3%), and the scorer "
         "flagged no numeric hallucinations in any version. These revised figures rescore the same saved responses "
         "with rules and labels introduced after the holdout run. Retrieval earned its place through cost, 81% fewer "
         "extraction input tokens at the same accuracy. Verification, as designed here, withheld six candidates that "
         "matched the key and had no invented numbers to catch; most of the errors in the first scoring were about "
         "definitions rather than evidence."),
    84: (None,
         "For future work I would (1) run ablations that change one thing at a time (retrieval with V1's field "
         "grouping; quotes without the gate), (2) test on issuers not seen during development, (3) add a second model "
         "and an older, short-context model to see when retrieval starts to matter, (4) extend to monthly 10-D "
         "servicer reports and ABS-EE loan-level data, where delinquency and loss figures change every month and an "
         "automated check against the prior month is natural, (5) test hybrid retrieval with a full-document "
         "fallback, and (6) time a manual review against the pipeline to test whether it saves analyst time. The "
         "code, prompts, answer key, scored outputs and a results website are in the project repository (Appendix B)."),
    105: (None,
          "I used an AI assistant (Claude) to help write and comment the Python code, draft the results website and "
          "edit this report. After the holdout run, it also helped review the scoring code and spot-check answer-key "
          "labels against the filings; I confirmed every label correction against the SEC prospectuses. The research "
          "question, the hypotheses, the choice of deals and fields, the verification of the answer key, and the "
          "scoring decisions are my own. Gemini 3.5 Flash is the model being evaluated."),
    103: (None,
          "The GitHub repository HammurabiCodes/VeriABS contains the code, prompts, configuration, the frozen answer "
          "key, the label corrections and evidence log, and the scored outputs. The raw model responses and the "
          "processed filings are retained separately, outside the repository; the filings can be downloaded again "
          "from EDGAR with 01_acquire.py. The pipeline runs with 01_acquire.py, 02_parse.py, 03_extract.py, "
          "04_evaluate.py (revised scoring), 05_build_site.py (results website) and 06_compare.py (original versus "
          "revised results and Table 4). The original scorer is scripts/legacy/04_evaluate_original.py, and its "
          "results are in output/original/. The scoring tests run with python -m pytest tests, and an offline "
          "walkthrough of one deal runs with python scripts/demo_walkthrough.py. Run settings are in "
          "config/settings.yaml (model gemini-3.5-flash, temperature 0, prompt version v1, 7 sections of up to 30,000 "
          "characters). The holdout run used the frozen prompts of December 7, 2026; the revised scoring used the "
          "saved responses and made no new model calls."),
}

TABLES = {
    0: [["Version", "What the model sees", "What it must return"],
        ["V1 Full document", "The whole prospectus (about 120,000 to 500,000 input tokens), all 12 fields in one call; no filing was truncated", "Each field's value, or NOT_FOUND"],
        ["V2 Retrieval", "The 7 highest-scoring sections for each field group, each capped at 30,000 characters, in two calls: eight collateral fields and four structural fields", "Value or NOT_FOUND"],
        ["V3 Retrieval + verification", "The same sections and grouping as V2", "Value plus a verbatim source quote, then a code check and a model check"]],
    1: [["Outcome", "Meaning"],
        ["Correct", "Matches a value the filing states for the field"],
        ["Correct rule", "The filing defines the field as a rule, and the answer has the same operator and components"],
        ["Correct, derived", "A number worked out from the filing (for example, a rule applied at closing), not stated for the field"],
        ["Correct NOT_FOUND", "NOT_FOUND when the filing does not disclose the value"],
        ["Missed", "NOT_FOUND when the filing does state the value"],
        ["Withheld (V3)", "V3 had a candidate answer, but the verification gate replaced it with NOT_FOUND"],
        ["Wrong value", "A number that is in the filing, but the wrong one (for example the target instead of the initial reserve)"],
        ["Wrong rule", "A rule whose operator or components differ from the filing's"],
        ["Value for absent field", "A number from the filing given for a field the filing does not disclose"],
        ["Hallucination", "A number that does not appear anywhere in the filing"]],
    2: [["Version", "Strict accuracy", "Right (strict)", "With derived credit", "Missed / withheld", "Wrong value", "Halluc.", "Input tokens"],
        ["V1 Full document", "99.4%", "315", "316 (99.7%)", "0 / –", "1", "0", "5,645,815"],
        ["V2 Retrieval", "99.4%", "315", "315 (99.4%)", "2 / –", "0", "0", "1,049,020"],
        ["V3 Retrieval + verification", "97.5%", "309", "309 (97.5%)", "2 / 6", "0", "0", "1,051,774"],
        ["V3 candidate (before the gate)", "99.4%", "315", "315 (99.4%)", "2 / –", "0", "0", "–"],
        ["First scoring: V1 / V2 / V3", "97.5 / 97.2 / 95.3%", "312 / 311 / 305 of 320", "", "", "", "0", ""]],
    3: [["Comparison (reference)", "Difference", "Reference only correct", "Comparison only correct", "McNemar p", "Bootstrap 95% CI"],
        ["V2 vs. V1 (reference V1)", "0.0 pts", "2", "2", "1.00", "−1.3 to +1.3"],
        ["V3 vs. V2 (reference V2)", "−1.9 pts", "6", "0", "0.031", "−3.2 to −0.6"],
        ["V3 vs. V1 (reference V1)", "−1.9 pts", "8", "2", "0.11", "−3.8 to 0.0"]],
    4: [["Field", "V1", "V2", "V3"],
        ["Required reserve account", "96%", "96%", "93%"],
        ["Initial overcollateralization", "100%", "96%", "96%"],
        ["Share of new vehicles", "100%", "100%", "92%"],
        ["Initial reserve account", "100%", "100%", "89%"],
        ["Weighted average FICO score", "96%", "100%", "100%"],
        ["All other 7 fields", "100%", "100%", "100%"]],
    5: [["Field", "Group", "Definition (abridged)", "Unit"],
        ["Initial pool balance", "Collateral", "Aggregate principal balance of the receivables as of the cutoff date", "USD"],
        ["Number of receivables", "Collateral", "Number of loan contracts in the pool as of the cutoff date", "count"],
        ["Weighted average FICO", "Collateral", "Weighted average obligor credit score at origination; NOT_FOUND if only a distribution is given", "score"],
        ["Weighted average APR", "Collateral", "Weighted average contract rate of the receivables", "percent"],
        ["Weighted average original term", "Collateral", "Weighted average original term to maturity", "months"],
        ["Weighted average remaining term", "Collateral", "Weighted average remaining term as of the cutoff date", "months"],
        ["Average principal balance", "Collateral", "Average principal balance per receivable", "USD"],
        ["Share of new vehicles", "Collateral", "Percentage of the pool (by balance) secured by new vehicles; NOT_FOUND if no percentage is stated", "percent"],
        ["Initial overcollateralization", "Structure", "Overcollateralization at closing, as a percentage of the initial pool balance; NOT_FOUND if only a dollar amount is given", "percent"],
        ["Target overcollateralization", "Structure", "Target (required) overcollateralization as stated: a percentage or the filing's formula", "percent or formula"],
        ["Initial reserve account", "Structure", "Deposit into the reserve account at closing, as a percentage or dollar amount the filing states", "percent or USD"],
        ["Required reserve account", "Structure", "Specified reserve balance on each payment date after closing, as stated: a percentage, a dollar amount, or the filing's formula (for example \"the lesser of ...\"), keeping its payment timing", "percent, USD or formula"]],
}

# headings / captions to retitle, matched on exact original text
RETITLE = {
    55: "Table 3. Holdout results by version (317 fields disclosed in the filings after the corrections, 324 in total; revised strict scoring, with derived credit as a sensitivity check)",
    59: "Table 4. Paired comparisons on the 317 holdout fields, strict scoring (output/revised/stats.csv)",
    61: "Table 5. Holdout accuracy for the fields with any error (27 deals each; revised strict scoring)",
}


def set_para(p, lead, body):
    runs = p.runs
    if lead is not None and len(runs) >= 2 and runs[0].bold:
        runs[0].text, runs[1].text = lead, body
        extra = runs[2:]
    else:
        runs[0].text = (lead or "") + body
        extra = runs[1:]
    for r in extra:
        r._element.getparent().remove(r._element)


def set_cell(cell, text):
    p = cell.paragraphs[0]
    if p.runs:
        p.runs[0].text = text
        for r in p.runs[1:]:
            r._element.getparent().remove(r._element)
    else:
        p.add_run(text)


def fill_table(t, rows):
    while len(t.rows) < len(rows):                       # copy the last data row's formatting
        t._tbl.append(copy.deepcopy(t.rows[-1]._tr))
    while len(t.rows) > len(rows):
        t._tbl.remove(t.rows[-1]._tr)
    for tr, values in zip(t.rows, rows):
        for c, v in zip(tr.cells, values):
            set_cell(c, v)


def main():
    d = docx.Document(SRC)
    paras = list(d.paragraphs)                          # indices refer to the original order
    for i, (lead, body) in PARAS.items():
        set_para(paras[i], lead, body)
    for i, text in RETITLE.items():
        set_para(paras[i], None, text)
    for ti, rows in TABLES.items():
        fill_table(d.tables[ti], rows)
    d.save(DST)
    print("wrote", DST.relative_to(ROOT.parent))


if __name__ == "__main__":
    main()
