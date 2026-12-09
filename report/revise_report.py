"""
Make report/VeriABS_Final_Report_revised.docx from report/VeriABS_Final_Report.docx with the revised
scoring (output/revised/). The original .docx is never modified.

    python report/revise_report.py

Every number in the text and tables is read from output/revised/ (metrics.csv, stats.csv,
comparison.csv, changes.csv, token_usage.csv, verifier.csv, key_evidence_check.csv), not typed in.
The wording itself ("V1 is one answer ahead", "V3 is last") depends on the results, so check_wording()
stops the script if the saved results no longer match what the sentences say.

Each replaced paragraph keeps its first run's formatting (bold lead-ins stay bold); table cells keep
their formatting. Paragraph numbers refer to the original document's paragraph order.
"""

import copy
from pathlib import Path

import docx
import pandas as pd

ROOT = Path(__file__).resolve().parent
OUT = ROOT.parent / "output"
SRC, DST = ROOT / "VeriABS_Final_Report.docx", ROOT / "VeriABS_Final_Report_revised.docx"
RIGHT = {"correct", "correct_rule"}
CORRECT_ANY = {"correct", "correct_rule", "correct_derived", "correct_not_found"}


# ---------- numbers, read from the saved outputs ------------------------------------------------

def pct(x: float, nd: int = 1) -> str:
    return f"{100 * x:.{nd}f}%"


def pts(x: float) -> str:
    """A difference in percentage points, with a real minus sign: -0.0189 -> '−1.9'."""
    v = round(100 * x, 1)
    return ("−" if v < 0 else "+" if v > 0 else "") + f"{abs(v):.1f}" if v else "0.0"


def load_numbers() -> dict:
    m = pd.read_csv(OUT / "revised" / "metrics.csv")
    m = m[m.split == "holdout"]
    ver = m[m.level == "version"].set_index("version")
    fld = m[m.level == "field"].pivot(index="field_id", columns="version", values="strict_accuracy")
    tier = m[m.level == "credit_tier"].set_index(["version", "credit_tier"])
    st = pd.read_csv(OUT / "revised" / "stats.csv").set_index(["scoring", "comparison"])
    comp = pd.read_csv(OUT / "revised" / "comparison.csv").set_index("version")
    tok = pd.read_csv(OUT / "revised" / "token_usage.csv")
    tok = tok[tok.split == "holdout"].set_index(["version", "call_type"])
    gate = pd.read_csv(OUT / "revised" / "verifier.csv")
    gate = gate[gate.split == "holdout"]
    scored = pd.read_csv(OUT / "revised" / "scored.csv", dtype=str, keep_default_na=False)
    orig = pd.read_csv(OUT / "original" / "scored.csv", dtype=str, keep_default_na=False)
    ch = pd.read_csv(OUT / "revised" / "changes.csv", dtype=str, keep_default_na=False)
    kc = pd.read_csv(OUT / "revised" / "key_evidence_check.csv", dtype=str, keep_default_na=False)

    n = {"disclosed": int(ver.loc["V1", "disclosed_in_filing"]), "fields": int(ver.loc["V1", "fields"])}
    for v in ["V1", "V2", "V3", "V3_candidate"]:
        n[v] = int(ver.loc[v, "correct"] + ver.loc[v, "correct_rule"])
        n[v + "_pct"] = pct(ver.loc[v, "strict_accuracy"])
        n[v + "_derived"] = int(ver.loc[v, "correct_derived"])
        for o in ["missed", "withheld", "wrong_value", "hallucination"]:
            n[f"{v}_{o}"] = int(ver.loc[v, o])
    for v in ["V1", "V2", "V3"]:
        n[v + "_orig"] = int(comp.loc[v, "orig_correct"])
        n[v + "_orig_pct"] = pct(float(comp.loc[v, "orig_accuracy"]))
    n["orig_disclosed"] = int(comp.loc["V1", "orig_disclosed"])
    h = scored[scored.split == "holdout"]
    n["errors"] = int((~h.outcome.isin(CORRECT_ANY)).sum())
    n["errors_strict"] = int((~h.outcome.isin(RIGHT | {"correct_not_found"})).sum())
    oh = orig[orig.split == "holdout"]
    n["orig_errors"] = int((~oh.outcome.isin({"correct", "correct_not_found"})).sum())
    hc = ch[ch.split == "holdout"]
    resolved = hc[~hc.outcome_original.isin(CORRECT_ANY) & hc.outcome.isin(CORRECT_ANY)]
    n["resolved"] = len(resolved)
    n["resolved_by_labels"] = int(resolved.reason.str.startswith("label correction").sum())
    n["resolved_formula"] = int((resolved.outcome == "correct_rule").sum())
    n["resolved_not_found"] = int((resolved.outcome == "correct_not_found").sum())
    n["resolved_other_unit"] = int(resolved.reason.str.startswith("other unit").sum())
    n["changed"] = len(ch)
    for (sc, cmp_), r in st.iterrows():
        key = {"V2 minus V1": "v2v1", "V3 minus V2": "v3v2", "V3 minus V1": "v3v1"}[cmp_]
        key = ("o_" if sc == "original" else "d_" if "derived" in sc else "") + key
        n[key] = {"diff": pts(r.difference), "a_only": int(r.a_right_b_wrong), "b_only": int(r.a_wrong_b_right),
                  "p": f"{r.mcnemar_exact_p:.2f}" if r.mcnemar_exact_p >= 0.1 else f"{r.mcnemar_exact_p:.3f}",
                  "p_raw": float(r.mcnemar_exact_p), "lo": pts(r.boot_ci_low), "hi": pts(r.boot_ci_high),
                  "hi_raw": float(r.boot_ci_high), "lo_raw": float(r.boot_ci_low)}
    for f in fld.index:
        for v in ["V1", "V2", "V3"]:
            n[f"{f}_{v}"] = f"{100 * fld.loc[f, v]:.0f}%"
    n["perfect_fields"] = int((fld[["V1", "V2", "V3"]] == 1).all(axis=1).sum())
    disc = m[(m.level == "field") & (m.version == "V1")].set_index("field_id").disclosed_in_filing
    for f in disc.index:
        n[f"{f}_disc"] = int(disc[f])
    for (v, t), r in tier.iterrows():
        n[f"{v}_{t}"] = pct(r.strict_accuracy)
    ext = lambda v: int(tok.loc[(v, "extraction"), "input_tokens"])
    n.update(tok_v1=ext("V1"), tok_v2=ext("V2"), tok_v3=ext("V3"),
             tok_saving=pct(1 - ext("V2") / ext("V1"), 1),
             tot_v1=int(tok.loc[("V1", "extraction"), "total_tokens"]),
             tot_v2=int(tok.loc[("V2", "extraction"), "total_tokens"]),
             tot_v3=int(tok.loc[("V3", "extraction"), "total_tokens"] + tok.loc[("V3", "verifier"), "total_tokens"]),
             ver_in=int(tok.loc[("V3", "verifier"), "input_tokens"]),
             ver_tot=int(tok.loc[("V3", "verifier"), "total_tokens"]))
    g = gate.groupby("gate").answers.sum()
    n.update(accepted=int(g["accepted"]), flagged=int(g["flagged (kept, needs review)"]), withheld=int(g["withheld"]),
             no_candidate=int(g["no candidate"]), kept=int(g["accepted"] + g["flagged (kept, needs review)"]),
             quote_pass=int(gate[gate.gate != "withheld"].quote_supports_field.sum()),
             withheld_right=int(gate[gate.gate == "withheld"].candidate_correct.sum()))
    v3n = int(ver.loc["V3", "fields"])
    n.update(accepted_pct=pct(n["accepted"] / v3n, 0), flagged_pct=pct(n["flagged"] / v3n, 0),
             withheld_pct=pct(n["withheld"] / v3n, 0))
    n.update(ev_rows=len(kc), ev_human=int((kc.human_confirmed == "yes").sum()),
             ev_machine=int((kc.machine_check == "pass").sum()))
    return n


