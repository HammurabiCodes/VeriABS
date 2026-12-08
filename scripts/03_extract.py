"""
Step 3 - EXTRACT: run the three versions of the experiment on each deal.

    V1 baseline      the whole prospectus (up to max_input_chars) + the field list
    V2 retrieval     only the top sections for each field group, picked by keyword score
    V3 verification  V2's sections, plus a required source quote that is checked twice:
                       (a) by code: is the quote really in the filing, and is the number in the quote?
                       (b) by the model: does the quote support this field's definition?

Every version uses the same model, temperature and output format (config/settings.yaml),
so the only thing that changes between them is the METHOD. That is what makes it an experiment.

Output: output/extractions.csv (one row per deal x field x version) and output/run_log.csv.

How to run (after 01_acquire.py and 02_parse.py):
    python scripts/03_extract.py --split development      # the 3 tuning deals
    python scripts/03_extract.py --split holdout          # only after prompts are frozen
    python scripts/03_extract.py --deals CARMX_2025-1 --versions V1
"""

import argparse
import csv
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from llm import SETTINGS, GeminiError, generate

PROJECT_DIR = Path(__file__).resolve().parent.parent
PROC_DIR = PROJECT_DIR / "data" / "processed"
OUT_DIR = PROJECT_DIR / "output"
PROMPTS = PROJECT_DIR / "prompts"

DICT = pd.read_csv(PROJECT_DIR / "config" / "data_dictionary.csv", dtype=str).fillna("")
GROUPS = ["collateral", "structure"]


# ---------- prompts and output format ---------------------------------------------------------

def field_list(group: str | None) -> str:
    rows = DICT if group is None else DICT[DICT.group == group]
    return "\n".join(f"- {r.field_id}: {r.definition} (unit: {r.unit}). {r.not_found_rule}." for r in rows.itertuples())


def schema(group: str | None, with_quote: bool) -> dict:
    """The JSON shape Gemini must return: one object per field (structured output)."""
    ids = list(DICT.field_id if group is None else DICT[DICT.group == group].field_id)
    item = {"type": "object",
            "properties": {"field_id": {"type": "string", "enum": ids},
                           "value": {"type": "string"},
                           "unit": {"type": "string"}},
            "required": ["field_id", "value", "unit"]}
    if with_quote:
        item["properties"]["source_quote"] = {"type": "string"}
        item["required"].append("source_quote")
    return {"type": "object", "properties": {"fields": {"type": "array", "items": item}}, "required": ["fields"]}


def build_prompt(document: str, group: str | None, with_quote: bool) -> str:
    quote_rule = (PROMPTS / "quote_rule_v3.txt").read_text() if with_quote else ""
    return (PROMPTS / "extract.txt").read_text().format(
        quote_rule=quote_rule, fields=field_list(group), document=document)


# ---------- retrieval (V2 and V3) -------------------------------------------------------------

def retrieve(sections: list[dict], group: str) -> list[dict]:
    """Score every section by keyword hits (heading hits count 5x) and keep the top k.

    Why keywords and not embeddings: the method is transparent (you can see exactly why a
    section was chosen), costs nothing, and prospectuses use very standard vocabulary.
    """
    kws = SETTINGS["retrieval"]["keywords"][group]
    scored = []
    for s in sections:
        body, head = s["text"].lower(), s["heading"].lower()
        score = sum(body.count(k) for k in kws) + 5 * sum(head.count(k) for k in kws)
        if score:
            scored.append((score, s))
    top = sorted(scored, key=lambda x: -x[0])[: SETTINGS["retrieval"]["top_k_sections"]]
    top = sorted((s for _, s in top), key=lambda s: s["section_id"])  # back into reading order
    return top


def sections_to_text(secs: list[dict]) -> str:
    cap = SETTINGS["retrieval"]["max_section_chars"]
    return "\n\n".join(f"## {s['heading']} (page {s['page_start']})\n{s['text'][:cap]}" for s in secs)


# ---------- verification (V3) -----------------------------------------------------------------

