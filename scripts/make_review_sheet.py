"""
Build an Excel sheet for checking the answer key by hand, and read it back.

Why this exists
---------------
Opening a CSV in Excel and saving it silently changes the data: Excel turns
1515152457.31 into "1,515,152,457.31", 82495 into "82,495.00" and 0 into "-".
Our scoring code would then read the wrong values. So we never edit the CSV
in Excel. Instead:

    python scripts/make_review_sheet.py export   # CSV  -> answer_key_review.xlsx
    (check rows in Excel, save the .xlsx)
    python scripts/make_review_sheet.py import   # .xlsx -> answer_key.csv

Every cell in the sheet is stored as text, so Excel cannot reformat it.
"""

import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

PROJECT_DIR = Path(__file__).resolve().parent.parent
GT_DIR = PROJECT_DIR / "data" / "ground_truth"
DRAFT_CSV = GT_DIR / "answer_key_draft.csv"
REVIEW_XLSX = GT_DIR / "answer_key_review.xlsx"
FINAL_CSV = GT_DIR / "answer_key.csv"

# Order rows so the work Zaina must do comes first
CHECK_ORDER = {"full_check": 0, "must_find": 1, "random_sample": 2, "not_sampled": 3}
FILL = {
    "full_check": "DDEBF7",     # blue
    "must_find": "FCE4D6",      # orange
    "random_sample": "E2EFDA",  # green
    "not_sampled": "F2F2F2",    # grey
}


def edgar_link(row) -> str:
    acc = row["accession_number"].replace("-", "")
    return f"https://www.sec.gov/Archives/edgar/data/{int(row['trust_cik'])}/{acc}/{row['primary_document']}"


def export() -> None:
    key = pd.read_csv(DRAFT_CSV, dtype=str, keep_default_na=False)
    deals = pd.read_csv(PROJECT_DIR / "config" / "deals.csv", dtype=str)
    links = {r.deal_id: edgar_link(r) for _, r in deals.iterrows()}
    key["edgar_link"] = key["deal_id"].map(links)
    key["_order"] = key["check_type"].map(CHECK_ORDER)
    key = key.sort_values(["_order", "deal_id"], kind="stable").drop(columns="_order")

    wb = Workbook()
    ws = wb.active
    ws.title = "answer_key"
    cols = list(key.columns)
    ws.append(cols)
    for _, r in key.iterrows():
        ws.append([str(v) for v in r.values])

    # Text format on every cell, so Excel keeps values exactly as written
    for row in ws.iter_rows(min_row=2):
        fill = PatternFill("solid", fgColor=FILL.get(row[cols.index("check_type")].value, "FFFFFF"))
        for cell in row:
            cell.number_format = "@"
            cell.fill = fill
            cell.alignment = Alignment(vertical="top", wrap_text=cell.column_letter in ("F", "H"))
        link_cell = row[cols.index("edgar_link")]
        link_cell.hyperlink = link_cell.value
        link_cell.font = Font(color="0563C1", underline="single")

    for cell in ws[1]:
        cell.font = Font(bold=True)
    widths = {"deal_id": 15, "field_id": 22, "value": 18, "unit": 9, "page": 7, "source_quote": 60,
              "ambiguous": 10, "notes": 40, "verified_by_zaina": 12, "check_type": 14, "edgar_link": 20}
    for i, c in enumerate(cols, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = widths.get(c, 12)
    ws.freeze_panes = "C2"
    ws.auto_filter.ref = ws.dimensions

    # Drop-down for the verified column: yes / corrected
    dv = DataValidation(type="list", formula1='"yes,corrected"', allow_blank=True)
    ws.add_data_validation(dv)
    v_col = ws.cell(1, cols.index("verified_by_zaina") + 1).column_letter
    dv.add(f"{v_col}2:{v_col}{ws.max_row}")

    wb.save(REVIEW_XLSX)
    print(f"Wrote {REVIEW_XLSX} ({len(key)} rows)")


def import_() -> None:
    wb = load_workbook(REVIEW_XLSX)
    ws = wb["answer_key"]
    rows = list(ws.iter_rows(values_only=True))
    df = pd.DataFrame(rows[1:], columns=rows[0]).fillna("").astype(str)
    df = df.drop(columns=["edgar_link"])
    # Put rows back in the original order: deals as in deals.csv, fields as in the data dictionary
    deal_order = {d: i for i, d in enumerate(pd.read_csv(PROJECT_DIR / "config" / "deals.csv").deal_id)}
    field_order = {f: i for i, f in enumerate(pd.read_csv(PROJECT_DIR / "config" / "data_dictionary.csv").field_id)}
    df["_d"] = df["deal_id"].map(deal_order)
    df["_f"] = df["field_id"].map(field_order)
    df = df.sort_values(["_d", "_f"]).drop(columns=["_d", "_f"])
    todo = df[(df.check_type.isin(["full_check", "must_find", "random_sample"])) & (df.verified_by_zaina == "")]
    df.to_csv(FINAL_CSV, index=False)
    print(f"Wrote {FINAL_CSV}. Rows still to check: {len(todo)}")


if __name__ == "__main__":
    {"export": export, "import": import_}[sys.argv[1] if len(sys.argv) > 1 else "export"]()