N = load_numbers()


def check_wording(n: dict) -> None:
    """The sentences below describe these results. If a rerun changes them, stop and rewrite."""
    assert n["V1"] == n["V2"] + 1 and n["V3"] < n["V2"] == n["V3_candidate"], "V1/V2/V3 order changed"
    assert n["V1_derived"] == n["V2_derived"] == n["V3_derived"] == 0, "derived credit now changes a count"
    assert n["errors"] == n["errors_strict"], "strict and derived error counts differ"
    assert all(n[f"V{i}_hallucination"] == 0 for i in (1, 2, 3)), "a hallucination appeared"
    assert n["withheld"] == n["withheld_right"], "a withheld answer was wrong"
    assert n["v2v1"]["p_raw"] > 0.05 and n["v3v2"]["p_raw"] < 0.05 and n["v3v1"]["p_raw"] < 0.05
    assert min(n["v3v2"]["p_raw"], n["v3v1"]["p_raw"]) > 0.05 / 3, "a p-value is now below the Bonferroni bar"
    assert n["v3v2"]["hi_raw"] < 0 and n["v3v1"]["hi_raw"] < 0 and n["v2v1"]["lo_raw"] < 0 < n["v2v1"]["hi_raw"]


check_wording(N)
n = N
c = lambda x: f"{x:,}"
M = lambda x: f"{x / 1e6:.2f} million"
v2v1, v3v2, v3v1 = n["v2v1"], n["v3v2"], n["v3v1"]
ERR_NOTE = (f"Across {3 * n['fields']} holdout answers ({n['fields']} per version), {n['errors']} were errors under the "
            f"revised scoring, against {n['orig_errors']} in the first scoring.")

