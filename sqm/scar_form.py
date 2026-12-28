"""Reads the SCAR tracking list "SUPPLIER ISSUE COLLECT DATA FORM" (sheet Form1) directly.

The rows are turned into the Suppliers / Defects / Cases sheets of the import template, so the normal import checks still apply.
Nothing is guessed: what cannot be read is left out of the Defects list and reported with its Excel row number.
"""
import datetime as dt
import re
from collections import Counter

from .core import norm_key

NEEDED = ("SCAR No.", "Vendor Code", "Vendor Name", "Start time", "Occurrence Date", "Defect Category", "Defect Rate", "Part Number", "Final status")
CATEGORY = {"appearance": "Appearance", "dimension": "Dimension", "function": "Function", "wrongpartmixup": "Wrong Part / Mix-up", "multidefects": "Multi Defects", "wrongdesign": "Wrong Design / Version", "wrongversion": "Wrong Design / Version",
            "statorversionwrong": "Wrong Design / Version", "appearanceanddimension": "Multi Defects", "dimensionandappearance": "Multi Defects"}
NOT_A_DEFECT = {"overdue"}
DETECTED = {"productionlineendoflineeol": "Production Line / EOL", "reliabilitylabtestusetest": "Reliability Lab / Use Test", "wh": "Warehouse", "qbjob": "QB", "qbstage": "QB", "qbline": "QB", "qbproduction": "QB", "suppliersite": "Supplier Site"}
STATUS = {"opening": "Open", "closed": "Closed", "cancelled": "Cancelled"}
_PAIR = re.compile(r"(\d+(?:,\d{3})*)\s*(?:pcs?)?\s*/{1,2}\s*(\d+(?:,\d{3})*)", re.I)
_QTY = re.compile(r"(\d+)\s*pcs?\b", re.I)


def find_header(rows):
    """Index of the header row, or None when this is not the SCAR form."""
    need = {norm_key(n) for n in NEEDED}
    for i, r in enumerate(rows[:20]):
        if need <= {norm_key(c) for c in r if c is not None}:
            return i
    return None


def defect_rate(v):
    """'25% (5/20)' -> (5, 20); '5pcs' -> (5, None); anything unclear -> (None, None)."""
    if not isinstance(v, str):
        return None, None  # a bare percentage, or "1/5" that Excel turned into a date
    t = v.replace("（", "(").replace("）", ")")
    pairs = {(int(a.replace(",", "")), int(b.replace(",", ""))) for a, b in _PAIR.findall(t)}
    if len(pairs) == 1:
        a, b = pairs.pop()
        return (a, b) if 0 < a <= b else (None, None)
    q = _QTY.findall(t)
    if not pairs and len(q) == 1 and "%" not in t and "shift" not in t.lower() and not re.search(r"\d\s*[-~]\s*\d", t):
        return int(q[0]) or None, None
    return None, None


def _text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _date(v):
    return v.date().isoformat() if isinstance(v, dt.datetime) else ""


def _revision(v):
    return f"{v.month}/{v.day}" if isinstance(v, dt.datetime) else _text(v)  # Excel turns "1/1" into a date


