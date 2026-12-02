"""
Step 2 - PARSE: turn each raw prospectus (HTML) into clean text, split into pages and sections.

What it does
------------
Reads data/raw/{deal_id}/*.htm and writes, for each deal:
  data/processed/{deal_id}/full_text.txt   the whole filing as plain text (used by V1, the baseline)
  data/processed/{deal_id}/sections.jsonl  one line per section: id, heading, page, text (used by V2/V3)

Why it is built this way
------------------------
* Tables stay tables. Pool statistics (FICO, APR, term) live in HTML tables. If we
  just strip the HTML, a row like "Weighted average FICO ... 759.1" can break apart and
  the label loses its number. So each table row is rewritten as one line:
      Weighted average FICO score | 759.1
  which keeps label and value together for both the model and our quote checker.
* Page numbers are kept. EDGAR prospectuses mark each printed page with a page break.
  We record the printed page number (e.g. "S-10") so every value can be traced to a page,
  the same way the answer key records it.
* Sections start at headings. Prospectus headings are short, bold, ALL-CAPS lines
  ("THE RECEIVABLES", "CREDIT ENHANCEMENT"). Retrieval (V2) then picks whole sections
  instead of random fixed-size chunks, which keeps tables and their footnotes together.

How to run
----------
    python scripts/02_parse.py
"""

import json
import re
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup, Tag

PROJECT_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_DIR / "data" / "raw"
OUT_DIR = PROJECT_DIR / "data" / "processed"

# A printed page number: "10", "S-10", "A-3", "ii"
PAGE_NUMBER_RE = re.compile(r"^(?:[A-Z]{1,2}-)?\d{1,3}$|^[ivxl]{1,6}$")
# Page break styles: page-break-before:always, page-break-after:always, break-before:page
PAGE_BREAK_RE = re.compile(r"(?:page-)?break-(?:before|after):(?:always|page)")
# Characters that are formatting only: non-breaking spaces and footnote markers like (1) or ®
SUPERSCRIPT_RE = re.compile(r"\(\d\)|®")


def clean(text: str) -> str:
    """Collapse whitespace (including non-breaking spaces) to single spaces."""
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def table_to_lines(table: Tag) -> list[str]:
    """Rewrite an HTML table as one line per row, cells joined by ' | '.

    EDGAR tables split "$", the number and "%" into separate cells.
    We glue those back on so '$ | 18,366.60' becomes '$18,366.60' and '9.40 | %' becomes '9.40%'.
    """
    lines = []
    for row in table.find_all("tr"):
        cells = [clean(SUPERSCRIPT_RE.sub(" ", c.get_text(" "))) for c in row.find_all(["td", "th"])]
        cells = [c for c in cells if c]  # drop empty spacer cells
        merged: list[str] = []
        for cell in cells:
            if merged and merged[-1] in {"$", "("}:            # "$" + "18,366.60"
                merged[-1] = merged[-1] + cell
            elif merged and cell in {"%", ")", "%)"}:          # "9.40" + "%"
                merged[-1] = merged[-1] + cell
            else:
                merged.append(cell)
        if merged:
            lines.append(" | ".join(merged))
    return lines


def is_heading(text: str, element: Tag) -> bool:
    """A heading is a short line in capital letters that is bold or centered."""
    if not (4 <= len(text) <= 90) or text != text.upper() or not re.search(r"[A-Z]{3}", text):
        return False
    if re.fullmatch(r"[\d$%.,()\s-]+", text):  # numbers in capitals are not headings
        return False
    style = (element.get("style") or "").lower().replace(" ", "")
    bold_inside = element.find(["b", "strong"]) is not None or "font-weight:bold" in style
    return bold_inside or element.name in {"h1", "h2", "h3", "h4"}


