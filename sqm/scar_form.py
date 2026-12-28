"""Reads the SCAR tracking list "SUPPLIER ISSUE COLLECT DATA FORM" (sheet Form1) directly.

Sheet SCAR (older files: Form1) gives the cases, sheet Issue Tracking gives the defect records. A file without
Issue Tracking takes the defect records from the SCAR rows. The rows are turned into the Suppliers / Defects / Cases sheets of the import template, so the normal import checks still apply.
Nothing is guessed: what cannot be read is left out of the Defects list and reported with its Excel row number.
"""
import datetime as dt
import re
from collections import Counter

from .core import name_key, norm_key

NEEDED = ("SCAR No.", "Vendor Code", "Vendor Name", "Start time", "Occurrence Date", "Defect Category", "Defect Rate", "Part Number", "Final status")
ISSUE_NEEDED = ("Date", "PIC", "Defect Mode", "Problem Description", "Part No.", "Defect Qty", "Supplier")
RECEIVING_NEEDED = ("Month", "Site", "Supplier", "Receiving qty.", "CE qty.", "Receiving lot", "Reject lot")
CE_NEEDED = ("CE_NO(MR)", "Vendor Code", "Supplier", "Item", "Transaction Date", "Defect Quantity", "Site")
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
CATEGORY = {"wrongpart": "Wrong Part / Mix-up", "appearance": "Appearance", "dimension": "Dimension", "function": "Function", "wrongpartmixup": "Wrong Part / Mix-up", "multidefects": "Multi Defects", "wrongdesign": "Wrong Design / Version", "wrongversion": "Wrong Design / Version",
            "statorversionwrong": "Wrong Design / Version", "appearanceanddimension": "Multi Defects", "dimensionandappearance": "Multi Defects"}
NOT_A_DEFECT = {"overdue"}
DETECTED = {"productionline": "Production Line / EOL", "productionlineendoflineeol": "Production Line / EOL", "reliabilitylabtestusetest": "Reliability Lab / Use Test", "wh": "Warehouse", "qbjob": "QB", "qbstage": "QB", "qbline": "QB", "qbproduction": "QB", "suppliersite": "Supplier Site"}
STATUS = {"opening": "Open", "closed": "Closed", "cancelled": "Cancelled"}
_PAIR = re.compile(r"(\d+(?:,\d{3})*)\s*(?:pcs?)?\s*/{1,2}\s*(\d+(?:,\d{3})*)", re.I)
_QTY = re.compile(r"(\d+)\s*pcs?\b", re.I)


def find_header(rows, needed=NEEDED):
    """Index of the header row, or None when the sheet does not have all the needed columns."""
    need = {norm_key(n) for n in needed}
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


def rate_cell(v):
    """The Defect Rate cell as Excel shows it: text as typed, numbers as percent, dates that Excel made out of "1/5" as dates."""
    if isinstance(v, dt.datetime):
        return f"{v.day}-{v:%b}" if 2000 < v.year < 2100 else f"{v:%b}-{v.year % 100:02d}"
    if isinstance(v, (int, float)):
        return f"{round(v * 100, 2):g}%"
    return re.sub(r"\s+", " ", _text(v))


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


def convert(rows, sheet, own_defects=True):
    """rows: all rows of the SCAR sheet -> (rows_by_sheet, errors, warnings). own_defects=False: defect records come from elsewhere."""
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
        qty, insp = defect_rate(g("Defect Rate"))
        rate, loc, pic = g("Defect Rate"), re.sub(r"\s+", " ", _text(g("Detected at"))), _text(g("Picture"))
        more = {"Revision": _revision(g("Revision")), "DetectionLocation": loc, "DefectQty": "" if qty is None else qty, "InspectedQty": "" if insp is None else insp,
                "DefectRate": rate_cell(rate), "DefectPhoto": pic if pic.startswith("https://") else ""}
        if no in seen:
            err(n, f"SCAR No. {no} is already used on row {seen[no]}: this case is not imported, please renumber it")
        else:
            seen[no] = n
            cases.append({"CaseNumber": no, "CaseType": "SCAR", "SupplierCode": code, "PartNumber": part, "ProblemDescription": _text(g("Defect Description")), "DefectType": cat, "IssueDate": issue, "ResponseDueDate": _date(g("Request Reply Date")),
                          "ActualReplyDate": reply, "FinalStatus": _text(g("Final status")), "SCARStatus": _text(g("SCAR status")), "ActualClosureDate": closed, "EffectivenessVerified": "Yes" if _text(g("Verify SCAR date")) else "Pending", "RepeatDefect": {"yes": "Yes", "no": "No"}.get(norm_key(g("Repeat Issue")), ""), "ResponsibleSQE": sqe, "Status": status, **more, "__row__": n})
        if status == "Cancelled":
            notes["cancelled"] += 1
            continue
        if not own_defects:
            continue
        if norm_key(raw_cat) in NOT_A_DEFECT:
            notes["not_defect"] += 1
            continue
        if qty is None:
            raw = g("Defect Rate")
            notes["no_qty"] += 1
            warn(n, f'{no}: defect quantity cannot be read from Defect Rate "{raw.date() if isinstance(raw, dt.datetime) else _text(raw)}"')
            continue
        if not part:
            err(n, f"{no}: Part Number is empty, not counted as a defect record")
            continue
        sev = re.match(r"(?:other\s+)?(critical|major|minor)", _text(g("Classification")), re.I)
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


