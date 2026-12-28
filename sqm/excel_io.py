"""Excel import (with photo extraction), import template and exports (Excel + PDF)."""
from __future__ import annotations
import io, os, re, threading, zipfile, datetime as dt
from . import core as Q, scar_form

HIDE_RE = re.compile(r"^\s*[-\u2022*\u2013]?\s*(demand|tti['\u2019]?s?\s*capa|on the way|tti stock|supplier stock)\b", re.I)


def clean_action(v):
    """Remove stock/demand lines from containment text (same rule as the HTML version)."""
    lines = [l for l in str("" if v is None else v).splitlines() if not HIDE_RE.match(l)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _sheet_for(name):
    k = Q.norm_key(name)
    for sn, spec in Q.SCHEMA.items():
        if k == Q.norm_key(sn) or k in [Q.norm_key(a) for a in spec["aliases"]]:
            return sn
    return None


def _rows_of(ws):
    it = ws.iter_rows(values_only=True)
    head, hdr_row = None, 0
    for hdr_row, row in enumerate(it, start=1):
        if row and any(c not in (None, "") for c in row):
            head = [str(c).strip() if c is not None else "" for c in row]
            break
    if not head:
        return []
    out = []
    n = 1
    for n, row in enumerate(it, start=hdr_row + 1):
        d = {h: v for h, v in zip(head, row) if h}
        d["__row__"] = n
        out.append(d)
    return out


def read_workbook(file_like):
    """-> dict(rows by template sheet, photos by Excel row, ignored sheets, errors, warnings). Accepts the import template or the SCAR form."""
    from openpyxl import load_workbook
    raw = file_like.read() if hasattr(file_like, "read") else open(file_like, "rb").read()
    wb = load_workbook(io.BytesIO(raw), data_only=True)
    rows, ignored = {}, []
    # The SCAR form is recognised by its columns, not by sheet names (its sheet "SCAR" is also a template sheet name).
    scar = issue = receiving = ce = None
    for ws in wb.worksheets:
        head = list(ws.iter_rows(max_row=20, values_only=True))
        if scar is None and scar_form.find_header(head) is not None:
            scar = ws
        elif issue is None and scar_form.find_header(head, scar_form.ISSUE_NEEDED) is not None:
            issue = ws
        elif receiving is None and scar_form.find_header(head, scar_form.RECEIVING_NEEDED) is not None:
            receiving = ws
        elif ce is None and scar_form.find_header(head, scar_form.CE_NEEDED) is not None:
            ce = ws
    if scar or issue or receiving or ce:
        book, errors, warnings = dict(Suppliers=[], Cases=[]), [], []
        if scar:
            book, errors, warnings = scar_form.convert(list(scar.iter_rows(values_only=True)), scar.title, own_defects=issue is None)
        if issue:
            e, w = scar_form.convert_issues(list(issue.iter_rows(values_only=True)), issue.title, book)
            errors, warnings = errors + e, warnings + w
        if receiving:
            year = _data_year(wb, book)
            if year:
                e, w = scar_form.convert_receiving(list(receiving.iter_rows(values_only=True)), receiving.title, book, year)
            else:
                e, w = [dict(sheet=receiving.title, row=0, msg="No date in the file tells which year the months belong to: sheet not read")], []
            errors, warnings = errors + e, warnings + w
        if ce:
            book["CE"], e, w = scar_form.convert_ce(list(ce.iter_rows(values_only=True)), ce.title)
            errors, warnings = errors + e, warnings + w
        return dict(rows={k: v for k, v in book.items() if v}, photos={}, ignored=[], errors=errors, warnings=warnings)
    for ws in wb.worksheets:
        sn = _sheet_for(ws.title)
        if sn:
            rows[sn] = _rows_of(ws)
        else:
            ignored.append(ws.title)
    photos = _extract_photos(raw, wb)
    return dict(rows=rows, photos=photos, ignored=ignored, errors=[], warnings=[])


def _data_year(wb, book):
    """Year of the latest date on the CE sheet (Transaction Date), else of the defect and case records."""
    for ws in wb.worksheets:
        head = next(ws.iter_rows(max_row=1, values_only=True), ())
        if "Transaction Date" in head:
            i = head.index("Transaction Date")
            years = [r[i].year for r in ws.iter_rows(min_row=2, values_only=True) if len(r) > i and isinstance(r[i], dt.datetime)]
            if years:
                return max(years)
    dates = [r.get("Date") or r.get("IssueDate") or "" for k in ("Defects", "Cases") for r in book.get(k, [])]
    years = [int(d[:4]) for d in dates if d[:4].isdigit()]
    return max(years) if years else None


def _extract_photos(raw, wb):
    """Floating pictures anchored to a row of the Defects sheet -> {excel_row: bytes} (first picture per row)."""
    out = {}
    for ws in wb.worksheets:
        if _sheet_for(ws.title) != "Defects":
            continue
        for img in getattr(ws, "_images", []):
            try:
                row = img.anchor._from.row + 1
                data = img._data()
                out.setdefault(row, data)
            except Exception:
                continue
    return out


def attach_photos(data, photos):
    """Attach the picture anchored on the same Excel row as the defect record. Photos live in the session only."""
    n = 0
    for d in data["def"]:
        p = photos.get(d.get("_row"))
        if p:
            d["_photo"] = p
            n += 1
    return n


# ------------------------------------------------------------------ template
def template_bytes():
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws0 = wb.active
    ws0.title = "README"
    for i, t in enumerate(["SQM Input Template", "Fill one sheet per data type. Headers in row 1. Dates as yyyy-mm-dd. Required columns are marked with * in the header comment row of 'Lookups'.",
                           "PPM needs Receiving (ReceivedQty) and Defects (DefectQty). Do not rename headers. Do not leave required cells blank.",
                           "LotResult: Accepted / Rejected / AOD. Severity: Critical / Major / Minor. CaseType: 8D / SCAR / CAPA. Status: Open / Closed / Cancelled."], 1):
        ws0.cell(i, 1, t)
    ws0["A1"].font = Font(bold=True, size=14)
    fill = PatternFill("solid", fgColor="1F3A5F")
    for sn, spec in Q.SCHEMA.items():
        ws = wb.create_sheet(sn)
        for j, f in enumerate(spec["fields"], 1):
            c = ws.cell(1, j, f["l"])
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = fill
            ws.column_dimensions[c.column_letter].width = max(14, len(f["l"]) + 4)
        ws.freeze_panes = "A2"
    lk = wb.create_sheet("Lookups")
    lk.append(["Sheet", "Column", "Required", "Type", "Allowed values"])
    for sn, spec in Q.SCHEMA.items():
        for f in spec["fields"]:
            lk.append([sn, f["l"], "Yes" if f["req"] else "", f["t"] or "text", "/".join(f["en"]) if f["en"] else ""])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


# ------------------------------------------------------------------ export
def _autosize(ws):
    for col in ws.columns:
        w = max((len(str(c.value)) for c in col if c.value is not None), default=8)
        ws.column_dimensions[col[0].column_letter].width = min(60, max(10, w + 2))


def _write(ws, head, rows):
    from openpyxl.styles import Font, PatternFill
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F3A5F")
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    ws.freeze_panes = "A2"
    _autosize(ws)


def export_full_excel(Fx, rows, cs, al, ins, notes=None, sample=False):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Scorecard"
    if sample:
        ws.append(["SAMPLE DATA - not real"])
    _write(ws, ["Supplier", "Code", "Commodity", "SQE", "Status", "Lots", "Received pcs", "Defect pcs", "PPM", "PPM band", "Lot rej %", "8D on-time %", "Last audit", "Score", "Grade", "Risk", "Reasons", "SQE comment", "Recommended action"],
           [[r["name"], r["code"], r["commodity"], r["sqe"], r["status"], r["lm"]["lots"], r["lm"]["recQty"], r["defQty"], None if r["ppm"] is None else round(r["ppm"]), r["band"],
             None if r["lm"]["lotRej"] is None else round(r["lm"]["lotRej"], 2), None if r["onTime"] is None else round(r["onTime"]), r["au"]["score"] if r["au"] else None,
             None if r["score"] is None else round(r["score"]), r["grade"], r["risk"], "; ".join(r["reasons"]),
             (notes or {}).get("sup:" + r["code"], {}).get("comment", ""), (notes or {}).get("sup:" + r["code"], {}).get("action", "")] for r in rows])
    w = wb.create_sheet("Receiving")
    _write(w, [f["l"] for f in Q.SCHEMA["Receiving"]["fields"]], [[r.get(f["k"]) for f in Q.SCHEMA["Receiving"]["fields"]] for r in Fx.rec])
    w = wb.create_sheet("Defects")
    flds = [f for f in Q.SCHEMA["Defects"]["fields"] if f["k"] != "photo"]
    _write(w, [f["l"] for f in flds], [[r.get(f["k"]) for f in flds] for r in getattr(Fx, "def")])
    w = wb.create_sheet("Cases")
    _write(w, ["Case", "Type", "Supplier", "Part", "Issue date", "Due", "Replied", "Closed", "Final status", "SCAR status", "Step", "Status", "State", "Overdue days", "Flags", "Repeat"],
           [[c["no"], c["type"], Fx.sup_map.get(c["supplier"], {}).get("name", c["supplier"]), c["part"], c["issue"], c["due"], c.get("replied"), c["closed"], c.get("final"), c.get("scar"), c["step"], c["status"], c["st"]["label"], c["overdueDays"], "; ".join(c["flags"]), "Yes" if c["repeatFlag"] else ""] for c in cs["rows"]])
    w = wb.create_sheet("Audits")
    _write(w, [f["l"] for f in Q.SCHEMA["Audits"]["fields"]], [[r.get(f["k"]) for f in Q.SCHEMA["Audits"]["fields"]] for r in Fx.audits])
    w = wb.create_sheet("Alerts")
    _write(w, ["Severity", "Category", "Alert"], [[a["sev"], a["cat"], a["text"]] for a in al])
    w = wb.create_sheet("Insights")
    _write(w, ["Question", "FACT", "Supporting facts", "HYPOTHESIS", "RECOMMENDATION", "Proposed owner", "Proposed target date", "Risk", "Caution", "Status"],
           [[i["q"], i["finding"], " | ".join(i["support"]), i["hypothesis"], i["action"], i["owner"], i["target"], i["risk"], i.get("caution", ""), i["status"]] for i in ins])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def report_excel(R):
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Summary"
    ws.append([R["title"]])
    ws.append([f"Period: {R['per']['from_']} to {R['per']['to']}"])
    if R["sample"]:
        ws.append(["SAMPLE DATA - not real"])
    ws.append([])
    ws.append(["Conclusions (computed from the data)"])
    for c in R["conclusions"]:
        ws.append([c])
    ws.append([])
    ws.append(["Management comment (entered by user)"])
    ws.append([R["comment"] or "(none)"])
    for s in R["sections"]:
        if s.get("kpis"):
            for l, v, _ in s["kpis"]:
                ws.append([s["title"], l, v])
    ws.column_dimensions["A"].width = 60
    for i, s in enumerate([s for s in R["sections"] if s.get("table")], 1):
        w = wb.create_sheet(re.sub(r"[\\/*?:\[\]]", "", s["title"])[:28] or f"T{i}")
        _write(w, s["table"]["head"], s["table"]["rows"])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


_PDFIUM = threading.Lock()  # pdfium is not thread-safe and every browser session is a thread


def pdf_pages(data):
    import pypdfium2
    with _PDFIUM, pypdfium2.PdfDocument(data) as doc:
        return len(doc)


def pdf_page_image(data, index, scale=1.6):
    import pypdfium2
    with _PDFIUM, pypdfium2.PdfDocument(data) as doc:
        return doc[index].render(scale=scale).to_pil()


_CJK_FILE = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"  # installed from packages.txt
_WIDE = re.compile("[^\x00-\xff\u2013-\u2022\u20ac]+")  # characters that Helvetica cannot draw


def _cjk_font():
    """Name of a font with Chinese (and Vietnamese) characters, registered once."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    if os.path.exists(_CJK_FILE):
        if "CJK" not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont("CJK", _CJK_FILE, subfontIndex=0))
        return "CJK"
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))  # not embedded: relies on the PDF reader
    return "STSong-Light"


def report_pdf(R):
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    st = getSampleStyleSheet()
    cjk = _cjk_font()
    cell_style = st["BodyText"].clone("cell", fontSize=7, leading=8.5, spaceBefore=0)  # same size as the other table cells
    mark = lambda s: _WIDE.sub(lambda m: f'<font name="{cjk}">{m.group()}</font>', _esc(s))
    b = io.BytesIO()
    doc = SimpleDocTemplate(b, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    el = [Paragraph(R["title"], st["Title"]), Paragraph(f"Period: {R['per']['from_']} to {R['per']['to']}" + ("  |  SAMPLE DATA - not real" if R["sample"] else ""), st["Normal"]), Spacer(1, 8)]
    el.append(Paragraph("Conclusions (computed from the data)", st["Heading3"]))
    for c in R["conclusions"]:
        el.append(Paragraph("&bull; " + mark(c), st["Normal"]))
    if R["comment"]:
        el += [Spacer(1, 6), Paragraph("Management comment", st["Heading3"]), Paragraph(mark(R["comment"]), st["Normal"])]
    for s in R["sections"]:
        el += [Spacer(1, 8), Paragraph(_esc(s["title"]), st["Heading3"])]
        if s.get("kpis"):
            t = Table([[l for l, _, _ in s["kpis"]], [str(v) for _, v, _ in s["kpis"]]])
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8EEF5")), ("FONTSIZE", (0, 0), (-1, -1), 8)]))
            el.append(t)
        if s.get("line"):
            ln = s["line"]
            el.append(Paragraph("; ".join(f"{a}: {'-' if v is None else v}" for a, v in zip(ln["labels"], ln["values"])) + f"  (target {ln['target']})", st["Normal"]))
        if s.get("table") and s["table"]["rows"]:
            data = [s["table"]["head"]] + [[Paragraph(mark(v), cell_style) if len(str(v)) > 28 else str(v) for v in r] for r in s["table"]["rows"]]
            t = Table(data, repeatRows=1)
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.3, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white), ("FONTSIZE", (0, 0), (-1, -1), 7), ("VALIGN", (0, 0), (-1, -1), "TOP")]
                                  + [("FONTNAME", (x, y), (x, y), cjk) for y, r in enumerate(data) for x, v in enumerate(r) if isinstance(v, str) and _WIDE.search(v)]))
            el.append(t)
    doc.build(el)
    return b.getvalue()


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