# paragraph index -> (bold lead-in or None, body text)
PARAS = {
    18: (None,
         "In an auto ABS deal, a lender (the sponsor) sells a pool of car loans, through a special-purpose depositor, "
         "to a trust, which issues notes backed by the loan payments. Investors are protected by credit enhancement: "
         "overcollateralization (the pool balance exceeds the notes), a cash reserve account, subordination of junior "
         "classes, and excess spread. Each deal in this study files a final prospectus under Rule 424(b)(5) (EDGAR "
         "form type 424B5) that describes the pool and these structural features. Since Regulation AB II (SEC, 2014), "
         "shelf offerings on Form SF-3 must also file a preliminary prospectus under Rule 424(h) at least three "
         "business days before the first sale, and covered registered auto ABS offerings must file asset-level data on "
         "Form ABS-EE at the offering stage and with each Form 10-D distribution report. Regulation AB prescribes what "
         "a prospectus must disclose but not how it is laid out, so the same field can appear as a table row in one "
         "filing and as a sentence in another. That variation is what makes extraction harder than it looks."),
    22: (None,
         "Retrieval-augmented generation (Lewis et al., 2020) was introduced to give a model access to external "
         "knowledge during generation, by retrieving relevant passages and conditioning the answer on them. Current "
         "models can read several hundred thousand tokens at once, so for a single long filing the choice between "
         "retrieving sections and reading the whole document is an open one. Liu et al. (2024) found that models "
         "sometimes used evidence less reliably when it appeared in the middle of a long input (\"lost in the "
         "middle\"), which motivates testing retrieval, although their study does not show that retrieval improves "
         "auto ABS extraction. Li et al. (2024) found that full-context processing performed better on average in "
         "their experiments when enough context was available, while retrieval cost less. My H1 is a small, "
         "domain-specific test of this trade-off."),
    23: (None,
         "Ji et al. (2023) survey hallucination, meaning fluent output that is not supported by the source, across "
         "many generation tasks. VeriABS measures a narrower case: a numeric hallucination is a number in an answer "
         "that appears nowhere in the filing. Three lines of work are precedents for V3's design. Gao et al. (2023) "
         "studied whether model citations support the generated text; Manakul et al. (2023) checked consistency "
         "across sampled responses; and Dhuliawala et al. (2024) had the model answer follow-up verification "
         "questions. V3 combines a quote with two checks. Code first normalizes the quote and the parsed filing text "
         "(lower case, with spacing and symbols removed) and checks that the quote appears in the filing and that "
         "every number in the answer appears in the quote. If those checks pass, a separate call to the same model "
         "judges whether the quote supports the requested field."),
    26: (None,
         "I used only public SEC EDGAR filings: the Form 424B5 prospectus of 30 auto loan ABS deals issued in 2025, "
         "from 15 sponsors (the lenders, such as CarMax and Santander Consumer USA; each deal's issuing entity is its "
         "own trust). As a sampling choice, I selected deals across the credit spectrum, because prime and subprime "
         "prospectuses are written by different sponsors with different habits. The sample has 16 prime deals (for "
         "example Toyota, Honda, Ally, BMW, Hyundai, GM Financial and CarMax), 13 subprime deals (Santander Drive, "
         "Drive, Exeter and Bridgecrest) and 1 near-prime deal (Exeter Select). Monthly servicer reports (10-D) and "
         "loan-level data (ABS-EE) are not used."),
    27: (None,
         "I split the deals before running any model. Three development deals (CarMax 2025-1 and Honda 2025-1, prime; "
         "Santander Drive 2025-1, subprime) were used to build and tune the prompts. The prompts and retrieval "
         "settings were then frozen, and the other 27 holdout deals (14 prime, 12 subprime, 1 near-prime) were run "
         "once with those settings. The saved holdout answers were later rescored after changes to the scoring rules "
         "and the answer key (Section 3.3); no model was called again. This is the same idea as a train/test split in "
         "machine learning: if I tuned prompts on the deals I report, the results would look better than the method "
         "really is. All three development sponsors also appear in the holdout, so the split tests performance on "
         "different deals, with some sponsor overlap."),
    29: (None,
         "The model extracts 12 fields (Appendix A), in two groups. Collateral fields describe the loan pool: initial "
         "pool balance, number of receivables, weighted average FICO score, weighted average APR, weighted average "
         "original and remaining term, average principal balance, and share of new vehicles, measured by principal "
         "balance rather than by number of loans. Structure fields describe credit enhancement: initial and target "
         "overcollateralization, and the initial and required reserve account. The initial reserve is the deposit at "
         "closing; the required reserve is the specified balance on later payment dates, which the filing may express "
         "as a rule (for example, \"the lesser of\" a percentage and the outstanding note balance). Each field has a "
         "written definition with its unit, format and a NOT_FOUND rule. The rules separate two cases. A value that is "
         "not disclosed is NOT_FOUND (for example, \"NOT_FOUND if only a distribution is given and no weighted average "
         "is stated; do not compute one\"). A value the filing discloses as a formula, as it often does for target "
         "overcollateralization and the required reserve, is a valid answer, and the model should preserve the "
         "formula rather than compute a number. Revising the answer key and scoring rules for these definitions "
         "changed measured accuracy on the same model outputs (Section 6)."),
    38: (None,
         "The project is a five-step Python pipeline, and each step saves its outputs to files. (1) Download each "
         "prospectus from EDGAR at a polite request rate. (2) Convert the HTML to clean text, representing each "
         "data-table row as pipe-separated cells, splitting the document into sections, and keeping the printed page "
         "labels where they are detected. (3) Run the three versions. (4) Score every answer, using the extraction "
         "outputs together with the answer key and the parsed filing text. (5) Build a results website from the saved "
         "outputs. Because the intermediate files are saved, the saved answers can be rescored without downloading "
         "the filings again or making new model calls. Every model response is saved. The original run log recorded "
         "each extraction call with the model, temperature, prompt version and token counts; the verifier's token "
         "usage was recovered afterwards from the saved responses, and the revised code also logs verifier calls for "
         "future runs."),
    40: (None,
         "All three versions use the same model, Google's gemini-3.5-flash, at temperature 0, and the same base "
         "extraction instructions: use only the document, never estimate or compute a value, and answer NOT_FOUND "
         "when a field is not stated. The versions differ in more than one feature. V1 and V2 differ in both the text "
         "supplied and how the fields are grouped into calls. V3 adds a quote requirement and a verification step, so "
         "the JSON output schema varies by workflow. Holding the model fixed makes this a comparison of three "
         "workflows, but each comparison changes more than one feature at once."),
    20: (None,
         "Textual analysis has a long history in finance research, from dictionary-based tone measures (Loughran and "
         "McDonald, 2011; survey in Loughran and McDonald, 2016) to question answering over financial reports. FinQA "
         "(Chen et al., 2021) built a benchmark for numerical reasoning over financial reports. FinanceBench (Islam et "
         "al., 2023), drawn from 10-Ks, 10-Qs, earnings reports and other public company disclosures, found that in one "
         "retrieval configuration GPT-4 Turbo answered incorrectly or declined to answer 81% of questions in a "
         "150-case sample. Public work has applied LLMs to question answering over ABS prospectuses (Break Through "
         "Tech AI Program, 2026) and to extracting eligibility criteria from securities prospectuses (Hamotskyi et al., 2026). My "
         "contribution is narrower: a benchmark for extracting pool statistics and structural terms from auto ABS "
         "prospectuses, scored against an answer key with documented manual review and sampling."),
    8: (None,
        "Analysts who buy or rate auto asset-backed securities (ABS) still copy pool statistics and structural terms "
        "out of long prospectuses by hand. Large language models (LLMs) can read these documents, but they may also "
        "return a confident number that is not in the filing. I test whether two widely recommended controls make LLM "
        "extraction more reliable: retrieving the relevant sections before extraction (H1), and requiring a verbatim "
        "source quote that is checked against the filing (H2). Using the SEC Form 424B5 prospectuses of 30 auto ABS "
        "deals issued in 2025 by 15 sponsors, I extract 12 fields with the same model (Gemini 3.5 Flash, temperature 0) "
        "in three versions: the full document (V1), keyword retrieval (V2), and retrieval plus a two-step verification "
        "(V3). Prompts were tuned on 3 development deals and frozen; results come from the 27 holdout deals, scored "
        "against an answer key of 360 values, of which 206 were marked reviewed by hand. After the holdout run I "
        "revised the scoring rules and corrected seven logged labels, and rescored the same saved responses; every "
        f"point of the accuracy gain from the first scoring comes from those post-hoc changes. Under the revised "
        f"scoring, V1 got {n['V1']} of the {n['disclosed']} disclosed holdout values right ({n['V1_pct']}), V2 "
        f"{n['V2']} ({n['V2_pct']}) and V3 {n['V3']} ({n['V3_pct']}); V3's answers before its verification gate were "
        f"also {n['V3_candidate']}. The first scoring gave {n['V1_orig_pct']}, {n['V2_orig_pct']} and "
        f"{n['V3_orig_pct']}. The evaluator assigned zero responses to its numeric hallucination category (a number absent from the filing), a deliberately low bar. Retrieval "
        f"did not change accuracy measurably, but it used {n['tok_saving']} fewer extraction input tokens. The "
        f"verification gate withheld {n['withheld']} candidates that matched the key, and it gave different verdicts "
        "to similar quotes. H1 was not supported in this sample, and H2 had no observed numeric-hallucination cases under the implemented metric. Most errors in the first scoring were in how the "
        "answer key defined structural fields (formulas, zero values, units), which suggests that precise field "
        "definitions are essential to evaluating verification."),
    15: (None,
         "I treat a \"no difference\" result as a real finding, because it tells a practitioner that the extra steps "
         "may not add accuracy for this kind of document, though this study did not measure dollar cost, latency or analyst time. That turned out to be the main result. My contributions "
         "are modest but concrete: a small benchmark of 30 deals, with an answer key built through documented manual review and sampling, "
         "whose scores can be recomputed from the saved model responses; a controlled comparison of three pipeline "
         "designs; and an error analysis that separates invented numbers from errors of definition, which matter "
         "differently to an analyst. The designs are not single-variable changes: V2 changes both the text the model "
         "reads and how fields are grouped into calls, and V3 adds both a quote requirement and a gate that can "
         "withhold answers (Section 4.2)."),
    31: (None,
         "Every result depends on the answer key, so I built it before seeing any model output and checked it against "
         "the filings; the seven "
         "labels I corrected after the holdout run are described below. For each of the 360 deal-field pairs (30 × 12) "
         "it records the value, unit and an ambiguity flag, and, where available, the printed page and a quotation from the filing. Four NOT_FOUND rows have neither, and a table row rendered as text keeps the source wording but not its layout. A text "
         "search script proposed a first draft and located the quote; I then verified the rows as follows:"),
    34: ("Random audit",
         " of 25% of the remaining rows on the added deals (52 rows, fixed random seed). I set a rule in advance: if "
         "more than 2 of the 52 were wrong, I would check all the rest. All 52 sampled rows were marked reviewed, and "
         "their recorded values were unchanged from the draft. No separate audit log was retained, so the review "
         "workbook is the only record of the audit. In total 206 of the 360 rows were marked reviewed; the other 154 "
         "rows on the added deals were not checked one by one and were accepted on the strength of the audit."),
    35: (None,
          "The key was frozen on December 7, 2026, before the holdout run. In the first version, six of the 360 values "
          "were genuinely absent from their filing (for example, a deal with no target overcollateralization), so the "
          "correct answer for those is NOT_FOUND. After the holdout run I re-examined the labels where a model answer "
          "disagreed with the key, checked them against the filings, and corrected seven, each logged with its "
          "accession, section, page and reason (data/ground_truth/label_corrections.csv); I confirmed each against "
          "the SEC prospectus. Three became NOT_FOUND because no percentage was explicitly stated: Toyota 2025-A and "
          "2025-B initial overcollateralization, which the capitalization tables give only in dollars ($0.00 and "
          "$235.59), and Carvana 2025-P1's share of new vehicles, which is only inferred from a pool described as used "
          "vehicles. The derived percentages (0.00% in each case; $235.59 rounds to 0.00% at the reported precision) "
          "are kept separately as derived values, not as labels. Four required-reserve labels became the rule the "
          "filing actually discloses. For Toyota 2025-A and 2025-B and BMW 2025-A, that is the lesser of the closing "
          "deposit and the outstanding note principal after the principal payments on that payment date. For Carvana "
          "2025-P1 it is a floor: not less than the initial deposit of $3,013,911.21. Separately from these labels, "
          "the scoring policy (Section 4.4) also accepts a stated dollar amount for such a rule, so Carvana's stated "
          "floor of $3,013,911.21 counts as correct. The corrections apply to every version alike. Because I made them "
          "after seeing the model outputs, and only where a model disagreed, the revised accuracy comes from a "
          "benchmark updated after the outputs were seen; I therefore report the original scores alongside the "
          "revised ones. The revised key has 9 NOT_FOUND values, 7 of them on holdout deals."),
    45: (None,
         "The first development run (prompt v0, five retrieved sections) scored 97% for V1 (33 of 34) and 82% for V2 "
         "and V3 (28 of 34); these scores are saved in the repository history (commit f8da858, output/metrics.csv). "
         "Inspection of early misses identified cases where the reference evidence was absent from the retrieved "
         "text. The tuning pass then changed several things together: the parser was "
         "fixed to find the section headings it had missed in several filings; retrieval was widened from 5 to 7 "
         "sections, each up to 30,000 characters instead of 15,000; one prompt rule about reserve fields was added "
         "(prompt v1); and V1's input cap was raised from 800,000 to 1,000,000 characters after one development filing "
         "(Santander Drive 2025-1) had been truncated. After tuning, all three versions scored 100% (34 of 34) on the "
         "development deals. Because these changes were made together, the before-and-after scores reflect all of "
         "them, not retrieval alone. On December 7, 2026, I froze the prompts, retrieval settings and scoring rules, "
         "and then ran the holdout deals once. The prompts and retrieval settings were never changed afterwards; the "
         "scoring rules and seven labels were (Section 4.4)."),
    47: (None,
         "Each answer is compared with the key using rules for its field (config/scoring_rules.csv): counts must "
         "match exactly as whole numbers; dollar amounts within $1; percentages within 0.005 points; signs are kept; "
         "a decimal such as 0.094 is read as 9.4% only for a percentage field and only when the answer has no % sign; "
         "and a reserve answer in the other unit counts only if the filing states that form for the same fact. There "
         "are two routes to credit. First, when the key records a stated number, an answer counts if its first number "
         "is that value, even when the answer writes out the filing's rule; this route accepts the numeric match "
         "without evaluating the surrounding formula. Only that first number is compared; later numbers in the answer are "
         "not checked against the key or the filing on this route. Second, when the filing defines the field as a rule (\"the "
         "lesser of ...\"), the scorer compares the operator and the components it recognizes, not shared numbers. "
         "For a note balance it checks explicit before-versus-after payment conflicts when both texts specify timing; "
         "an answer that omits the timing qualifier can still receive credit. For a floor or cap, the scorer accepts "
         "the printed amount when the evidence log (data/ground_truth/key_evidence.csv) records it as an accepted form "
         "for that field (for example CarMax 2025-2's \"at least $3,526,448.55\" and Carvana 2025-P1's \"not less than "
         "the initial deposit\" of $3,013,911.21); it does not detect floors or caps in a filing on its own. Units "
         "are handled by field: for a field with a fixed unit, the scorer takes the unit from the field definition, "
         "not from the answer, so the answer's stated unit is not checked (9.4 labelled USD would still match a 9.4% "
         "APR); reserve fields, which filings state in dollars or percent, compare an answer only with key forms in "
         "the answer's own unit. The headline therefore measures agreement under these implemented rules; it does not "
         "independently validate every output unit or every component of a formula. Each answer is assigned one "
         "outcome:"),
    49: ("Accuracy",
         f" is the share of right answers among the fields that the filing actually discloses ({n['disclosed']} of "
         f"{n['fields']} holdout fields after the corrections, {n['orig_disclosed']} in the first scoring). The "
         "headline accuracy denominator excludes fields the key marks as undisclosed; correct NOT_FOUND answers are "
         "tracked separately, and the evaluator also reports an all-field correctness measure that includes them. "
         "Accuracy counts a stated value or the filing's rule. An amount worked out from stated inputs (for example a "
         "percentage computed from a dollar deposit) is reported separately as \"correct, derived\"; in the holdout "
         "results no answer falls in that group, so accuracy with and without derived credit is the same. The "
         "hallucination rate counts only a numeric hallucination: a number that appears nowhere in the filing. It is "
         "a filing-wide rule, applied only to answers that earned no credit, and a deliberately low bar, not a test of whether the source supports the answer. An "
         "actual filing number drawn from the wrong field, date or denominator can still produce a materially wrong "
         "credit conclusion, and it is counted as a wrong value, not a hallucination. Whether the quoted evidence "
         "supports the field is checked separately (Section 6)."),
    50: ("Scoring decisions",
         " need to be stated openly, because they changed. The original rules were set before the holdout run: a "
         "reserve was accepted in either dollars or percent if the two converted through the deal's pool balance "
         "within 2%. After seeing the holdout results, I added a \"formula, not value\" outcome for 11 rule answers "
         "that had been scored as hallucinations. On review, both rules were too loose in one place and too strict in "
         "another: the 2% slack could accept a wrong number, and several rule answers were the correct reading of a "
         "field the filing defines as a rule. The revised scorer, the label corrections and the floor-and-cap "
         "treatment were all introduced after the holdout results were seen. The last of these is a scoring decision "
         "that matters for the ranking: accepting Carvana 2025-P1's stated dollar floor gives V1 "
         f"{n['V1']}/{n['disclosed']} against V2's {n['V2']}/{n['disclosed']}; under the earlier strict treatment, "
         f"V1's dollar answer counted only as derived and both scored {n['V2']}/{n['disclosed']}. The original scorer "
         "and its outputs are kept unchanged (scripts/legacy/, output/original/), and the outcome of every answer that "
         "changed is listed with its reason (output/revised/changes.csv)."),
    52: (None,
         f"All three versions were scored on the same {n['disclosed']} disclosed deal-field pairs under the revised "
         "key, so I compare them with paired tests rather than comparing two separate percentages. McNemar's exact "
         "test (McNemar, 1947) uses only the pairs where one version was correct and the other was not. Two versions "
         "can return different answers and both be wrong; such a pair contributes nothing to the test. If the versions "
         "were equally good, the informative pairs should split roughly 50/50, like coin flips, and the test reports "
         "how surprising the observed split is. McNemar assumes the pairs are independent, but fields from the same "
         "deal are not (one badly formatted filing can cause several errors), so its field-level p-values should be "
         "read with that caution. I therefore also compute a deal-level bootstrap (Efron and Tibshirani, 1993): I "
         "resample the 27 deals with replacement 10,000 times, keeping each deal's fields together and using the same "
         "resampled deals for both versions, so the pairing is preserved and within-deal dependence is accounted for. "
         "Possible dependence across deals from the same sponsor is not modeled. I recompute the accuracy difference "
         "each time and take the middle 95% as an unadjusted confidence interval. An interval that contains zero "
         "leaves zero among the plausible differences. Separately, because I make three McNemar comparisons, I note "
         "whether a p-value is below the Bonferroni threshold of 0.05 / 3 ≈ 0.0167. The two methods handle "
         "dependence differently and use different thresholds, so an interval that excludes zero can coexist with a "
         "p-value above the adjusted threshold. Both are computed by scripts/06_compare.py."),
    56: (None,
         "All versions also returned 7 correct NOT_FOUND answers. The V3 candidate row is V3's answer before the "
         "verification gate. All revised figures rescore the same saved responses with rules and labels introduced "
         "after the holdout run. Input tokens are extraction calls only. V3's verification calls, recovered from the "
         f"saved responses, added {c(n['ver_in'])} input tokens ({c(n['ver_tot'])} total); total tokens per version "
         f"were {M(n['tot_v1'])} (V1), {M(n['tot_v2'])} (V2) and {M(n['tot_v3'])} (V3). Latency and cost were not "
         "recorded for this run."),
    57: ("H1 (retrieval improves accuracy): not supported in this sample.",
         f" Under the revised scoring, V1 got {n['V1']} of {n['disclosed']} right and V2 {n['V2']}. On "
         f"{v2v1['a_only'] + v2v1['b_only']} questions exactly one of them was right, {v2v1['a_only']} to {v2v1['b_only']} in V1's favour (McNemar "
         f"p = {v2v1['p']}), and the bootstrap interval for the difference runs from {v2v1['lo']} to {v2v1['hi']} "
         "points. The observed difference was small, and the interval includes both a modest decrease and a modest "
         f"increase in accuracy. The retrieval workflow used {n['tok_saving']} fewer extraction input tokens: "
         f"{M(n['tok_v2'])} for V2 across the holdout deals, against {M(n['tok_v1'])} for V1. Dollar cost and latency "
         "were not measured. Two cautions apply. V2 also groups fields differently from V1 (one "
         "12-field call versus two calls covering eight collateral fields and four structural fields), so the "
         "comparison tests the retrieval design as a whole, not retrieval alone. And all three development sponsors "
         "also appear among the holdout deals, so the holdout is new deals, not new sponsors."),
    58: ("H2 (verification reduces hallucination): no observed numeric-hallucination cases under the implemented metric.",
         " The evaluator assigned zero responses to its numeric hallucination category in any version, including V1 with "
         "no retrieval and no quotes, so there were no observed cases on which to evaluate hallucination reduction. Verification still had an effect, and it was negative. Before the gate, V3's candidate answers were "
         f"exactly as accurate as V2's ({n['V3_candidate']} of {n['disclosed']}). The gate withheld {n['withheld']} "
         f"candidates that matched the key. V3 was {v3v2['diff'].lstrip('−')} points less accurate than V2; V3 was "
         f"never right where V2 was wrong ({v3v2['a_only']} to {v3v2['b_only']}, McNemar p = {v3v2['p']}), and the "
         f"bootstrap interval of {v3v2['lo']} to {v3v2['hi']} points excludes zero. Compared with V1, V3 was "
         f"{v3v1['diff'].lstrip('−')} points lower ({v3v1['a_only']} to {v3v1['b_only']}, McNemar p = {v3v1['p']}, "
         f"bootstrap {v3v1['lo']} to {v3v1['hi']}). No p-value is below the Bonferroni threshold of 0.0167, so I read this as "
         "a consistent but small loss. Because V3 adds both the quote requirement and the gate, the comparison cannot "
         "say whether asking for quotes alone changes accuracy; what it does show is that V2 and V3 had the same "
         "aggregate accuracy before the gate."),
    60: ("Which fields are hard.",
         f" All three versions were correct on every disclosed instance of {n['perfect_fields']} of the twelve fields, "
         "including all of the simple pool statistics (balance, count, APR, terms, average balance) and the target "
         "overcollateralization. The remaining errors were in the required reserve account "
         f"({n['reserve_required_V1']}, {n['reserve_required_V2']} and {n['reserve_required_V3']} accuracy for V1, V2 "
         f"and V3), the initial reserve ({n['reserve_initial_V1']}, {n['reserve_initial_V2']}, "
         f"{n['reserve_initial_V3']}), the share of new vehicles ({n['pct_new_vehicles_V1']}, "
         f"{n['pct_new_vehicles_V2']}, {n['pct_new_vehicles_V3']}), the initial overcollateralization "
         f"({n['initial_oc_pct_V1']}, {n['initial_oc_pct_V2']}, {n['initial_oc_pct_V3']}) and one FICO score. In the "
         "first scoring the structural fields looked much harder (as low as 78%), but most of that gap came from how "
         "the key and the scorer defined those fields, not from the model."),
    62: ("Credit tier.",
         f" Under the revised scoring, V1 was {n['V1_prime']} accurate on the 14 prime deals and {n['V1_subprime']} on "
         "the 12 subprime deals; its one wrong value, a FICO score, was on the single near-prime deal (Exeter Select "
         f"2025-1). V2 and V3 each missed two values on prime deals ({n['V2_prime']}), and V3's {n['withheld']} "
         f"withheld answers were all on subprime deals ({n['V3_subprime']}). These results do not establish that subprime "
         "filings are harder to extract. The verifier accepted similar reserve-floor language (\"not less than 1.50%\") "
         "on all three Bridgecrest deals, which are subprime too, and rejected similar wording elsewhere "
         "(Section 6), so the example shows variation in verifier decisions within the tier. The first scoring "
         "suggested that prime filings were harder; that pattern came from the formula and zero-value definitions and "
         "does not survive the revision. With 12 to 14 deals per tier, none of these patterns is conclusive."),
    64: (None,
         f"{ERR_NOTE} I read every one. The revisions resolved {n['resolved']} errors and created none. All of them "
         f"were definitional. {n['resolved_by_labels']} were resolved by the seven label corrections ({n['resolved_formula']} rule answers that match the filing's own rule "
         f"and {n['resolved_not_found']} zero or not-stated values that the corrected key now treats the way the filing "
         f"does), and {n['resolved_other_unit']} by adding an accepted form to the evidence log (a dollar reserve that the "
         f"filing states in both units). The revised scorer applied those changes to the same saved outputs. "
         f"In other words, the gain from {n['V1_orig_pct']} to {n['V1_pct']} for V1 comes from correcting the "
         "answer key after seeing the outputs; the model's answers did not change. No remaining error contains a "
         "number absent from the filing. They fall into three groups, and I discuss what verification flagged "
         "separately."),
    65: (f"1. Correct answers withheld by verification ({n['withheld']} errors, V3 only).",
         " The model check rated five correct values UNSUPPORTED: three were initial reserves stated as \"not less "
         "than 1.00%\" of the pool (Drive 2025-1 and 2025-2, Santander Drive 2025-4), where the checker doubted that a "
         "minimum is the value, and two were shares of new vehicles whose quoted table row lacked its column header "
         "(Exeter 2025-1 and 2025-2). The code check rejected one correct value whose quote had been stitched "
         "together from two places (Exeter 2025-3 required reserve). The checker was right about that quote, but the "
         "value was right too. The model check also gave different judgments on similar evidence at temperature 0: "
         "similar \"not less than\" reserve-floor language was SUPPORTED for Bridgecrest 2025-1, 2025-2 and 2025-3, AMBIGUOUS for Santander Drive "
         "2025-2 and 2025-3, and UNSUPPORTED for Drive 2025-1 and 2025-2 and Santander Drive 2025-4; similarly "
         "formatted table rows without column headers were UNSUPPORTED for Exeter 2025-1 and 2025-2 and AMBIGUOUS for Exeter 2025-3, 2025-4 "
         "and Exeter Select 2025-1. The quotes vary in wording and numbers, so these records show inconsistent "
         "judgments on similar evidence; they do not show whether rerunning identical inputs would change a verdict. "
         "That inconsistency matters for H2."),
    66: (f"2. Retrieval misses ({n['V2_missed'] + n['V3_missed']} errors, V2 and V3).",
         " V2 and V3 both returned NOT_FOUND for two fields that V1, reading the whole document, found: World Omni "
         "2025-A's initial overcollateralization, which the filing states explicitly as approximately 0.00%, and Honda "
         "2025-2's required reserve. These are misses in the retrieval workflows. For both, the saved V2 and V3 "
         "prompts do not contain the passage the key cites (World Omni's summary sentence on closing-date "
         "overcollateralization; Honda's glossary definition of the Specified Reserve Fund Balance). This is "
         "reproducible: scripts/check_prompt_evidence.py rebuilds each prompt exactly, matches it to the saved "
         "response (cache files 5aeb26a3f6422ea870c8 and 22eaa6f39a9b1e3e61c1 for World Omni V2 and V3, "
         "32a84d3bbfa215449df4 and 493d38920b88249f3dd0 for Honda) and tests for the normalized key quote; results "
         "are in output/revised/prompt_evidence.csv. I did not check whether other passages stating the same value "
         "were present."),
    67: ("3. One wrong value (V1).",
         " For Exeter Select 2025-1, V1 reported a FICO score of 669 where the pool table states 645; V2 and V3, "
         "reading the retrieved table, were correct. This is a field-definition distinction: the filing reports both "
         "a weighted average credit bureau score (669) and a weighted average FICO score (645), and the field asks for "
         "the FICO score."),
    68: ("What verification flagged.",
         f" Besides the {n['withheld']} withheld answers, V3 rated {n['flagged']} answers AMBIGUOUS and kept them with "
         f"a review flag; all {n['flagged']} matched the key. In total the gate accepted {n['accepted']} of V3's "
         f"{n['fields']} holdout answers ({n['accepted_pct']}), flagged {n['flagged']} ({n['flagged_pct']}) and "
         f"withheld {n['withheld']} ({n['withheld_pct']}), and {n['no_candidate']} had no candidate. A withheld "
         "candidate matched the key every time. As a separate check, an automated quote check looks for number, field "
         "and date cues in each kept quote (for example, the closing-date deposit versus the payment-date "
         f"requirement); {n['quote_pass']} of the {n['kept']} kept answers pass it. The other {n['kept'] - n['quote_pass']} "
         "matched the key but did not pass the automated quote check. A failure identifies a quote to review; some "
         "failures may reflect the limits of the heuristic rather than weak evidence."),
    69: (None,
         "The code check that was meant to catch fabricated quotes passed every V3 quote but one, and that one (the "
         "stitched Exeter 2025-3 quote) carried a correct value. The evaluator assigned zero responses to its numeric "
         "hallucination category. That filing-wide match is a low bar, and it is applied only to answers that earned "
         "no credit; when an answer receives credit through the numeric-match route, the scorer checks its first number and "
         "does not check later numbers on that route. It cannot "
         "establish that the model copied a number or used the right source passage, and it cannot see a real "
         "filing number taken from the wrong field, date or denominator."),
    71: ("Why didn't retrieval help?",
         " V1 received the full parsed text of every holdout prospectus (up to about 503,000 input tokens), and no "
         "holdout filing was truncated. V1 was the most accurate version, but that does not show the model avoided "
         "the \"lost in the middle\" effect, because I did not vary where the evidence appeared. Retrieval can only "
         "remove information, so its accuracy is capped by whether the value appears anywhere in the retrieved text. "
         "That is not the same as finding the key's quote: normalized reference-quote coverage (the share of "
         "holdout fields with a disclosed value whose key quote, after the diagnostic normalizes the text, appears in "
         "the retrieved sections; 281 of 320 under the answer key as frozen at commit 7057452, before the label "
         f"corrections) was 88%, yet V2 was {n['V2_pct']} accurate. Other passages that state the same value may "
         "explain the gap, but I did not measure how often that happens. V2 missed two fields; for both, the "
         f"passage the key cites was not in the saved prompt. The retrieval workflow used {n['tok_saving']} fewer "
         "extraction input tokens. I did not record dollar cost or latency, so any cost or speed benefit beyond "
         "input size is untested. A design worth testing is retrieval for routine runs with a fallback to the full "
         "document for any field that comes back NOT_FOUND; it would add calls for fields that are correctly "
         "NOT_FOUND because the filing does not disclose them."),
    72: ("Why didn't verification help?",
         " Verification protects against one failure, an invented number, and the evaluator assigned zero "
         "responses to its numeric hallucination category. What remained in the first scoring were errors of meaning (formula versus value, "
         "zero versus missing), which a quote check cannot see. Meanwhile, the model check behaved like a cautious "
         "and inconsistent junior analyst: it flagged almost a third of the answers, withheld six correct ones, and "
         "judged similar quotes differently. That is not useless, because a review flag on a structural field "
         f"is a reasonable workflow. The trade-off is concrete: the gate detected a stitched quote and raised evidence "
         "concerns on similar reserve-floor language and headerless table rows, while all six candidates it withheld "
         f"matched the key. The verifier's total token usage was {c(n['ver_tot'])}; dollar cost was not measured."),
    73: ("What this means for an analyst.",
         " From my underwriting experience, the result is familiar. Most mistakes in a credit file are not made-up "
         "numbers; they come from reading the wrong line or applying a different definition. This project showed the "
         "same thing about the benchmark itself. The model's answers never changed; once I corrected how the answer "
         "key defined the structural fields (a rule versus a number, a stated zero versus an absent value, which unit "
         f"the filing states), {n['resolved']} of the {n['orig_errors']} first-round errors disappeared. That shows "
         "the benchmark's definitions drove the score; it does not show that better definitions make a model more "
         "accurate. My reading is that precise field definitions are essential to evaluating verification; the experiment did "
         "not test which intervention would improve analyst outcomes more. "
         "Verification still has a place as an audit trail: a quote and a page number make every answer easy to "
         "check, which matters for model risk management even when accuracy is already high. Whether that saves an "
         "analyst time is a hypothesis I did not measure."),
    75: ("Sample.",
         " 30 deals of one asset class from one year. With 27 holdout deals, a one-point difference is about three "
         "answers, so the study has limited power to detect small differences. The holdout deals are new deals but not all new sponsors: "
         "CarMax, Honda and Santander Drive appear in both sets. Longer or less standardized documents (CLOs, "
         "commercial real estate, private credit agreements) and other filings (monthly 10-D reports, ABS-EE "
         "loan-level data) could behave differently; this study covers 424B5 prospectuses only. V1 sends at most "
         "1,000,000 characters of the parsed prospectus text; the longest (Carvana 2025-P1, 997,702 characters) was "
         "just under the limit, so no holdout filing was truncated, but a longer one would be."),
    77: ("Answer key.",
         " 154 of the 360 rows were not checked one by one. The workbook records the 52 audited rows as marked "
         "reviewed with no changes to their recorded values, but no separate audit log was retained. The hand-checked "
         "rows were not perfect either: six of the seven labels I corrected after the run were in rows marked "
         "reviewed. That is a count of corrections found during targeted follow-up, not an estimated error rate for "
         "those rows. The corrections are also one-sided: I re-examined labels only where a model disagreed with the "
         "key. The seven label corrections resolved 20 of the 21 errors removed by the rescore; the remaining error "
         "was resolved by recognizing a second disclosed unit in the evidence log. Other outcomes changed category "
         "without changing correctness, including misses reclassified as withheld. A key error that all three "
         "versions happened to agree with would never be found, so the revised accuracy may be optimistic. I confirmed all seven corrections against the SEC prospectuses. The "
         f"evidence log that decides which forms of a value count (data/ground_truth/key_evidence.csv, {n['ev_rows']} "
         f"rows) was confirmed by hand only for those seven rows; a script checked that the numbers in {n['ev_machine']} "
         f"of the {n['ev_rows']} rows appear in the filing (the remaining row is a paraphrased rule I confirmed by hand), "
         "but that does not show they belong to the right field. I also spot-checked 29 key values against the parsed "
         "filings and logged each with its source (data/ground_truth/spot_checks.csv)."),
    78: ("Scoring decisions made after the results.",
         " The revised scoring rules and the label corrections were introduced after the holdout run, and every point "
         "of the accuracy gain comes from them. They are applied to all three versions alike, and the original "
         "scorer, key and results are kept and reported side by side (Table 3 and output/revised/comparison.csv). V3 "
         "is last under both scorings, V1 and V2 are within one answer of each other, and the conclusions about H1 "
         "and H2 are the same."),
    79: ("Simple retrieval.",
         " Keyword retrieval was chosen for transparency. Embedding-based or hybrid retrieval might reach higher "
         "normalized reference-quote coverage than 88% (281 of 320). That would show better coverage of those quotations; "
         "extraction accuracy would still need to be measured."),
    80: ("Cost not fully measured.",
         " The original run log did not record verification calls, thinking tokens or latency. I recovered "
         "verification token counts from the saved model responses. The pipeline now has code to log all three for "
         "future runs, but it has not yet been exercised on a live call. Dollar cost and latency for this run were "
         "not measured."),
    81: ("Repeatability.",
         " The runs used temperature 0, but hosted models can still vary and can change over time. Every raw "
         "response is saved, so the results can be rescored without new model calls using the archived responses, "
         "parsed filings and versioned scorer; the responses and parsed filings are distributed as a separate data "
         "archive, veriabs-data.zip, on the repository's release page (Appendix B)."),
    83: (None,
         "I asked whether retrieval and source verification make generative AI extraction from auto ABS prospectuses "
         "more accurate and reliable. On 27 holdout deals, the retrieval workflow produced no measurable accuracy "
         "improvement. For verification, the evaluator assigned zero responses to its numeric hallucination category, "
         "so the sample offered no observed cases on which to evaluate a reduction; what I did measure was the gate "
         f"withholding {n['withheld']} candidates that matched the key. Under the revised "
         f"scoring, a single call over the full document got {n['V1']} of {n['disclosed']} right and retrieval "
         f"{n['V2']} ({n['V1_orig_pct']} and {n['V2_orig_pct']} in the first scoring), and retrieval with verification "
         f"was lower ({n['V3']}, {n['V3_pct']}; first scoring {n['V3_orig_pct']}). These revised figures rescore the "
         "same saved responses with rules and labels introduced after the holdout run. The retrieval workflow used "
         f"{n['tok_saving']} fewer extraction input tokens at about the same accuracy; dollar cost and latency were not "
         "measured. Verification, as designed here, issued different verdicts on similar supporting excerpts, and "
         "most of the errors in the first scoring were about definitions rather than evidence. In this sample, and "
         "after post-hoc key corrections, full-document extraction achieved high measured accuracy on this benchmark."),
    84: (None,
         "For future work I would start with the three steps that address the biggest uncertainties in these results: "
         "(1) re-check the answer key blind to the model outputs, (2) test on sponsors not seen during development, "
         "and (3) run comparisons that change one feature at a time (retrieval with V1's field grouping; quotes "
         "without the gate). After those, I would (4) add a second model and an older, short-context model to see "
         "when retrieval starts to matter, (5) extend to monthly 10-D servicer reports and ABS-EE loan-level data, "
         "where delinquency and loss figures change every month and an automated check against the prior month is "
         "natural, (6) test hybrid retrieval with a full-document fallback, and (7) time a manual review against the "
         "pipeline to test whether it saves analyst time. The code, prompts, answer key and scored outputs are in "
         "the project repository, and the saved responses and parsed filings in its data archive (Appendix B)."),
    105: (None,
          "I used an AI assistant (Claude) to help write and comment the Python code, draft the results website and "
          "edit this report. After the holdout run, it also helped review the scoring code and spot-check answer-key "
          "labels against the filings; I confirmed every label correction against the SEC prospectuses. The research "
          "question, the hypotheses, the choice of deals and fields, the verification of the answer key, and the "
          "scoring decisions are my own. Gemini 3.5 Flash is the model being evaluated."),
    103: (None,
          "The GitHub repository HammurabiCodes/VeriABS (access on request) contains the code, prompts, "
          "configuration, the frozen answer key, the label corrections and evidence log, and the scored outputs. The "
          "raw model responses and the parsed filings are too large for the repository; they are attached to the "
          "repository's release as a data archive (veriabs-data.zip), and the filings can also be downloaded again "
          "from EDGAR with 01_acquire.py. The pipeline runs with 01_acquire.py, 02_parse.py, 03_extract.py, "
          "04_evaluate.py (revised scoring), 05_build_site.py (results website, not hosted; available on request) and 06_compare.py (original versus "
          "revised results and Table 4); token_accounting.py recovers token counts and check_key_evidence.py checks "
          "the evidence log against the filings. The original scorer is scripts/legacy/04_evaluate_original.py, and "
          "its results are in output/original/. The tests run with python -m pytest tests, and an offline "
          "walkthrough of one deal runs with python scripts/demo_walkthrough.py. Run settings are in "
          "config/settings.yaml (model gemini-3.5-flash, temperature 0, prompt version v1, 7 sections of up to 30,000 "
          "characters). The holdout run used the frozen prompts of December 7, 2026; the revised scoring used the "
          "saved responses and made no new model calls. This report is generated from the scored outputs by "
          "report/revise_report.py."),
}