def convert_issues(rows, sheet, book):
    """Adds the rows of the Issue Tracking sheet to book as defect records -> (errors, warnings).
    The sheet has supplier names only: codes are taken from the SCAR cases of the same file."""
    h = find_header(rows, ISSUE_NEEDED)
    col = {}
    for i, c in enumerate(rows[h]):
        col.setdefault(norm_key(c), i)
    codes, parts, sqes = {}, {}, {}
    for s in book["Suppliers"]:
        codes.setdefault(name_key(s["SupplierName"]), []).append(s["SupplierCode"])
    cases_of = Counter(c["SupplierCode"] for c in book["Cases"])
    for c in book["Cases"]:
        parts.setdefault(c["SupplierCode"], set()).add(c["PartNumber"])
        sqes[c["ResponsibleSQE"]] = 1
    errors, warnings, defects, new, matched = [], [], [], {}, {}
    warn = lambda row, m: warnings.append(dict(sheet=sheet, row=row, msg=m))
    for n, r in enumerate(rows[h + 1:], start=h + 2):
        g = lambda name: r[col[norm_key(name)]] if norm_key(name) in col and col[norm_key(name)] < len(r) else None
        supplier, part = re.sub(r"\s+", " ", _text(g("Supplier"))), _text(g("Part No.")).split("/")[0].strip()
        if not any(_text(g(x)) for x in ("Date", "Supplier", "Part No.", "Problem Description")):
            continue
        if not supplier:
            errors.append(dict(sheet=sheet, row=n, msg="Supplier is empty"))
            continue
        found = codes.get(name_key(supplier), [])
        if found:
            code = max(found, key=lambda c: (part in parts.get(c, ()), cases_of[c]))
            if len(found) > 1:
                warn(n, f"{supplier} has more than one supplier code ({', '.join(found)}): {code} is used")
        else:
            code = supplier
            new[code] = dict(SupplierCode=code, SupplierName=supplier)
        pic = _text(g("PIC"))
        if pic not in matched:  # "Pham Ngoc Hoang" is written "Dev Pham Ngoc Hoang" on the SCAR sheet
            longer = [s for s in sqes if s.endswith(" " + pic)]
            matched[pic] = longer[0] if pic and pic not in sqes and len(longer) == 1 else pic
        mode = re.sub(r"\s+", " ", _text(g("Defect Mode")))
        loc = re.sub(r"\s+", " ", _text(g("Detected area")))
        d = {"Date": _date(g("Date")) or _text(g("Date")), "SupplierCode": code, "PartNumber": part, "Revision": _revision(g("Version")), "PartDescription": _text(g("Part name")),
             "DefectType": CATEGORY.get(norm_key(mode), mode), "DefectDescription": _text(g("Problem Description")), "DefectQty": _text(g("Defect Qty")), "InspectedQty": _text(g("Prod Qty/ Lot size")),
             "Severity": "-", "DetectionLocation": DETECTED.get(norm_key(loc), loc), "ResponsibleSQE": matched[pic], "EightDNumber": _text(g("Report No.")),
             "ShortTermAction": _text(g("Short term action")), "RootCause": _text(g("Root Cause")), "ImprovementAction": _text(g("Improvement Action")), "__row__": n}
        defects.append(d)
    book["Defects"] = defects
    book["Suppliers"] += new.values()
    head = [f"{len(defects)} defect records read from sheet {sheet}. It has no severity, so severity is shown as \"-\"."]
    if new:
        head.append(f"{len(new)} supplier(s) are not on the SCAR sheet and have no supplier code, their name is used instead: {', '.join(new)}")
    renamed = [f"{a} = {b}" for a, b in matched.items() if a != b]
    if renamed:
        head.append(f"PIC names matched to the SCAR sheet: {'; '.join(renamed)}")
    return errors, [dict(sheet=sheet, row=0, msg=m) for m in head] + warnings


