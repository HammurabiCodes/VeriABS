"""
Token accounting from the SAVED responses (no AI calls, no network).

Why this exists
---------------
The original run log (output/run_log.csv) recorded the extraction calls only. V3's semantic
verifier calls ("does this quote support this field?") went through the same Gemini wrapper but
were never logged, so V3's token totals left them out. The run log also recorded only the visible
output tokens (candidatesTokenCount), not the model's thinking tokens (thoughtsTokenCount), which
Gemini reports separately.

Every response, though, was saved in output/raw_responses/ under a hash of (model, temperature,
prompt, schema), together with Gemini's own usage record. So we can rebuild each prompt exactly as
03_extract.py built it, find its saved file, and read the usage Gemini reported. A call counts only
if its file is found: nothing is estimated. A prompt shared by several answers (the same quote and
value in two deals) was sent once and is counted once.

What is and is not measured
  measured      input (prompt) tokens, visible output tokens, thinking tokens, total tokens, per call
  not measured  latency (no timings were saved) and cost (no billing export; a price list would be
                an assumption). Code to log latency for every call, verifier calls included, was added on
                2026-12-07 but has not yet run on a live call.

    python scripts/token_accounting.py     ->  output/revised/token_usage.csv, token_calls.csv
"""

import importlib.util
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("extract", ROOT / "scripts" / "03_extract.py")
ex = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ex)
from llm import cache_path  # noqa: E402  (03_extract put scripts/ on the path)


def usage_of(prompt: str, schema: dict) -> dict | None:
    p = cache_path(prompt, schema)
    if not p.exists():
        return None
    u = json.loads(p.read_text()).get("usage", {})
    return {"file": p.name, "input_tokens": u.get("promptTokenCount", 0),
            "output_tokens": u.get("candidatesTokenCount", 0), "thinking_tokens": u.get("thoughtsTokenCount", 0),
            "total_tokens": u.get("totalTokenCount", 0)}


def check_inputs() -> None:
    """Both inputs live outside git; say so plainly instead of crashing halfway through."""
    raw = ROOT / "output" / "raw_responses"
    missing = [name for name, ok in (("data/processed", any(ex.PROC_DIR.glob("*/full_text.txt"))),
                                     ("output/raw_responses", raw.exists() and any(raw.glob("*.json"))))
               if not ok]
    if missing:
        raise SystemExit(f"Missing folder(s) {', '.join(missing)}. These folders are not in git: download the data archive "
                         "(README.md, Data archive) and unzip it in the project folder, then run this again.")


def main() -> None:
    check_inputs()
    deals = pd.read_csv(ROOT / "config" / "deals.csv", dtype=str)
    ext = pd.read_csv(ROOT / "output" / "extractions.csv", dtype=str, keep_default_na=False)
    calls = []
    for d in deals.itertuples():
        full = (ex.PROC_DIR / d.deal_id / "full_text.txt").read_text(encoding="utf-8")
        sections = [json.loads(x) for x in (ex.PROC_DIR / d.deal_id / "sections.jsonl").read_text(encoding="utf-8").splitlines()]
        jobs = [("V1", "extraction", "full document", ex.build_prompt(full[: ex.SETTINGS["max_input_chars"]], None, False),
                 ex.schema(None, False))]
        for g in ex.GROUPS:
            doc = ex.sections_to_text(ex.retrieve(sections, g))
            jobs.append(("V2", "extraction", g, ex.build_prompt(doc, g, False), ex.schema(g, False)))
            jobs.append(("V3", "extraction", g, ex.build_prompt(doc, g, True), ex.schema(g, True)))
        # V3 verifier: one call per answer that passed the code check, as 03_extract.py makes it
        v3 = ext[(ext.deal_id == d.deal_id) & (ext.version == "V3") & (ext.code_check == "PASS")]
        for r in v3.itertuples():
            f = ex.DICT[ex.DICT.field_id == r.field_id].iloc[0]
            prompt = (ex.PROMPTS / "verify_v3.txt").read_text().format(
                field_name=f.field_name, definition=f.definition, value=r.raw_value or r.value, unit=r.unit,
                quote=r.source_quote)
            jobs.append(("V3", "verifier", r.field_id, prompt, ex.VERIFY_SCHEMA))
        for version, kind, what, prompt, sch in jobs:
            u = usage_of(prompt, sch)
            calls.append({"deal_id": d.deal_id, "split": d.split, "version": version, "call_type": kind, "what": what,
                          "found": u is not None, **(u or {})})
    calls = pd.DataFrame(calls)
    # the same prompt (same file) is one API call, however many answers it served
    calls["duplicate_prompt"] = calls.duplicated("file") & calls.found
    calls.to_csv(ROOT / "output" / "revised" / "token_calls.csv", index=False)

    use = calls[calls.found & ~calls.duplicate_prompt]
    tot = (use.groupby(["split", "version", "call_type"])
              [["input_tokens", "output_tokens", "thinking_tokens", "total_tokens"]].sum().reset_index())
    n = calls.groupby(["split", "version", "call_type"]).agg(calls_expected=("found", "size"),
                                                             calls_found=("found", "sum"),
                                                             shared_prompts=("duplicate_prompt", "sum")).reset_index()
    out = n.merge(tot, on=["split", "version", "call_type"], how="left")
    out["latency"] = "not recorded"
    out["cost"] = "not computed (no billing export)"
    out.to_csv(ROOT / "output" / "revised" / "token_usage.csv", index=False)
    print(out.to_string(index=False))


if __name__ == "__main__":
    main()