def squash(t: str) -> str:
    """Lower-case, drop symbols and spacing, so 'FICO® score | 759.1' matches 'FICO score 759.1'."""
    return re.sub(r"[^a-z0-9.%]", "", t.lower())


def number_tokens(value: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", value.replace(",", ""))


def code_check(value: str, quote: str, full_text: str) -> str:
    """Objective check, no AI: returns PASS, QUOTE_NOT_IN_FILING or VALUE_NOT_IN_QUOTE."""
    if not quote or squash(quote) not in squash(full_text):
        return "QUOTE_NOT_IN_FILING"
    quote_nums = set(number_tokens(quote))
    for n in number_tokens(value):
        # accept 9.4 vs 9.40, and 1515152457.31 vs 1,515,152,457.31
        if not any(abs(float(n) - float(q)) < 1e-9 for q in quote_nums):
            return "VALUE_NOT_IN_QUOTE"
    return "PASS"


VERIFY_SCHEMA = {"type": "object",
                 "properties": {"status": {"type": "string", "enum": ["SUPPORTED", "AMBIGUOUS", "UNSUPPORTED"]},
                                "reason": {"type": "string"}},
                 "required": ["status", "reason"]}


def usage_row(deal_id: str, version: str, note: str, prompt: str, out: dict) -> dict:
    """One run-log row. Since 2026-12-07 it also records thinking tokens, total tokens and latency
    (added, not yet exercised on a live call: cached calls have no latency),
    and verifier calls are logged too (before, V3 token totals left the verifier out)."""
    u = out["usage"]
    return {"time_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "deal_id": deal_id,
            "version": version, "call": note, "model": SETTINGS["model"],
            "temperature": SETTINGS["temperature"], "prompt_version": SETTINGS["prompt_version"],
            "prompt_chars": len(prompt), "input_tokens": u.get("promptTokenCount", ""),
            "output_tokens": u.get("candidatesTokenCount", ""), "cached": out["cached"],
            "thinking_tokens": u.get("thoughtsTokenCount", ""), "total_tokens": u.get("totalTokenCount", ""),
            "latency_s": out.get("latency_s", ""), "call_type": "verifier" if note.startswith("verifier") else "extraction"}


def model_check(field_id: str, value: str, unit: str, quote: str, log: list | None = None, deal_id: str = "") -> dict:
    d = DICT[DICT.field_id == field_id].iloc[0]
    prompt = (PROMPTS / "verify_v3.txt").read_text().format(
        field_name=d.field_name, definition=d.definition, value=value, unit=unit, quote=quote)
    out = generate(prompt, VERIFY_SCHEMA)
    if log is not None:
        log.append(usage_row(deal_id, "V3", f"verifier: {field_id}", prompt, out))
    return json.loads(out["text"])


# ---------- running one deal ------------------------------------------------------------------

def parse_fields(text: str) -> dict:
    try:
        return {f["field_id"]: f for f in json.loads(text)["fields"]}
    except (json.JSONDecodeError, KeyError, TypeError):
        return {}


def run_deal(deal_id: str, versions: list[str], log: list[dict]) -> list[dict]:
    full_text = (PROC_DIR / deal_id / "full_text.txt").read_text(encoding="utf-8")
    sections = [json.loads(l) for l in (PROC_DIR / deal_id / "sections.jsonl").read_text(encoding="utf-8").splitlines()]
    rows = []

    def record(version, fid, f, **extra):
        rows.append({"deal_id": deal_id, "field_id": fid, "version": version,
                     "value": (f or {}).get("value", "NOT_FOUND") or "NOT_FOUND",
                     "unit": (f or {}).get("unit", ""), "source_quote": (f or {}).get("source_quote", ""),
                     "code_check": "", "model_check": "", "verification_status": "", **extra})

    def call(version, prompt, sch, note):
        out = generate(prompt, sch)
        log.append(usage_row(deal_id, version, note, prompt, out))
        return parse_fields(out["text"])

    if "V1" in versions:
        limit = SETTINGS["max_input_chars"]
        doc = full_text[:limit]
        got = call("V1", build_prompt(doc, None, False), schema(None, False),
                   f"full document{' (TRUNCATED)' if len(full_text) > limit else ''}")
        for fid in DICT.field_id:
            record("V1", fid, got.get(fid), truncated=len(full_text) > limit)

    for group in GROUPS:
        secs = retrieve(sections, group)
        doc = sections_to_text(secs)
        pages = ";".join(s["page_start"] for s in secs)
        if "V2" in versions:
            got = call("V2", build_prompt(doc, group, False), schema(group, False), f"{group}: {len(secs)} sections")
            for fid in DICT[DICT.group == group].field_id:
                record("V2", fid, got.get(fid), retrieved_pages=pages)
        if "V3" in versions:
            got = call("V3", build_prompt(doc, group, True), schema(group, True), f"{group}: {len(secs)} sections + quotes")
            for fid in DICT[DICT.group == group].field_id:
                f = got.get(fid)
                record("V3", fid, f, retrieved_pages=pages)
                r = rows[-1]
                if r["value"] == "NOT_FOUND":
                    r["verification_status"] = "NOT_FOUND"
                    continue
                r["code_check"] = code_check(r["value"], r["source_quote"], full_text)
                if r["code_check"] != "PASS":
                    # A quote that isn't in the filing is treated as unverified: V3 withholds the value.
                    r["verification_status"] = "UNSUPPORTED"
                else:
                    m = model_check(fid, r["value"], r["unit"], r["source_quote"], log, deal_id)
                    r["model_check"] = m["reason"]
                    r["verification_status"] = m["status"]
                # The system's FINAL answer: only SUPPORTED/AMBIGUOUS values are reported;
                # UNSUPPORTED ones become NOT_FOUND and are flagged for analyst review.
                r["raw_value"] = r["value"]
                if r["verification_status"] == "UNSUPPORTED":
                    r["value"] = "NOT_FOUND"
                r["needs_review"] = r["verification_status"] in ("UNSUPPORTED", "AMBIGUOUS")
    return rows


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["development", "holdout", "all"], default="development")
    ap.add_argument("--deals", nargs="*")
    ap.add_argument("--versions", nargs="*", default=["V1", "V2", "V3"])
    args = ap.parse_args()

    deals = pd.read_csv(PROJECT_DIR / "config" / "deals.csv", dtype=str)
    if args.deals:
        deals = deals[deals.deal_id.isin(args.deals)]
    elif args.split != "all":
        deals = deals[deals.split == args.split]

    OUT_DIR.mkdir(exist_ok=True)
    out_file = OUT_DIR / "extractions.csv"
    old = pd.read_csv(out_file, dtype=str) if out_file.exists() else pd.DataFrame()
    log, new_rows = [], []
    for deal_id in deals.deal_id:
        if not (PROC_DIR / deal_id / "full_text.txt").exists():
            print(f"[miss] {deal_id}: run 02_parse.py first")
            continue
        try:
            rows = run_deal(deal_id, args.versions, log)
        except GeminiError as e:
            print(f"[fail] {deal_id}: {e}")
            continue
        new_rows += rows
        print(f"[ok  ] {deal_id}: {len(rows)} rows")

    new = pd.DataFrame(new_rows).astype(str)
    if not old.empty and not new.empty:  # replace earlier rows for the same deal+version
        key = ["deal_id", "version"]
        done = set(map(tuple, new[key].values))
        old = old[[tuple(x) not in done for x in old[key].values]]
    pd.concat([old, new], ignore_index=True).to_csv(out_file, index=False)
    # new runs go to run_log_v2.csv: it has extra columns (thinking/total tokens, latency, call_type)
    # and verifier rows, so it is kept apart from the original run_log.csv instead of mixing formats
    log_v2 = OUT_DIR / "run_log_v2.csv"
    if log:
        pd.DataFrame(log).to_csv(log_v2, mode="a", header=not log_v2.exists(), index=False)
    print(f"Saved {out_file} and {OUT_DIR / 'run_log_v2.csv'}")


if __name__ == "__main__":
    main()