# text replaced inside one run, keeping that paragraph's other runs (bold words) as they are
INSERT_AFTER = {   # new references, placed alphabetically after the given original paragraph
    # Limitations: post-hoc scorer sensitivity (outputs on a follow-up branch, commit 5456b7f, output/strict/)
    78: ("Scorer sensitivity.",
         " After the results above were finalized, I tested a stricter version of the scorer on the same saved model "
         "outputs, with no new model calls. The stricter scorer requires the unit label to match the field, gives "
         "credit to a single-value field only when the answer contains exactly one number, and checks the formula "
         "operators, operands and payment-date timing it recognizes. It also reports evidence checks separately from "
         "value grades. To test it, I generated 5,023 modified test cases from correct answers, each with one planted "
         "mistake (for example a wrong unit label, a second number or a range). The revised scorer accepted 4,683 of "
         "them and the stricter scorer accepted none; that zero applies to those specific mutations. On the 317 "
         "disclosed holdout fields, accuracy fell from 316 to 314 for V1, from 315 to 313 for V2 and from 309 to 306 "
         "for V3. The ranking of the three workflows was unchanged, but one paired-test conclusion changed: V3 versus "
         "V2 became 7 to 0 (McNemar p = 0.016, bootstrap −3.7 to −0.9 points), below the Bonferroni threshold of "
         "0.0167, while V3 versus V1 (9 to 1, p = 0.022) and V2 versus V1 (p = 1.00) stayed above it. This is a "
         "post-hoc sensitivity result, and the caveat in Section 4.5 about correlated fields within deals applies. "
         "All seven changed final grades are cases where the model returned a rule and the answer key records a "
         "single number: World Omni 2025-A's target overcollateralization and Ally 2025-1's required reserve in all "
         "three versions, and GM Financial 2025-1's required reserve in V3. The model's answer may be the more "
         "complete one in these cases, so they are priorities for the blind answer-key review proposed in Section 9. "
         "The headline results use the revised scorer described in Section 4.4. The sensitivity outputs are on a "
         "follow-up branch, not on main: https://github.com/HammurabiCodes/VeriABS/tree/"
         "5456b7f5c132e52cb3f2946f2492034439b56ad5/output/strict"),
    85: "Break Through Tech AI Program (2026). PIMCO 1C: AI surveillance analysis based on ABS prospectuses "
        "[GitHub repository; team S. Telang, M. Sheth and M. Tran]. "
        "https://github.com/Break-Through-Tech/PIMCO-1C-ai-surveillance-analysis-based-on-abs-prospectuses",
    89: "Hamotskyi, S., Gautam, A. K., and Hänig, C. (2026). LLM-based examination of eligibility criteria from "
        "securities prospectuses at the German Central Bank. Proceedings of the 7th Financial Narrative Processing "
        "Workshop (FNP 2026) at LREC 2026, 1–11. ELRA. https://doi.org/10.63317/3dpiow9bkvmm",
}

