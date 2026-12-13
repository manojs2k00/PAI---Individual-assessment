"""This code writes files for people to open. Everything goes to <output_dir>/exports.

  to_csv / to_json / to_excel   tables and dicts (Excel: one sheet per table, styled header row)
  one_hot_matrix                basket x item table of 0/1, gzipped - input for association-rule tools
  dashboard_html                one self-contained HTML page: KPI cards, charts and tables

Every file name goes through export_path(), so nothing is written outside exports/.
CSV and Excel exports go through _stop_formulas() first.
"""

import base64
import html
import json
import re
from datetime import datetime
from pathlib import Path

import pandas as pd


def _stop_formulas(df):
    """Stop text like '=HYPERLINK(...)' running as a formula when the file is opened in Excel.

    Item names can be typed by users, so text starting with = + - @ (or a tab / carriage
    return) gets a ' in front.
    """
    def make_safe(value):
        if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
            return "'" + value
        return value

    out = df.copy()
    for col in out.columns:
        if out[col].dtype == object or str(out[col].dtype) in ("str", "string"):  # text columns only
            out[col] = out[col].map(make_safe)
    return out


class ReportExporter:
    def __init__(self, output_dir):
        self.exports_dir = Path(output_dir) / "exports"
        self.exports_dir.mkdir(parents=True, exist_ok=True)

    def export_path(self, name, suffix):
        """A safe file name inside the exports folder (so '../../x' can't escape it)."""
        stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(name).stem).strip("._") or "export"
        return self.exports_dir / f"{stem}{suffix}"

    @staticmethod
    def timestamped(stem):
        """'filtered_baskets' -> 'filtered_baskets_20261210_143000', so a new export never overwrites an old one."""
        return f"{stem}_{datetime.now():%Y%m%d_%H%M%S}"

    def to_csv(self, df, name):
        path = self.export_path(name, ".csv")
        _stop_formulas(df).to_csv(path, index=False, encoding="utf-8")
        return path

    def to_json(self, data, name):
        path = self.export_path(name, ".json")
        path.write_text(json.dumps(data, indent=2, default=str), encoding="utf-8")
        return path

    def to_excel(self, sheets, name):
        """`sheets` is {sheet title: DataFrame}."""
        # imported here, so the rest of the app still runs if openpyxl isn't installed
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
        path = self.export_path(name, ".xlsx")
        with pd.ExcelWriter(path, engine="openpyxl") as writer:
            for title, df in sheets.items():
                sheet = re.sub(r"[\[\]\*\?/\\:]", "-", title)[:31]  # characters Excel doesn't allow
                _stop_formulas(df).to_excel(writer, sheet_name=sheet, index=False)
                ws = writer.sheets[sheet]
                ws.freeze_panes = "A2"
                for cell in ws[1]:
                    cell.font = Font(bold=True, color="FFFFFF")
                    cell.fill = PatternFill("solid", fgColor="1F7A8C")
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                # column width: fit the longest of the first 200 values, kept between 10 and 70
                for idx, col in enumerate(df.columns, start=1):
                    longest = max([len(str(col))] + [len(str(v)) for v in df[col].head(200)])
                    ws.column_dimensions[get_column_letter(idx)].width = min(max(10, longest + 2), 70)
        return path

    def one_hot_matrix(self, baskets, name="basket_item_matrix"):
        """Basket x item table of 0s and 1s (gzipped CSV) - the usual input for association-rule mining.

        `baskets` is the list from AlgorithmService.load_baskets().
        """
        baskets = list(baskets)
        items = sorted({i for _, _, basket_items in baskets for i in basket_items})
        column = {item: n for n, item in enumerate(items)}
        rows = []
        for _, _, basket_items in baskets:
            row = [0] * len(items)
            for i in basket_items:
                row[column[i]] = 1
            rows.append(row)
        df = pd.DataFrame(rows, columns=items)
        df.insert(0, "transaction_id", [txn_id for txn_id, _, _ in baskets])
        path = self.export_path(name, ".csv.gz")
        df.to_csv(path, index=False, compression="gzip")
        return path

    def dashboard_html(self, title, kpis, sections, name="dashboard"):
        """Images are embedded, so the page works offline and makes no outside requests.
        All text is escaped, so an item name can't inject HTML.

        sections: list of (heading, table or None, chart path or None, caption)
        """
        cards = "".join(f'<div class="kpi"><span>{html.escape(str(v))}</span>{html.escape(k)}</div>'
                        for k, v in kpis.items())
        body = []
        for heading, table, image, caption in sections:
            part = [f"<section><h2>{html.escape(heading)}</h2>"]
            if caption:
                part.append(f'<p class="cap">{html.escape(caption)}</p>')
            if image is not None:
                data = base64.b64encode(Path(image).read_bytes()).decode("ascii")
                part.append(f'<img alt="{html.escape(heading)}" src="data:image/png;base64,{data}">')
            if table is not None and len(table):
                part.append('<div class="scroll">' + table.head(15).to_html(index=False, border=0, escape=True)
                            + "</div>")
            part.append("</section>")
            body.append("".join(part))
        page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title><style>
:root{{--bg:#f7f8fa;--card:#fff;--ink:#1f2937;--muted:#6b7280;--accent:#1f7a8c;--line:#e5e7eb}}
@media (prefers-color-scheme: dark){{:root{{--bg:#111827;--card:#1f2937;--ink:#f3f4f6;--muted:#9ca3af;--line:#374151}}}}
body{{margin:0;font-family:system-ui,Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--ink)}}
header{{background:var(--accent);color:#fff;padding:24px 32px}} header h1{{margin:0;font-size:1.5rem}}
main{{max-width:1100px;margin:0 auto;padding:24px}}
.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-bottom:24px}}
.kpi{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;font-size:.8rem;color:var(--muted)}}
.kpi span{{display:block;font-size:1.5rem;font-weight:700;color:var(--ink)}}
section{{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:18px 20px;margin-bottom:20px}}
h2{{margin:0 0 6px;font-size:1.1rem}} .cap{{color:var(--muted);margin:0 0 12px;font-size:.9rem}}
img{{max-width:100%;height:auto;background:#fff;border-radius:6px}}
.scroll{{overflow-x:auto;margin-top:12px}} table{{border-collapse:collapse;font-size:.85rem;width:100%}}
th,td{{text-align:left;padding:6px 10px;border-bottom:1px solid var(--line)}} th{{color:var(--muted)}}
</style></head><body><header><h1>{html.escape(title)}</h1></header><main>
<div class="kpis">{cards}</div>{''.join(body)}</main></body></html>"""
        path = self.export_path(name, ".html")
        path.write_text(page, encoding="utf-8")
        return path
