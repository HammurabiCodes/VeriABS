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
* Sections start at headings. Prospectus headings are short, bold lines, in ALL CAPS
  ("THE RECEIVABLES") or Title Case ("Overcollateralization"). Filers mark them bold in
  different ways, so is_heading() checks how the line looks, not one HTML tag. Sub-headings
  inside the long SUMMARY count too, because key numbers (FICO, overcollateralization) sit there.
  Retrieval (V2) then picks whole sections instead of random fixed-size chunks, which keeps
  tables and their footnotes together.

How to run
----------
    python scripts/02_parse.py
"""

import json
import re
from pathlib import Path

import pandas as pd
from bs4 import BeautifulSoup, Comment, NavigableString, Tag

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


# Tags that start a new block of text on the page. Everything else (<b>, <font>, <span>, <a> ...)
# is "inline": it only changes how part of a line looks, so it stays inside the current line.
BLOCK_TAGS = {"p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "ul", "ol",
              "table", "center", "blockquote", "section", "article", "body", "html", "document", "text"}
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
# font-weight:bold, bolder, or a number of 600+ (filers write "font-weight: 700" as often as "bold")
BOLD_STYLE_RE = re.compile(r"font-weight:(?:bold|bolder|[6-9]00)")


def looks_bold(tag: Tag) -> bool:
    """True if this one tag makes its text bold (a <b>/<strong> tag, a heading tag or a bold style)."""
    style = (tag.get("style") or "").lower().replace(" ", "")
    return tag.name in {"b", "strong"} | HEADING_TAGS or bool(BOLD_STYLE_RE.search(style))


def all_text_bold(nodes: list, block: Tag) -> bool:
    """True if EVERY piece of text in the line is bold.

    Why every piece: filers bold a word or two inside ordinary sentences ("the **Reserve Account**
    will be ..."). Only a line that is bold from start to end is a heading. We look at each piece
    of text and walk up its parents until we reach the block that holds the line.
    """
    found_text = False
    for node in nodes:
        strings = [node] if isinstance(node, NavigableString) else node.find_all(string=True)
        for string in strings:
            if not re.search(r"[A-Za-z]", string):
                continue  # spaces, numbers and footnote marks don't decide boldness
            found_text = True
            parent, bold = string.parent, False
            while parent is not None:
                if isinstance(parent, Tag) and looks_bold(parent):
                    bold = True
                    break
                if parent is block:
                    break
                parent = parent.parent
            if not bold:
                return False
    return found_text


def is_heading(text: str, nodes: list, block: Tag) -> bool:
    """A heading is a short, bold line that is not a sentence.

    Filers write headings in ALL CAPS ("THE RECEIVABLES POOL") or in Title Case
    ("Overcollateralization", "Composition of the Receivables"), and mark them bold in many
    ways: <b>, <strong>, <h5>, or a style like font-weight:700 on a <div>, <span> or <font>.
    So we test the look of the line (bold from start to end) and its shape (short, starts with a
    capital letter, no full stop at the end), not one particular HTML tag.
    """
    if not (3 <= len(text) <= 90) or len(text.split()) > 12:
        return False
    if not re.match(r"[A-Z\d(\"“]", text) or not re.search(r"[A-Za-z]{3}", text):
        return False
    if text.endswith((".", ",", ";")):  # a full stop or comma means it is a sentence, not a heading
        return False
    if re.fullmatch(r"[\d$%.,()\s-]+", text) or PAGE_NUMBER_RE.match(text):  # numbers are not headings
        return False
    return all_text_bold(nodes, block)


def is_layout_table(table: Tag) -> bool:
    """True if the table is used for page layout (two text columns), not for data.

    Many prospectuses lay out the SUMMARY as a two-column table: a short label on the left
    ("Overcollateralization") and paragraphs on the right. Flattening that into
    'label | paragraph' rows would hide the sub-headings, so we read such tables like normal
    text instead. A data table has short cells; a layout table holds most of its text in long cells.
    """
    cells = [clean(td.get_text(" ")) for td in table.find_all("td")]
    total = sum(len(c) for c in cells)
    long_text = sum(len(c) for c in cells if len(c) > 300)
    return total > 0 and long_text / total > 0.6


def iter_blocks(soup: BeautifulSoup):
    """Walk the document in reading order and return a list of (kind, payload) blocks.

    kind is one of: 'page_break', 'table' (list of row lines), 'text' ((text, nodes, block)).
    A "line" of text is either a block tag with no blocks inside it (<p>, <div>, <h5> ...) or
    a run of loose text and inline tags that sits between blocks. Older EDGAR files put most
    text straight into <div>s instead of <p>s, so both cases must be read, or the text is lost.
    """
    order = []

    def emit(nodes: list, block: Tag) -> None:
        text = clean(SUPERSCRIPT_RE.sub(" ", " ".join(
            str(n) if isinstance(n, NavigableString) else n.get_text(" ") for n in nodes)))
        if text:
            order.append(("text", (text, nodes, block)))

    def walk(node: Tag) -> None:
        run: list = []  # loose text and inline tags waiting to become one line

        def flush():
            if run:
                emit(list(run), node)
                run.clear()

        for child in node.children:
            if isinstance(child, Comment):
                continue
            if isinstance(child, NavigableString):
                run.append(child)
                continue
            if not isinstance(child, Tag):
                continue
            style = (child.get("style") or "").lower().replace(" ", "")
            # Filers mark printed pages in two ways: "page-break-before:always" (older HTML)
            # or "break-before:page" (newer CSS). Both mean "a new printed page starts here".
            if PAGE_BREAK_RE.search(style):
                flush()
                order.append(("page_break", None))
            if child.name == "table":
                flush()
                if is_layout_table(child):
                    for cell in child.find_all(["td", "th"]):
                        if cell.find_parent("table") is child:  # nested tables are reached by walk()
                            walk(cell)
                else:
                    order.append(("table", table_to_lines(child)))
            elif child.find(BLOCK_TAGS) is not None:
                flush()       # a tag that contains blocks (even an inline <font> wrapping <p>s): look inside
                walk(child)
            elif child.name in BLOCK_TAGS:
                flush()
                emit([child], child)
            else:
                run.append(child)  # inline tag: part of the current line
        flush()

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

    def page_number_of(kind, payload) -> str:
        """The page number if this block is only a page number, else ''.

        Most filers print it as a line of text; some (e.g. VALET) put it in a tiny
        one-cell footer table, which arrives here as a table with one short line.
        """
        if kind == "text" and PAGE_NUMBER_RE.match(payload[0]):
            return payload[0]
        if kind == "table" and len(payload) == 1 and PAGE_NUMBER_RE.match(payload[0]):
            return payload[0]
        return ""

    labelled = []  # (page_label, kind, payload)
    for page_blocks in pages:
        label = ""
        for kind, payload in reversed(page_blocks):
            label = page_number_of(kind, payload)
            if label:
                break
        for kind, payload in page_blocks:
            if label and page_number_of(kind, payload) == label:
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
            text, nodes, block = payload
            if is_heading(text, nodes, block):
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
        pages = len({s["page_start"] for s in sections if s["page_start"]} | {s["page_end"] for s in sections if s["page_end"]})
        print(f"[ok  ] {row['deal_id']}: {len(sections)} sections, {pages} page labels, {len(full_text):,} characters")


if __name__ == "__main__":
    main()