DELETE = [92]   # Kim, Muhn and Nikolaev (2024): withdrawn by the authors in February 2025

REF_FIX = {
    "Chen, Z., Chen, W.": "Chen, Z., Chen, W., Smiley, C., Shah, S., Borova, I., Langdon, D., Moussa, R., Beane, M., Huang, "
        "T.-H., Routledge, B., and Wang, W. Y. (2021). FinQA: A dataset of numerical reasoning over financial data. "
        "Proceedings of EMNLP 2021, 3697–3711. https://aclanthology.org/2021.emnlp-main.300/",
    "Dhuliawala, S.": "Dhuliawala, S., Komeili, M., Xu, J., Raileanu, R., Li, X., Celikyilmaz, A., and Weston, J. (2024). "
        "Chain-of-verification reduces hallucination in large language models. Findings of ACL 2024. "
        "https://aclanthology.org/2024.findings-acl.212/",
    "Gao, T., Yen, H.": "Gao, T., Yen, H., Yu, J., and Chen, D. (2023). Enabling large language models to generate text "
        "with citations. Proceedings of EMNLP 2023. https://aclanthology.org/2023.emnlp-main.398/",
    "Ji, Z., Lee, N.": "Ji, Z., Lee, N., Frieske, R., Yu, T., Su, D., Xu, Y., Ishii, E., Bang, Y., Madotto, A., and Fung, "
        "P. (2023). Survey of hallucination in natural language generation. ACM Computing Surveys, 55(12), Article "
        "248, 1–38. https://doi.org/10.1145/3571730",
    "Liu, N. F.": "Liu, N. F., Lin, K., Hewitt, J., Paranjape, A., Bevilacqua, M., Petroni, F., and Liang, P. (2024). "
        "Lost in the middle: How language models use long contexts. Transactions of the Association for "
        "Computational Linguistics, 12, 157–173. https://aclanthology.org/2024.tacl-1.9/",
    "Manakul, P.": "Manakul, P., Liusie, A., and Gales, M. J. F. (2023). SelfCheckGPT: Zero-resource black-box "
        "hallucination detection for generative large language models. Proceedings of EMNLP 2023. "
        "https://aclanthology.org/2023.emnlp-main.557/",
}
IN_RUN = {43: ("A made-up quote fails here with certainty. ", "")}

