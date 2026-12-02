"""
Step 1 - ACQUIRE: download each deal's prospectus (424B5) from SEC EDGAR.

What it does
------------
For every row in config/deals.csv, it builds the EDGAR address of the filing,
downloads it once, and saves it unchanged to data/raw/{deal_id}/.
It also writes data/raw/manifest.csv: what was downloaded, from where, and when.

Why it is built this way
------------------------
* Raw files are never edited. Every later step reads them, so any number in the
  results can be traced back to the original filing (via the accession number).
* It skips files it already has. Re-running the script costs nothing and never
  hits the SEC twice for the same document.
* SEC rules: automated clients must identify themselves (User-Agent with a name
  and email) and stay under 10 requests per second. We pause between requests.

How to run (from the VeriABS folder)
------------------------------------
    python scripts/01_acquire.py
"""

import os
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd
import requests
import yaml
from dotenv import load_dotenv

# --- Paths: everything is relative to the project folder, so the code runs on any computer
PROJECT_DIR = Path(__file__).resolve().parent.parent
CONFIG_DIR = PROJECT_DIR / "config"
RAW_DIR = PROJECT_DIR / "data" / "raw"


def edgar_url(row: pd.Series) -> str:
    """Build the EDGAR archive address of a filing's main document.

    EDGAR stores every filing at:
      https://www.sec.gov/Archives/edgar/data/{CIK}/{accession number without dashes}/{file name}
    """
    accession_no_dashes = row["accession_number"].replace("-", "")
    return (
        "https://www.sec.gov/Archives/edgar/data/"
        f"{int(row['trust_cik'])}/{accession_no_dashes}/{row['primary_document']}"
    )


def main() -> None:
    # Load secrets (SEC_USER_AGENT) from the .env file, which git ignores
    load_dotenv(PROJECT_DIR / ".env")
    user_agent = os.getenv("SEC_USER_AGENT")
    if not user_agent or "example.com" in user_agent:
        raise SystemExit("Set SEC_USER_AGENT in .env (your name and email). See .env.example.")

    settings = yaml.safe_load((CONFIG_DIR / "settings.yaml").read_text())
    pause_seconds = 1.0 / settings["sec"]["max_requests_per_second"]

    deals = pd.read_csv(CONFIG_DIR / "deals.csv", dtype=str)
    manifest_rows = []

    for _, row in deals.iterrows():
        url = edgar_url(row)
        out_dir = RAW_DIR / row["deal_id"]
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / row["primary_document"]

        if out_file.exists():
            print(f"[skip] {row['deal_id']}: already downloaded")
            status = "already_had"
        else:
            print(f"[get ] {row['deal_id']}: {url}")
            response = requests.get(url, headers={"User-Agent": user_agent}, timeout=60)
            response.raise_for_status()          # stop loudly if the SEC returns an error
            out_file.write_bytes(response.content)  # save the bytes exactly as received
            status = "downloaded"
            time.sleep(pause_seconds)            # stay polite to the SEC servers

        manifest_rows.append({
            "deal_id": row["deal_id"],
            "form": row["form"],
            "accession_number": row["accession_number"],
            "url": url,
            "local_file": str(out_file.relative_to(PROJECT_DIR)),
            "bytes": out_file.stat().st_size,
            "status": status,
            "checked_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        })

    pd.DataFrame(manifest_rows).to_csv(RAW_DIR / "manifest.csv", index=False)
    print(f"\nDone. Manifest written to {RAW_DIR / 'manifest.csv'}")


if __name__ == "__main__":
    main()