def convert_receiving(rows, sheet, book, year):
    """Adds the monthly totals of the sheet "DPPM and LAR" to book as receiving records -> (errors, warnings).
    The sheet names the month only, so the caller gives the year."""
    h = find_header(rows, RECEIVING_NEEDED)
    col = {}
    for i, c in enumerate(rows[h]):
        col.setdefault(norm_key(c), i)
    codes, commodity, cases_of = {}, {}, Counter(c["SupplierCode"] for c in book["Cases"])
    for s in book["Suppliers"]:
        codes.setdefault(name_key(s["SupplierName"]), []).append(s["SupplierCode"])
    by_code = {s["SupplierCode"]: s for s in book["Suppliers"]}
    errors, warnings, out, new, seen, over = [], [], [], {}, Counter(), []
    for n, r in enumerate(rows[h + 1:], start=h + 2):
        g = lambda name: r[col[norm_key(name)]] if norm_key(name) in col and col[norm_key(name)] < len(r) else None
        month, supplier = _text(g("Month")).lower()[:3], re.sub(r"\s+", " ", _text(g("Supplier")))
        if not month and not supplier:
            continue
        qty = [g(x) for x in ("Receiving qty.", "CE qty.", "Receiving lot", "Reject lot")]
        bad = ("Month is not JAN..DEC" if month not in MONTHS else "Supplier is empty" if not supplier else
               "A quantity is blank or not a number" if not all(isinstance(v, (int, float)) and v >= 0 for v in qty) else
               "Reject lot is larger than Receiving lot" if qty[3] > qty[2] else None)
        if bad:
            errors.append(dict(sheet=sheet, row=n, msg=bad))
            continue
        found = codes.get(name_key(supplier), [])
        if found:
            code = max(found, key=lambda c: cases_of[c])
            if not by_code[code].get("Commodity"):  # known from Issue Tracking only
                by_code[code]["Commodity"] = _text(g("Commd."))
        else:
            code = supplier
            new[code] = dict(SupplierCode=code, SupplierName=supplier, Commodity=_text(g("Commd.")))
        site, commd = _text(g("Site")), _text(g("Commd."))
        lot = f"{month.upper()} {site} {commd}"
        seen[code, lot] += 1
        if seen[code, lot] > 1:
            lot += f" #{seen[code, lot]}"
        if qty[1] > qty[0]:
            over.append(n)
        out.append({"Date": f"{year}-{MONTHS.index(month) + 1:02d}-01", "SupplierCode": code, "PartNumber": "-", "Plant": site, "ProductCategory": commd, "LotNumber": lot,
                    "ReceivedQty": qty[0], "InspectedQty": 0, "IQCDefectQty": 0, "LotResult": "Rejected" if qty[3] else "Accepted",
                    "CEQty": qty[1], "ReceivingLots": qty[2], "RejectLots": qty[3], "__row__": n})
    book["Receiving"] = out
    book["Suppliers"] += new.values()
    head = [f"{len(out)} monthly receiving totals read from sheet {sheet}: DPPM = CE qty / Receiving qty, LAR = accepted lots / Receiving lots.",
            f"Sheet {sheet} names the month only: the year {year} is taken from the dates elsewhere in the file."]
    if new:
        head.append(f"{len(new)} supplier(s) of sheet {sheet} are not on the SCAR sheet, their name is used as code: {', '.join(new)}")
    if over:
        head.append(f"CE qty is larger than Receiving qty on row(s) {', '.join(map(str, over))} (kept as in the file)")
    return errors, [dict(sheet=sheet, row=0, msg=m) for m in head] + warnings


def convert_ce(rows, sheet):
    """All rows of the CE sheet -> (lines, errors, warnings). One line per row, repeated CE numbers included."""
    h = find_header(rows, CE_NEEDED)
    col = {}
    for i, c in enumerate(rows[h]):
        col.setdefault(norm_key(c), i)
    keys = {k: col.get(norm_key(k)) for k in (*CE_NEEDED, "Rev", "Item Desc", "Remark")}
    out, errors, numbers = [], [], Counter()
    for n, r in enumerate(rows[h + 1:], start=h + 2):
        g = lambda name: r[keys[name]] if keys[name] is not None and keys[name] < len(r) else None
        if all(v is None for v in r):
            continue
        date, part, qty = _date(g("Transaction Date")), _text(g("Item")), g("Defect Quantity")
        bad = ("Transaction Date is not a date" if not date else "Item is empty" if not part else
               "Defect Quantity is blank or not a number" if not isinstance(qty, (int, float)) or qty < 0 else None)
        if bad:
            errors.append(dict(sheet=sheet, row=n, msg=bad))
            continue
        numbers[_text(g("CE_NO(MR)"))] += 1
        out.append(dict(date=date, no=_text(g("CE_NO(MR)")), supplier=_text(g("Vendor Code")), name=_text(g("Supplier")), part=part, rev=_text(g("Rev")),
                        desc=_text(g("Item Desc")), defQty=int(qty) if qty == int(qty) else qty, remark=_text(g("Remark")), plant=_text(g("Site"))))
    warnings = [dict(sheet=sheet, row=0, msg=f"{len(out):,} CE lines read from sheet {sheet}: the Part Number Pareto counts their Defect Quantity.")]
    repeated = sum(v - 1 for v in numbers.values() if v > 1)
    if repeated:
        warnings.append(dict(sheet=sheet, row=0, msg=f"{repeated:,} line(s) repeat a CE number already listed (kept as in the file)"))
    return out, errors, warnings