def convert(rows, sheet):
    """rows: all rows of the sheet -> (rows_by_sheet, errors, warnings)."""
    h = find_header(rows)
    col = {}
    for i, c in enumerate(rows[h]):
        col.setdefault(norm_key(c), i)
    errors, warnings, notes = [], [], Counter()
    names, commodities, cases, defects, seen = {}, {}, [], [], {}
    err = lambda row, m: errors.append(dict(sheet=sheet, row=row, msg=m))
    warn = lambda row, m: warnings.append(dict(sheet=sheet, row=row, msg=m))
    for n, r in enumerate(rows[h + 1:], start=h + 2):
        g = lambda name: r[col[norm_key(name)]] if norm_key(name) in col and col[norm_key(name)] < len(r) else None
        no, code = _text(g("SCAR No.")), _text(g("Vendor Code"))
        if not no:
            if sum(c not in (None, "") for c in r) > 3:
                err(n, "SCAR No. is empty")
            continue
        notes["total"] += 1
        if not re.fullmatch(r"\d{3,6}", code):
            err(n, f'{no}: Vendor Code "{code}" is missing or not a supplier code (3-6 digits)')
            continue
        names.setdefault(code, Counter())[re.sub(r"\s+", " ", _text(g("Vendor Name"))) or code] += 1
        commodities.setdefault(code, Counter())[_text(g("Commodity"))] += 1
        issue, reply = _date(g("Start time")), _date(g("Actual Reply Date"))
        raw_cat = re.sub(r"\s+", " ", _text(g("Defect Category")))
        cat = CATEGORY.get(norm_key(raw_cat), raw_cat)
        if not isinstance(g("Final status"), str) or not g("Final status").strip():
            status = "Open"
            notes["no_status"] += 1
        else:
            status = STATUS.get(norm_key(g("Final status")), _text(g("Final status")))
        part = _text(g("Part Number")).split("/")[0].strip()
        sqe = re.sub(r"\s*\(VN[^)]*\)\s*$", "", _text(g("Name")))
        closed = reply if status == "Closed" else ""
        if closed and issue and closed < issue:
            closed = ""
            notes["reply_first"] += 1
        if no in seen:
            err(n, f"SCAR No. {no} is already used on row {seen[no]}: this case is not imported, please renumber it")
        else:
            seen[no] = n
            cases.append({"CaseNumber": no, "CaseType": "SCAR", "SupplierCode": code, "PartNumber": part, "ProblemDescription": _text(g("Defect Description")), "DefectType": cat, "IssueDate": issue, "ResponseDueDate": _date(g("Request Reply Date")),
                          "ActualReplyDate": reply, "FinalStatus": _text(g("Final status")), "SCARStatus": _text(g("SCAR status")), "ActualClosureDate": closed, "EffectivenessVerified": "Yes" if _text(g("Verify SCAR date")) else "Pending", "RepeatDefect": {"yes": "Yes", "no": "No"}.get(norm_key(g("Repeat Issue")), ""), "ResponsibleSQE": sqe, "Status": status, "__row__": n})
        if status == "Cancelled":
            notes["cancelled"] += 1
            continue
        if norm_key(raw_cat) in NOT_A_DEFECT:
            notes["not_defect"] += 1
            continue
        qty, insp = defect_rate(g("Defect Rate"))
        if qty is None:
            raw = g("Defect Rate")
            notes["no_qty"] += 1
            warn(n, f'{no}: defect quantity cannot be read from Defect Rate "{raw.date() if isinstance(raw, dt.datetime) else _text(raw)}"')
            continue
        if not part:
            err(n, f"{no}: Part Number is empty, not counted as a defect record")
            continue
        sev = re.match(r"(?:other\s+)?(critical|major|minor)", _text(g("Classification")), re.I)
        loc = re.sub(r"\s+", " ", _text(g("Detected at")))
        pic = _text(g("Picture"))
        defects.append({"Date": _date(g("Occurrence Date")), "SupplierCode": code, "PartNumber": part, "Revision": _revision(g("Revision")), "PartDescription": _text(g("Part Description")), "DefectType": cat, "DefectDescription": _text(g("Defect Description")),
                        "DefectQty": qty, "InspectedQty": insp, "Severity": sev.group(1).capitalize() if sev else "", "DetectionLocation": DETECTED.get(norm_key(loc), loc), "ResponsibleSQE": sqe, "EightDNumber": no,
                        "Plant": _text(g("Organization Code")).split(" ")[0], "DefectPhoto": pic if pic.startswith("https://") else "", "__row__": n})
    suppliers = [{"SupplierCode": c, "SupplierName": names[c].most_common(1)[0][0], "Commodity": commodities[c].most_common(1)[0][0]} for c in sorted(names, key=int)]
    same = Counter(s["SupplierName"] for s in suppliers)
    for s in suppliers:  # one name under two codes: show the code, so that they are not mixed up
        if same[s["SupplierName"]] > 1:
            s["SupplierName"] += f" [{s['SupplierCode']}]"
    head = [f"{notes['total']} SCAR read. This file has no receiving data and no audits, so PPM, IQC defect rate, lot rejection and audit KPIs stay empty until you import them."]
    for k, m in (("cancelled", "cancelled SCAR: kept as cancelled cases, not counted as defects"), ("no_qty", "SCAR kept as cases but without defect quantity, because Defect Rate has no clear count such as 25% (5/20) (rows listed below)"),
                 ("no_status", "SCAR without Final status: imported as Open"), ("reply_first", "closed SCAR replied before the SCAR was submitted: closed without a closure date"), ("not_defect", "SCAR with category Overdue: kept as cases, not counted as defects")):
        if notes[k]:
            head.append(f"{notes[k]} {m}")
    head.append("The file has no D-step: open cases are shown at D1, closed cases at D8.")
    return dict(Suppliers=suppliers, Defects=defects, Cases=cases), errors, [dict(sheet=sheet, row=0, msg=m) for m in head] + warnings