def iter_blocks(soup: BeautifulSoup):
    """Walk the document in reading order and yield (kind, payload) blocks.

    kind is one of: 'page_break', 'table' (list of row lines), 'text' (str, element).
    We only descend into elements that are not themselves paragraphs or tables,
    so each piece of text is yielded exactly once.
    """
    order = []
    # Depth-first walk through the HTML tree, in reading order
    def walk(node):
        for child in node.children:
            if not isinstance(child, Tag):  # skip loose text between tags
                continue
            style = (child.get("style") or "").lower().replace(" ", "")
            # Filers mark printed pages in two ways: "page-break-before:always" (older HTML)
            # or "break-before:page" (newer CSS). Both mean "a new printed page starts here".
            if PAGE_BREAK_RE.search(style):
                order.append(("page_break", None))
            if child.name == "table":
                order.append(("table", table_to_lines(child)))
            elif child.name in {"p", "h1", "h2", "h3", "h4", "h5", "li"}:
                text = clean(SUPERSCRIPT_RE.sub(" ", child.get_text(" ")))
                if text:
                    order.append(("text", (text, child)))
            else:
                walk(child)
    walk(soup.body or soup)
    return order


def parse_filing(html: str) -> tuple[str, list[dict]]:
    """Return (full_text, sections) for one filing."""
    soup = BeautifulSoup(html, "lxml")
    blocks = iter_blocks(soup)

    # Pass 1: assign a printed page number to every block.
    # The page number is the last short number-like line before each page break.
    pages: list[list] = [[]]
    for kind, payload in blocks:
        if kind == "page_break":
            pages.append([])
        else:
            pages[-1].append((kind, payload))

    labelled = []  # (page_label, kind, payload)
    for page_blocks in pages:
        label = ""
        for kind, payload in reversed(page_blocks):
            if kind == "text" and PAGE_NUMBER_RE.match(payload[0]):
                label = payload[0]
                break
        for kind, payload in page_blocks:
            if kind == "text" and payload[0] == label:
                continue  # drop the page number itself from the text
            if kind == "text" and payload[0] == "Table of Contents":
                continue  # the "back to contents" link at the top of every page
            labelled.append((label, kind, payload))

    # Pass 2: split into sections at headings.
    sections: list[dict] = []
    current = {"heading": "FRONT MATTER", "page_start": "", "lines": []}
    full_lines: list[str] = []
    for label, kind, payload in labelled:
        if kind == "table":
            lines = payload
        else:
            text, element = payload
            if is_heading(text, element):
                if current["lines"]:
                    sections.append(current)
                current = {"heading": text, "page_start": label, "lines": []}
                full_lines.append(f"\n## {text}")
                continue
            lines = [text]
        if lines:
            if not current["page_start"]:
                current["page_start"] = label
            current["lines"].extend(lines)
            full_lines.extend(lines)
            current["page_end"] = label
    if current["lines"]:
        sections.append(current)

    records = []
    for i, s in enumerate(sections):
        records.append({
            "section_id": i,
            "heading": s["heading"],
            "page_start": s["page_start"],
            "page_end": s.get("page_end", s["page_start"]),
            "text": "\n".join(s["lines"]),
        })
    return "\n".join(full_lines), records


def main() -> None:
    deals = pd.read_csv(PROJECT_DIR / "config" / "deals.csv", dtype=str)
    for _, row in deals.iterrows():
        raw_file = RAW_DIR / row["deal_id"] / row["primary_document"]
        if not raw_file.exists():
            print(f"[miss] {row['deal_id']}: run 01_acquire.py first")
            continue
        full_text, sections = parse_filing(raw_file.read_text(encoding="utf-8", errors="replace"))
        out = OUT_DIR / row["deal_id"]
        out.mkdir(parents=True, exist_ok=True)
        (out / "full_text.txt").write_text(full_text, encoding="utf-8")
        with open(out / "sections.jsonl", "w", encoding="utf-8") as f:
            for rec in sections:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"[ok  ] {row['deal_id']}: {len(sections)} sections, {len(full_text):,} characters")


if __name__ == "__main__":
    main()