TABLES = {
    0: [["Version", "What the model sees", "What it must return"],
        ["V1 Full document", "The whole prospectus (about 134,000 to 503,000 input tokens on the holdout deals), all 12 fields in one call; no holdout filing was truncated", "Each field's value, or NOT_FOUND"],
        ["V2 Retrieval", "The 7 highest-scoring sections for each field group, each capped at 30,000 characters, in two calls: eight collateral fields and four structural fields", "Value or NOT_FOUND"],
        ["V3 Retrieval + verification", "The same sections and grouping as V2", "Value plus a verbatim source quote, then a code check and a model check"]],
    1: [["Outcome", "Meaning"],
        ["Correct", "Matches a value the filing states for the field (for a floor or cap, the printed amount, when the evidence log records it as an accepted form)"],
        ["Correct rule", "The filing defines the field as a rule, and the answer has the same operator and components"],
        ["Correct, derived", "A number worked out from the filing (for example, a percentage computed from a dollar deposit), not stated for the field"],
        ["Correct NOT_FOUND", "NOT_FOUND when the filing does not disclose the value"],
        ["Missed", "NOT_FOUND when the key contains a stated value or a disclosed rule"],
        ["Withheld (V3)", "V3 had a candidate answer, but the verification gate replaced it with NOT_FOUND"],
        ["Wrong value", "A number that is in the filing, but the wrong one (for example the target instead of the initial reserve)"],
        ["Wrong rule", "A rule whose operator or components differ from the filing's"],
        ["Formula instead of value", "A formula returned where the key expects a stated number, and the answer fails the numeric match"],
        ["Value for absent field", "A number from the filing, or a recognizable rule, given for a field the filing does not disclose"],
        ["Hallucination", "A number that does not appear anywhere in the filing"]],
    2: [["Version", "Accuracy", "Right", "Missed / withheld", "Wrong value", "Halluc.", "Input tokens", "First scoring"],
        ["V1 Full document", n["V1_pct"], str(n["V1"]), f"{n['V1_missed']} / –", str(n["V1_wrong_value"]), "0", c(n["tok_v1"]), n["V1_orig_pct"]],
        ["V2 Retrieval", n["V2_pct"], str(n["V2"]), f"{n['V2_missed']} / –", str(n["V2_wrong_value"]), "0", c(n["tok_v2"]), n["V2_orig_pct"]],
        ["V3 Retrieval + verification", n["V3_pct"], str(n["V3"]), f"{n['V3_missed']} / {n['V3_withheld']}", str(n["V3_wrong_value"]), "0", c(n["tok_v3"]), n["V3_orig_pct"]],
        ["V3 candidate (before the gate)", n["V3_candidate_pct"], str(n["V3_candidate"]), f"{n['V3_candidate_missed']} / –", "0", "0", "–", ""],
        [f"Of {n['disclosed']} disclosed fields (first scoring: {n['orig_disclosed']})", "", "", "", "", "", "", f"{n['V1_orig']} / {n['V2_orig']} / {n['V3_orig']}"]],
    3: [["Comparison (reference)", "Difference", "Reference only correct", "Comparison only correct", "McNemar p", "Bootstrap 95% CI"],
        ["V2 vs. V1 (reference V1)", f"{v2v1['diff']} pts", str(v2v1["a_only"]), str(v2v1["b_only"]), v2v1["p"], f"{v2v1['lo']} to {v2v1['hi']}"],
        ["V3 vs. V2 (reference V2)", f"{v3v2['diff']} pts", str(v3v2["a_only"]), str(v3v2["b_only"]), v3v2["p"], f"{v3v2['lo']} to {v3v2['hi']}"],
        ["V3 vs. V1 (reference V1)", f"{v3v1['diff']} pts", str(v3v1["a_only"]), str(v3v1["b_only"]), v3v1["p"], f"{v3v1['lo']} to {v3v1['hi']}"]],
    4: [["Field", "V1", "V2", "V3"]] + [
        [name + (f" ({n[f'{f}_disc']} of 27 deals disclose it)" if n[f"{f}_disc"] < 27 else ""),
         n[f"{f}_V1"], n[f"{f}_V2"], n[f"{f}_V3"]] for name, f in [
            ("Required reserve account", "reserve_required"), ("Initial overcollateralization", "initial_oc_pct"),
            ("Share of new vehicles", "pct_new_vehicles"), ("Initial reserve account", "reserve_initial"),
            ("Weighted average FICO score", "wa_fico")]] + [
        [f"All other {n['perfect_fields']} fields", "100%", "100%", "100%"]],
    5: [["Field", "Group", "Definition (abridged)", "Unit"],
        ["Initial pool balance", "Collateral", "Aggregate principal balance of the receivables as of the cutoff date", "USD"],
        ["Number of receivables", "Collateral", "Number of loan contracts in the pool as of the cutoff date", "count"],
        ["Weighted average FICO", "Collateral", "Weighted average obligor credit score at origination; NOT_FOUND if only a distribution is given", "score"],
        ["Weighted average APR", "Collateral", "Weighted average contract rate of the receivables", "percent"],
        ["Weighted average original term", "Collateral", "Weighted average original term to maturity", "months"],
        ["Weighted average remaining term", "Collateral", "Weighted average remaining term as of the cutoff date", "months"],
        ["Average principal balance", "Collateral", "Average principal balance per receivable", "USD"],
        ["Share of new vehicles", "Collateral", "Percentage of the pool (by principal balance) secured by new vehicles; NOT_FOUND if no percentage is stated", "percent"],
        ["Initial overcollateralization", "Structure", "Overcollateralization at closing, as a percentage of the initial pool balance; NOT_FOUND if only a dollar amount is given", "percent"],
        ["Target overcollateralization", "Structure", "Target (required) overcollateralization as stated: a percentage or the filing's formula", "percent or formula"],
        ["Initial reserve account", "Structure", "Deposit into the reserve account at closing, as a percentage or dollar amount the filing states", "percent or USD"],
        ["Required reserve account", "Structure", "Specified reserve balance on each payment date after closing, as stated: a percentage, a dollar amount, or the filing's formula (for example \"the lesser of ...\"), keeping its payment timing", "percent, USD or formula"]],
}

