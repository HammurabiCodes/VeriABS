"""
A small, safe wrapper around the Gemini API, shared by every extraction version.

Why a wrapper
-------------
* One place sets the model and temperature, so V1, V2 and V3 can never drift apart.
* Every response is saved to output/raw_responses/ under a hash of (model, prompt).
  If the same prompt is sent again, the saved answer is reused: re-running costs nothing,
  and results can be re-scored without calling the API.
* The API key travels in the request address (?key=...), which is the only way Zaina's key
  works. Error messages from the `requests` library include that address, so we never let
  them reach the screen: we print our own short message instead.
"""

import hashlib
import json
import os
import time
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

PROJECT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_DIR / "output" / "raw_responses"
SETTINGS = yaml.safe_load((PROJECT_DIR / "config" / "settings.yaml").read_text())


class GeminiError(RuntimeError):
    """Raised with a message that is safe to print (no key, no URL)."""


def _api_key() -> str:
    load_dotenv(PROJECT_DIR / ".env")
    key = os.getenv("GEMINI_API_KEY", "").strip().strip('"').strip("'")
    if not key:
        raise GeminiError("GEMINI_API_KEY is missing from .env")
    return key


def cache_path(prompt: str, json_schema: dict | None) -> Path:
    """Same model + same prompt + same schema -> same file name."""
    h = hashlib.sha256(
        json.dumps([SETTINGS["model"], SETTINGS["temperature"], prompt, json_schema], sort_keys=True).encode()
    ).hexdigest()[:20]
    return RAW_DIR / f"{h}.json"


def generate(prompt: str, json_schema: dict | None = None) -> dict:
    """Send one prompt to Gemini and return {"text": ..., "usage": ..., "cached": bool, "latency_s": seconds}.

    json_schema: if given, Gemini is told to answer with JSON matching this schema
    ("structured output"), which is far more reliable than asking for JSON in words.
    """
    path = cache_path(prompt, json_schema)
    if path.exists():
        saved = json.loads(path.read_text())
        return {"text": saved["text"], "usage": saved.get("usage", {}), "cached": True,
                "latency_s": saved.get("latency_s", "")}

    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": SETTINGS["temperature"]},
    }
    if json_schema:
        body["generationConfig"]["responseMimeType"] = "application/json"
        body["generationConfig"]["responseSchema"] = json_schema

    g = SETTINGS["gemini"]
    url = f"{g['base_url']}/models/{SETTINGS['model']}:generateContent"
    key = _api_key()

    for attempt in range(1, g["max_retries"] + 1):
        try:
            started = time.perf_counter()
            resp = requests.post(url, params={"key": key}, json=body, timeout=300)
            latency = round(time.perf_counter() - started, 2)  # seconds for this HTTP call (added 2026-12-07)
        except requests.RequestException as e:
            # str(e) can contain the full URL with the key, so print only the error type
            problem = f"network error ({type(e).__name__})"
        else:
            if resp.status_code == 200:
                data = resp.json()
                try:
                    text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
                except (KeyError, IndexError):
                    raise GeminiError(f"unexpected response shape: {json.dumps(data)[:300]}")
                usage = data.get("usageMetadata", {})
                RAW_DIR.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps({"model": SETTINGS["model"], "prompt": prompt,
                                            "schema": json_schema, "text": text, "usage": usage,
                                            "latency_s": latency}, indent=1))
                time.sleep(g["seconds_between_calls"])
                return {"text": text, "usage": usage, "cached": False, "latency_s": latency}
            problem = f"HTTP {resp.status_code}: {resp.text[:300]}"  # the body never contains the key
            if resp.status_code not in (429, 500, 503):
                break  # retrying won't fix a bad request
        time.sleep(5 * attempt)  # wait longer after each failure
    raise GeminiError(f"Gemini call failed: {problem}")


if __name__ == "__main__":
    # Quick health check:  python scripts/llm.py
    out = generate("Reply with the single word OK")
    print("model:", SETTINGS["model"], "| reply:", out["text"].strip(), "| cached:", out["cached"])
