import logging
import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

from config import OUTPUT_DIR

logger = logging.getLogger(__name__)

COLUMNS = [
    "business_name",
    "category",
    "phone",
    "email",
    "website",
    "address",
    "city",
    "state",
    "zip_code",
    "source",
    "date_collected",
]

HEADERS = {
    "business_name": "Business Name",
    "category": "Category",
    "phone": "Phone",
    "email": "Email",
    "website": "Website",
    "address": "Address",
    "city": "City",
    "state": "State",
    "zip_code": "ZIP Code",
    "source": "Source URL",
    "date_collected": "Date Collected",
}


def _style_header_row(ws, fill_color="2563EB"):
    fill = PatternFill("solid", fgColor=fill_color)
    font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center")


def _auto_width(ws):
    for col in ws.columns:
        max_len = max((len(str(c.value or "")) for c in col), default=10)
        ws.column_dimensions[get_column_letter(col[0].column)].width = min(max_len + 4, 60)


def export_all(leads: list[dict]):
    if not leads:
        logger.warning("No leads to export.")
        return

    df = pd.DataFrame(leads)
    # Keep only expected columns; fill missing with empty string
    for col in COLUMNS:
        if col not in df.columns:
            df[col] = ""
    df = df[COLUMNS].fillna("")

    # Rename to display headers
    df_display = df.rename(columns=HEADERS)

    # --- CSV ---
    csv_path = OUTPUT_DIR / "us_leads.csv"
    df_display.to_csv(csv_path, index=False, encoding="utf-8-sig")
    logger.info("Saved CSV → %s (%d rows)", csv_path, len(df_display))

    # --- Excel ---
    xlsx_path = OUTPUT_DIR / "us_leads.xlsx"
    categories = sorted(df["category"].unique())

    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        # Summary sheet
        summary_rows = []
        for state in sorted(df["state"].unique()):
            for cat in categories:
                count = len(df[(df["state"] == state) & (df["category"] == cat)])
                if count:
                    summary_rows.append({"State": state, "Category": cat, "Count": count})
        if summary_rows:
            pd.DataFrame(summary_rows).to_excel(writer, sheet_name="Summary", index=False)

        # All leads sheet
        df_display.to_excel(writer, sheet_name="All Leads", index=False)

        # Per-category sheets (truncate name to 31 chars — Excel limit)
        for cat in categories:
            cat_df = df[df["category"] == cat].rename(columns=HEADERS)
            sheet_name = cat[:31]
            cat_df.to_excel(writer, sheet_name=sheet_name, index=False)

    # Post-process: freeze panes, filters, column widths
    wb = load_workbook(xlsx_path)
    for ws in wb.worksheets:
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        _style_header_row(ws)
        _auto_width(ws)
    wb.save(xlsx_path)
    logger.info("Saved Excel → %s (%d sheets)", xlsx_path, len(wb.sheetnames))

    # Print summary
    with_phone = sum(1 for r in leads if r.get("phone"))
    with_email = sum(1 for r in leads if r.get("email"))
    print(f"\n{'='*50}")
    print(f"Export complete: {len(leads)} leads")
    print(f"  With phone: {with_phone}")
    print(f"  With email: {with_email}")
    print(f"  CSV  → {csv_path}")
    print(f"  XLSX → {xlsx_path}")
    print(f"{'='*50}\n")