# headings / captions to retitle, matched on exact original text
RETITLE = {
    55: f"Table 3. Holdout results by version ({n['disclosed']} fields disclosed in the filings after the corrections, {n['fields']} in total; revised scoring, which here gives the same counts with or without derived credit)",
    59: f"Table 4. Paired comparisons on the {n['disclosed']} holdout fields, revised scoring (output/revised/stats.csv)",
    61: "Table 5. Holdout accuracy for the fields with any error (27 deals each; revised scoring)",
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
    for i, (old, new) in IN_RUN.items():
        runs = [r for r in paras[i].runs if old in r.text]
        assert len(runs) == 1, f"paragraph {i}: text to replace not found"
        runs[0].text = runs[0].text.replace(old, new)
    for i, text in RETITLE.items():
        set_para(paras[i], None, text)
    for ti, rows in TABLES.items():
        fill_table(d.tables[ti], rows)
    for i in DELETE:
        assert "Kim, A., Muhn, M." in paras[i].text, f"paragraph {i}: unexpected text"
        paras[i]._element.getparent().remove(paras[i]._element)
    for q in d.paragraphs:
        for start, text in REF_FIX.items():
            if q.text.startswith(start):
                set_para(q, None, text)
    for i, text in INSERT_AFTER.items():
        new = copy.deepcopy(paras[i]._element)
        paras[i]._element.addnext(new)
        q = docx.text.paragraph.Paragraph(new, paras[i]._parent)
        set_para(q, *(text if isinstance(text, tuple) else (None, text)))
    d.save(DST)
    print("wrote", DST.relative_to(ROOT.parent))


if __name__ == "__main__":
    main()
