"""SQM core: data model, import validation, filters, KPI math, alerts, rule-based insights.
Pure Python (no Streamlit). Mirrors the logic of the earlier HTML version so results can be cross-checked."""
from __future__ import annotations
import math, re, copy, datetime as dt
from collections import Counter
from types import SimpleNamespace

DAY = dt.timedelta(days=1)


def jsround(x):
    return math.floor(x + 0.5)


def p2(n):
    return f"{n:02d}"


def today_iso():
    return dt.date.today().isoformat()


def _d(s):
    return dt.date.fromisoformat(s)


def add_days(s, n):
    return (_d(s) + dt.timedelta(days=n)).isoformat()


def diff_days(a, b):
    return (_d(a) - _d(b)).days


def month_start(s):
    return s[:7] + "-01"


def month_end(s):
    d = _d(month_start(s))
    nxt = dt.date(d.year + (d.month // 12), d.month % 12 + 1, 1)
    return (nxt - DAY).isoformat()


def add_months_start(s, n):
    d = _d(month_start(s))
    m = d.year * 12 + (d.month - 1) + n
    return dt.date(m // 12, m % 12 + 1, 1).isoformat()


def norm_key(s):
    return re.sub(r"[^a-z0-9]", "", str(s if s is not None else "").lower())


def _sum(a, f):
    return sum(f(x) for x in a)


# ------------------------------------------------------------------ settings
DEF_SET = dict(ppmTarget=500, lotRejTarget=2, defRateTarget=0.5, onTimeTarget=90, auditPass=80, auditCond=70, dueSoonDays=7,
               rcDays=14, caDays=30, repeatDays=365, bandA=300, bandB=500, bandC=800, wPpm=40, wLot=20, w8d=20, wAudit=20,
               gradeA=90, gradeB=80, gradeC=70, trendPct=20, minLots=5)

LOTRES = dict(accepted="Accepted", accept="Accepted", ok="Accepted", passed="Accepted", rejected="Rejected", reject="Rejected", ng="Rejected",
              fail="Rejected", aod="AOD", acceptondeviation="AOD", deviation="AOD", useasis="AOD")
LOTRES["pass"] = "Accepted"


def _step_fn(v):
    m = re.match(r"^d?\s*([1-8])", str(v).strip(), re.I)
    return "D" + m.group(1) if m else None


def F(k, l, req=0, t=None, al=(), en=None, syn=None, default=..., mn=None, mx=None, fn=None):
    return dict(k=k, l=l, req=req, t=t, al=list(al), en=en, syn=syn, def_=default, min=mn, max=mx, fn=fn)


SCHEMA = {
    "Suppliers": dict(key="suppliers", aliases=["suppliers", "supplier", "suppliermaster", "vendors"], fields=[
        F("code", "SupplierCode", 1, al=["code", "vendorcode", "supplierid"]),
        F("name", "SupplierName", 1, al=["name", "vendorname", "supplier"]),
        F("category", "SupplierCategory", al=["category", "tier", "supplierclass"]),
        F("commodity", "Commodity", al=["commoditygroup"]),
        F("status", "SupplierStatus", t="enum", en=["Approved", "Conditional", "Probation", "Disqualified", "New"], al=["status"], default="Approved"),
        F("sqe", "SQEOwner", al=["sqe", "responsiblesqe", "owner"]),
        F("country", "Country")]),
    "Receiving": dict(key="rec", aliases=["receiving", "lots", "incoming", "iqc", "receivinglots"], fields=[
        F("date", "Date", 1, "date", ["receivingdate", "receiptdate"]),
        F("supplier", "SupplierCode", 1, al=["vendorcode"]),
        F("part", "PartNumber", 1, al=["partno", "part"]),
        F("rev", "Revision", al=["version", "reversion", "rev"]),
        F("desc", "PartDescription", al=["description"]),
        F("prodCat", "ProductCategory", al=["product"]),
        F("plant", "Plant", al=["factory", "plantfactory"]),
        F("lot", "LotNumber", 1, al=["lot", "lotno"]),
        F("recQty", "ReceivedQty", 1, "num", ["receivedquantity", "receivingqty", "qty"], mn=0),
        F("inspQty", "InspectedQty", t="num", al=["inspectedquantity", "sampleqty"], mn=0),
        F("iqcDef", "IQCDefectQty", t="num", al=["iqcdefect", "defectqtyiqc", "incomingdefectqty"], mn=0),
        F("result", "LotResult", 1, "enum", ["result", "disposition", "lotdisposition"], en=["Accepted", "Rejected", "AOD"], syn=LOTRES),
        # one record per month/site/commodity total (sheet "DPPM and LAR") instead of one record per lot
        F("ceQty", "CEQty", t="num", mn=0),
        F("lots", "ReceivingLots", t="num", mn=0),
        F("rejLots", "RejectLots", t="num", mn=0)]),
    "Defects": dict(key="def", aliases=["defects", "defect", "defectlist", "issues"], fields=[
        F("date", "Date", 1, "date", ["defectdate", "occurrencedate", "detectdate"]),
        F("supplier", "SupplierCode", 1, al=["vendorcode"]),
        F("part", "PartNumber", 1, al=["partno", "part"]),
        F("rev", "Revision", al=["version", "reversion", "rev"]),
        F("desc", "PartDescription", al=["description"]),
        F("lot", "LotNumber", al=["lot", "lotno"]),
        F("type", "DefectType", 1, al=["defectmode", "defectcategory"]),
        F("ddesc", "DefectDescription", al=["problemdescription", "issue"]),
        F("defQty", "DefectQty", 1, "num", ["defectquantity", "ngqty"], mn=0),
        F("inspQty", "InspectedQty", t="num", al=["inspectedquantity"], mn=0),
        F("severity", "Severity", t="enum", en=["Critical", "Major", "Minor", "-"], default="Minor", syn=dict(crit="Critical", high="Critical", medium="Major", low="Minor")),
        F("process", "Process", al=["processstep"]),
        F("location", "DetectionLocation", al=["detectionat", "detectat", "detectedarea"]),
        F("sqe", "ResponsibleSQE", al=["sqe", "sqeowner"]),
        F("eightd", "EightDNumber", al=["8dnumber", "8dno", "caseno", "scarno", "scarnumber"]),
        F("plant", "Plant", al=["factory"]),
        F("shortTerm", "ShortTermAction", al=["containmentaction", "containment"]),
        F("lesson", "LessonLearned", al=["lessonslearned"]),
        F("improve", "ImprovementAction", al=["correctiveaction"]),
        F("rootCause", "RootCause", al=["rootcauseanalysis"]),
        F("photo", "DefectPhoto", al=["photo", "defectphotos", "defectimage", "defectpicture"])]),
    "Cases": dict(key="cases", aliases=["cases", "8d", "scar", "capa", "8dscarcapa", "8dtracking"], fields=[
        F("no", "CaseNumber", 1, al=["8dnumber", "8dno", "scarno", "scarnumber", "caseno"]),
        F("type", "CaseType", t="enum", en=["8D", "SCAR", "CAPA"], default="8D", al=["type"]),
        F("supplier", "SupplierCode", 1, al=["vendorcode"]),
        F("part", "PartNumber", al=["partno", "part"]),
        F("problem", "ProblemDescription", al=["problem", "issue"]),
        F("defType", "DefectType", al=["defectmode"]),
        F("issue", "IssueDate", 1, "date", ["opendate", "date"]),
        F("due", "ResponseDueDate", t="date", al=["duedate", "targetdate"]),
        F("replied", "ActualReplyDate", t="date", al=["actualreply", "replydate"]),
        F("final", "FinalStatus"),
        F("scar", "SCARStatus"),
        F("closed", "ActualClosureDate", t="date", al=["closuredate", "closeddate"]),
        F("step", "CurrentDStep", t="enum", en=["D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8"], al=["dstep", "currentstep", "step"], fn=_step_fn),
        F("rootCause", "RootCause", al=["rootcauseanalysis"]),
        F("corrective", "CorrectiveAction", al=["permanentcorrectiveaction", "correctiveactions"]),
        F("verified", "EffectivenessVerified", t="enum", en=["Yes", "No", "Pending"], default="Pending", al=["effectivenessverification", "verified"], syn=dict(y="Yes", verified="Yes", n="No")),
        F("repeat", "RepeatDefect", t="enum", en=["Yes", "No"], default="", al=["repeatdefectstatus", "repeat"], syn={"y": "Yes", "n": "No", "true": "Yes", "false": "No"}),
        F("sqe", "ResponsibleSQE", al=["sqe", "sqeowner"]),
        F("pic", "SupplierPIC", al=["pic", "suppliercontact"]),
        F("rev", "Revision", al=["version", "rev"]),
        F("location", "DetectionLocation", al=["detectedat"]),
        F("defQty", "DefectQty", t="num", mn=0),
        F("inspQty", "InspectedQty", t="num", mn=0),
        F("rate", "DefectRate"),
        F("photo", "DefectPhoto", al=["photo"]),
        F("status", "Status", t="enum", en=["Open", "Closed", "Cancelled"], default="", al=["8dstatus", "casestatus"], syn=dict(close="Closed", done="Closed", canceled="Cancelled", cancel="Cancelled", opening="Open", inprogress="Open"))]),
    "Audits": dict(key="audits", aliases=["audits", "audit", "supplieraudit"], fields=[
        F("date", "AuditDate", 1, "date", ["date"]),
        F("supplier", "SupplierCode", 1, al=["vendorcode"]),
        F("type", "AuditType", al=["type"]),
        F("score", "Score", 1, "num", ["auditscore"], mn=0, mx=100),
        F("result", "Result", t="enum", en=["Pass", "Conditional", "Fail"], default="", al=["auditresult"], syn=dict(passed="Pass", failed="Fail")),
        F("majorNC", "MajorNC", t="num", default=0, al=["majornonconformity"], mn=0),
        F("minorNC", "MinorNC", t="num", default=0, al=["minornonconformity"], mn=0),
        F("next", "NextAuditDate", t="date", al=["nextaudit"]),
        F("auditor", "Auditor")]),
}
KEYS = {**{v["key"]: k for k, v in SCHEMA.items()}, "ce": "CE lines"}


def to_iso_date(v):
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    if hasattr(v, "to_pydatetime"):  # pandas Timestamp
        try:
            return v.to_pydatetime().date().isoformat()
        except Exception:
            return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        if v != v or v < 20000 or v > 80000:
            return None
        return (dt.date(1899, 12, 30) + dt.timedelta(days=int(round(v)))).isoformat()
    s = str(v).strip()
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s) or re.match(r"^(\d{4})/(\d{1,2})/(\d{1,2})", s)
    if m:
        return _valid(int(m[1]), int(m[2]), int(m[3]))
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", s)  # day first
    if m:
        return _valid(int(m[3]), int(m[2]), int(m[1]))
    if re.match(r"^\d{5}$", s):
        return to_iso_date(float(s))
    return None


def _valid(y, mo, d):
    try:
        return dt.date(y, mo, d).isoformat()
    except ValueError:
        return None


def match_enum(v, f):
    if f["fn"]:
        return f["fn"](v)
    s = norm_key(v)
    for e in f["en"]:
        if norm_key(e) == s:
            return e
    if f["syn"] and s in f["syn"]:
        return f["syn"][s]
    return None


def map_headers(keys, spec):
    m = {}
    for f in spec["fields"]:
        names = [norm_key(f["l"])] + [norm_key(a) for a in f["al"]]
        hit = next((k for k in keys if norm_key(k) in names), None)
        if hit is not None:
            m[f["k"]] = hit
    return m


def _blank(v):
    return v is None or v == "" or (isinstance(v, float) and v != v)


def parse_rows(rows, spec, sheet):
    out, errors, warnings = [], [], []
    if not rows:
        return out, errors, warnings
    keyset = []
    for r in rows[:200]:
        for k in r:
            if k != "__row__" and k not in keyset:
                keyset.append(k)
    mp = map_headers(keyset, spec)
    missing = [f["l"] for f in spec["fields"] if f["req"] and f["k"] not in mp]
    if missing:
        errors.append(dict(sheet=sheet, row=1, msg="Missing required column(s): " + ", ".join(missing)))
        return out, errors, warnings
    for i, r in enumerate(rows):
        row_no = r.get("__row__", i + 2)
        if all(_blank(v) for k, v in r.items() if k != "__row__"):
            continue
        rec, bad = {}, None
        for f in spec["fields"]:
            v = r.get(mp[f["k"]], "") if f["k"] in mp else ""
            if isinstance(v, str):
                v = v.strip()
            if _blank(v):
                if f["req"]:
                    bad = f["l"] + " is required"
                    break
                rec[f["k"]] = f["def_"] if f["def_"] is not ... else (None if f["t"] in ("num", "date") else "")
                continue
            if f["t"] == "num":
                try:
                    n = float(str(v).replace(",", ""))
                    if n != n or n in (float("inf"), float("-inf")):
                        raise ValueError
                except ValueError:
                    bad = f"{f['l']} must be a number (got \"{v}\")"
                    break
                if f["min"] is not None and n < f["min"]:
                    bad = f"{f['l']} must be >= {f['min']}"
                    break
                if f["max"] is not None and n > f["max"]:
                    bad = f"{f['l']} must be <= {f['max']}"
                    break
                rec[f["k"]] = int(n) if n == int(n) else n
            elif f["t"] == "date":
                d = to_iso_date(v)
                if not d:
                    bad = f"{f['l']} is not a valid date (got \"{v}\")"
                    break
                rec[f["k"]] = d
            elif f["t"] == "enum":
                e = match_enum(v, f)
                if not e:
                    bad = f"{f['l']} must be one of {'/'.join(f['en'])} (got \"{v}\")"
                    break
                rec[f["k"]] = e
            else:
                rec[f["k"]] = str(v)
        if not bad:
            bad = _post(sheet, rec, warnings, row_no)
        if bad:
            errors.append(dict(sheet=sheet, row=row_no, msg=bad))
        else:
            rec["_row"] = row_no
            out.append(rec)
    return out, errors, warnings


def _post(sheet, r, warnings, row):
    if sheet == "Receiving":
        if r["inspQty"] is None:
            r["inspQty"] = r["recQty"]
        if r["iqcDef"] is None:
            r["iqcDef"] = 0
        if r["inspQty"] > r["recQty"]:
            return "InspectedQty cannot exceed ReceivedQty"
        if r["iqcDef"] > r["inspQty"]:
            return "IQCDefectQty cannot exceed InspectedQty"
    elif sheet == "Defects":
        if r["inspQty"] is not None and r["defQty"] > r["inspQty"] and r["inspQty"] > 0:
            warnings.append(dict(sheet=sheet, row=row, msg="DefectQty is larger than InspectedQty"))
    elif sheet == "Cases":
        if r["closed"] and r["closed"] < r["issue"]:
            return "ActualClosureDate is before IssueDate"
        if r["due"] and r["due"] < r["issue"]:
            warnings.append(dict(sheet=sheet, row=row, msg="ResponseDueDate is before IssueDate"))
        if not r["status"]:
            r["status"] = "Closed" if r["closed"] else "Open"
        if r["status"] == "Closed" and not r["closed"]:
            warnings.append(dict(sheet=sheet, row=row, msg="Status is Closed but ActualClosureDate is empty: treated as closed without a date"))
        if r["status"] == "Open" and r["closed"]:
            r["status"] = "Closed"
        if not r["step"]:
            r["step"] = "D8" if r["status"] == "Closed" else "D1"
    return None


KEY_FNS = dict(suppliers=lambda r: r["code"], rec=lambda r: "|".join(str(r[k]) for k in ("date", "supplier", "part", "lot")),
               **{"def": lambda r: "|".join(str(r[k]) for k in ("date", "supplier", "part", "lot", "type", "ddesc", "eightd"))},
               cases=lambda r: r["no"], audits=lambda r: "|".join(str(r[k]) for k in ("date", "supplier", "type")))


def empty_data():
    return dict(suppliers=[], rec=[], **{"def": []}, cases=[], audits=[], ce=[], notes={}, meta=dict(sample=False))


def import_workbook(rows_by_sheet, existing=None, mode="replace", today=None):
    errors, warnings, parsed = [], [], {}
    for sn, spec in SCHEMA.items():
        if sn not in rows_by_sheet:
            continue
        o, e, w = parse_rows(rows_by_sheet[sn], spec, sn)
        parsed[spec["key"]] = o
        errors += e
        warnings += w
    base = copy.deepcopy(existing) if mode == "merge" and existing else empty_data()
    base["meta"] = dict(sample=False)
    if mode == "merge" and existing and existing.get("meta", {}).get("sample"):
        base = empty_data()
        base["notes"] = existing.get("notes", {})
    for k, rows in parsed.items():
        kf = KEY_FNS[k]
        idx = {kf(r): i for i, r in enumerate(base[k])}
        for r in rows:
            key = kf(r)
            if key in idx:
                base[k][idx[key]] = r
            else:
                idx[key] = len(base[k])
                base[k].append(r)
    codes = {s["code"] for s in base["suppliers"]}
    auto = []
    for k in ("rec", "def", "cases", "audits"):
        keep = []
        for r in base[k]:
            if r["supplier"] not in codes:
                if "Suppliers" in rows_by_sheet or (mode == "merge" and existing and existing["suppliers"]):
                    errors.append(dict(sheet=KEYS[k], row=0, msg=f'Unknown SupplierCode "{r["supplier"]}" (not in Suppliers sheet). Record skipped.'))
                    continue
                if r["supplier"] not in auto:
                    auto.append(r["supplier"])
            keep.append(r)
        base[k] = keep
    for c in auto:
        base["suppliers"].append(dict(code=c, name=c, category="", commodity="", status="Approved", sqe="", country=""))
        codes.add(c)
    if auto:
        warnings.append(dict(sheet="Suppliers", row=0, msg=f"{len(auto)} supplier code(s) were auto-created without details (no Suppliers sheet): " + ", ".join(auto[:8]) + ("..." if len(auto) > 8 else "")))
    counts = {k: len(v) for k, v in parsed.items()}
    if "CE" in rows_by_sheet:  # the CE list is a snapshot: a new file replaces it, also when merging
        base["ce"] = rows_by_sheet["CE"]
        counts["ce"] = len(base["ce"])
    return dict(data=base, errors=errors, warnings=warnings, counts=counts)


# ------------------------------------------------------------------ sample data (always flagged as SAMPLE by the UI)
def make_sample(today):
    seed = [20260 + 7]

    def rnd():
        seed[0] = (seed[0] * 9301 + 49297) % 233280
        return seed[0] / 233280

    ri = lambda n: math.floor(rnd() * n)
    pick = lambda a: a[ri(len(a))]
    sqes = ["Nguyen An", "Tran Binh", "Le Chi", "Pham Dung"]
    raw = [["S001", "ABC Plastics", "Strategic", "Plastic", "Approved", 0, 0.9, 0], ["S002", "Sunrise Poly", "Standard", "Plastic", "Approved", 1, 0.6, 0],
           ["S003", "Kaito Resin", "Critical", "Plastic", "Conditional", 2, 1.8, 0.06], ["S004", "JIN JUE", "Strategic", "Metal", "Approved", 0, 1.0, 0],
           ["S005", "DEF Metal", "Critical", "Metal", "Probation", 3, 2.6, 0.09], ["S006", "Jiangxi Advice", "Standard", "Metal", "Approved", 1, 1.3, 0.03],
           ["S007", "Volt Tech", "Critical", "Electronic", "Approved", 2, 0.5, 0], ["S008", "Nano Circuit", "Strategic", "Electronic", "Conditional", 3, 1.5, 0.05],
           ["S009", "Pack Pro", "Standard", "Packaging", "Approved", 0, 0.7, 0], ["S010", "Green Carton", "Standard", "Packaging", "New", 1, 1.1, 0.02]]
    sup = []
    for s in raw:
        sup.append(dict(code=s[0], name=s[1], category=s[2], commodity=s[3], status=s[4], sqe=sqes[s[5]], country=pick(["Vietnam", "China", "Taiwan", "Thailand"]), _b=s[6], _g=s[7]))
    parts_by = dict(Plastic=[["Housing", "Enclosure"], ["Bracket", "Enclosure"], ["Cover", "Enclosure"]], Metal=[["Shaft", "Mechanism"], ["Plate", "Mechanism"], ["Screw", "Mechanism"]],
                    Electronic=[["PCBA", "Electronics"], ["Connector", "Electronics"], ["Sensor", "Electronics"]], Packaging=[["Carton", "Packaging"], ["Foam Insert", "Packaging"]])
    types_by = dict(Plastic=["Dim NG", "Scratch", "Short shot", "Flash"], Metal=["Dim NG", "Burr", "Rust", "Thread defect"], Electronic=["Solder defect", "Missing part", "Function fail", "Dim NG"], Packaging=["Print defect", "Damage", "Dim NG"])
    procs = ["Molding", "Machining", "Assembly", "Plating", "Printing", "SMT"]
    locs = ["Incoming", "Incoming", "Incoming", "Line", "Line", "OQC", "Customer"]
    data = empty_data()
    data["meta"] = dict(sample=True)
    start = add_days(today, -430)
    for si, s in enumerate(sup):
        parts = []
        for pi, p in enumerate(parts_by[s["commodity"]]):
            parts.append(dict(no=f"P{si + 1}0{pi + 1}", desc=s["name"].split(" ")[0] + " " + p[0], cat=p[1], rev="R0" + str(1 + ri(3))))
        data["suppliers"].append(dict(code=s["code"], name=s["name"], category=s["category"], commodity=s["commodity"], status=s["status"], sqe=s["sqe"], country=s["country"]))
        d, lot_no = start, 1
        while d <= today:
            n = 1 + ri(2)
            for _ in range(n):
                p = pick(parts)
                plant = pick(["Plant 1", "Plant 2"])
                rec_qty = (5 + ri(40)) * 500
                t = diff_days(d, start) / 430
                ppm_base = 260 * s["_b"] * (1 + s["_g"] * 14 * t * t) * (0.4 + rnd() * 1.4)
                def_qty = jsround(rec_qty * ppm_base / 1e6 + (ri(4) if rnd() < 0.12 else 0))
                insp_qty = min(rec_qty, max(200, jsround(rec_qty * (0.15 + rnd() * 0.5))))
                iqc_def = min(insp_qty, jsround(def_qty * 0.55 + (1 if rnd() < 0.1 else 0)))
                p_rej = min(0.3, 0.004 + s["_b"] * 0.01 + s["_g"] * 0.6 * t)
                p_aod = 0.015 + s["_b"] * 0.01
                u = rnd()
                result = "Rejected" if u < p_rej else ("AOD" if u < p_rej + p_aod else "Accepted")
                if result != "Accepted" and iqc_def < 1:
                    iqc_def = 1
                lot = f"{s['code']}-{d[2:4]}{d[5:7]}-{p2(lot_no)}"
                lot_no += 1
                data["rec"].append(dict(date=d, supplier=s["code"], part=p["no"], rev=p["rev"], desc=p["desc"], prodCat=p["cat"], plant=plant, lot=lot, recQty=rec_qty, inspQty=insp_qty, iqcDef=iqc_def, result=result))
                if def_qty > 0:
                    left = def_qty
                    types = types_by[s["commodity"]]
                    main = pick(types)
                    while left > 0:
                        q = min(left, 1 + ri(max(1, math.ceil(def_qty / 2))))
                        left -= q
                        ty = main if rnd() < 0.6 else pick(types)
                        loc = pick(locs)
                        dd = add_days(d, ri(5))
                        data["def"].append(dict(date=d if dd > today else dd, supplier=s["code"], part=p["no"], rev=p["rev"], desc=p["desc"], lot=lot, type=ty, ddesc=f"{ty} found on {p['desc']}", defQty=q,
                                                inspQty=insp_qty if loc == "Incoming" else jsround(insp_qty * (1 + rnd())), severity="Critical" if rnd() < 0.004 else ("Major" if rnd() < 0.35 else "Minor"),
                                                process=pick(procs), location=loc, sqe=s["sqe"], eightd="", plant=plant))
            d = add_days(d, 3 + ri(5))
        na = 1 + ri(3)
        for _ in range(na):
            sc = max(40, min(98, jsround(92 - s["_b"] * 8 - s["_g"] * 90 + (rnd() * 14 - 7))))
            ad = add_days(today, -ri(380))
            data["audits"].append(dict(date=ad, supplier=s["code"], type=pick(["Process audit", "System audit", "Product audit"]), score=sc, result="", majorNC=(1 + ri(3)) if sc < 75 else 0, minorNC=ri(5), next=add_days(ad, 365 - ri(60)), auditor=pick(sqes)))
    cn = 1
    for d in [x for x in data["def"] if x["severity"] != "Minor"]:
        if rnd() > 0.028:
            continue
        issue = d["date"]
        age0 = diff_days(today, issue)
        status = "Open" if rnd() < (0.75 if age0 < 45 else 0.25 if age0 < 90 else 0.04) else "Closed"
        due = add_days(issue, 14 + ri(21))
        closed, step = "", "D" + str(1 + ri(8))
        if status == "Closed":
            closed = add_days(due, -ri(10) if rnd() < 0.78 else 1 + ri(15))
            if closed > today:
                closed = today
            step = "D8"
        age = diff_days(today, issue)
        has_rc = status == "Closed" or (age > 10 and rnd() < 0.8)
        has_ca = status == "Closed" or (age > 20 and rnd() < 0.7)
        no = f"8D-{issue[2:4]}-{cn:03d}"
        cn += 1
        d["eightd"] = no
        ctype = pick(["8D", "8D", "8D", "SCAR", "CAPA"])
        verified = pick(["Yes", "Yes", "Pending", "No"]) if status == "Closed" else "Pending"
        data["cases"].append(dict(no=no, type=ctype, supplier=d["supplier"], part=d["part"], problem=f"{d['ddesc']} (lot {d['lot']})", defType=d["type"], issue=issue, due=due, closed=closed,
                                  step="D6" if (status == "Open" and step == "D8") else step, rootCause="Supplier reported: process parameter drift (to be verified)" if has_rc else "",
                                  corrective="Supplier reported: adjusted control plan and added 100% check" if has_ca else "", verified=verified, repeat="", sqe=d["sqe"], pic="PIC " + d["supplier"], status=status))
    for d in data["def"]:
        if d["severity"] != "Minor":
            d["shortTerm"] = "Supplier stock:\n- On the way: 3300 pcs\n- TTI stock: 14757 pcs\nDemand:\nTTI Capa: 720 pcs/shift\nSuspect lot sorted 100% at supplier; reworked parts delivered with containment label"
            d["lesson"] = "Add this check to the supplier control plan"
            d["improve"] = "Under investigation"
            d["rootCause"] = "Under investigation"
    return data


# ------------------------------------------------------------------ filters
DEF_FILTER = dict(range="year", from_="", to="", name=(), code="", part=(), plant=(), commodity=(), sqe=())  # tuples: any of the values, empty = all


def resolve_range(f, today=None):
    today = today or today_iso()
    d = _d(today)
    r = f.get("range", "year")
    if r == "today":
        return dict(from_=today, to=today)
    if r == "week":
        return dict(from_=add_days(today, -d.weekday()), to=today)
    if r == "month":
        return dict(from_=month_start(today), to=today)
    if r == "lastMonth":
        s = add_months_start(today, -1)
        return dict(from_=s, to=month_end(s))
    if r == "quarter":
        q = (d.month - 1) // 3
        return dict(from_=f"{d.year}-{p2(q * 3 + 1)}-01", to=today)
    if r == "custom":
        a, b = f.get("from_") or today, f.get("to") or today
        if a > b:
            a, b = b, a
        return dict(from_=a, to=b)
    return dict(from_=f"{d.year}-01-01", to=today)


def name_key(s):
    """Supplier name without punctuation and without the " [code]" suffix of a duplicate name."""
    return re.sub(r"[\W_]+", "", re.sub(r"\[\d+\]$", "", s).lower())


def from_ce_list(Fx, dim):
    """True when this Pareto counts the lines of the CE sheet instead of the defect records."""
    return dim == "part" and bool(Fx.data.get("ce"))


def _picked(f, k, v):
    return not f.get(k) or v in f[k]


def _supplier_match(s, f):
    return (not f.get("code") or s["code"] == f["code"]) and all(_picked(f, k, s[k]) for k in ("name", "commodity"))


def sqe_of(r, sup_map):
    return r.get("sqe") or sup_map.get(r["supplier"], {}).get("sqe", "")


def responsible_sqes(data, code):
    """SQEs named on the cases of a supplier, most cases first: 'An (12), Binh (3)'."""
    n = Counter(c["sqe"] for c in data["cases"] if c["supplier"] == code and c["sqe"]).most_common()
    return ", ".join(f"{k} ({v})" for k, v in n[:3]) + (f" and {len(n) - 3} more" if len(n) > 3 else "")


def apply_filters(data, f, S, today=None):
    today = today or today_iso()
    rng = resolve_range(f, today)
    pi = {}
    for r in data["rec"]:
        pi[r["part"]] = dict(desc=r["desc"], prodCat=r["prodCat"])
    sup_map = {s["code"]: s for s in data["suppliers"]}
    sqe_ok = lambda r: _picked(f, "sqe", sqe_of(r, sup_map))  # audits and receiving have no SQE of their own
    with_sqe = {r["supplier"] for r in data["def"] + data["cases"] if sqe_ok(r)}
    suppliers = [s for s in data["suppliers"] if _supplier_match(s, f) and (_picked(f, "sqe", s["sqe"]) or s["code"] in with_sqe)]
    codes = {s["code"] for s in suppliers}
    in_r = lambda d: rng["from_"] <= d <= rng["to"]
    part_ok = lambda p: _picked(f, "part", p)
    plant_ok = lambda r: _picked(f, "plant", r.get("plant"))
    rec = [r for r in data["rec"] if in_r(r["date"]) and r["supplier"] in codes and part_ok(r["part"]) and plant_ok(r) and (sqe_ok(r) if r.get("lots") is None else r["supplier"] in with_sqe or sqe_ok(r))]
    de = [r for r in data["def"] if in_r(r["date"]) and r["supplier"] in codes and part_ok(r["part"]) and plant_ok(r) and sqe_ok(r)]
    cases = [c for c in data["cases"] if c["supplier"] in codes and sqe_ok(c) and part_ok(c["part"]) and
             c["issue"] <= rng["to"] and
             (c["issue"] >= rng["from_"] or c["status"] == "Open" or (c["closed"] and c["closed"] >= rng["from_"]))]
    audits = [a for a in data["audits"] if a["supplier"] in codes and a["date"] <= rng["to"] and sqe_ok(a)]
    # CE lines name far more vendors than the supplier list: they are narrowed by supplier only when a supplier filter is on
    by_sup = any(f.get(k) for k in ("code", "name", "commodity", "sqe"))
    names = {name_key(s["name"]) for s in suppliers}
    ce = [r for r in data.get("ce", []) if in_r(r["date"]) and part_ok(r["part"]) and plant_ok(r) and (not by_sup or r["supplier"] in codes or name_key(r["name"]) in names)]
    return SimpleNamespace(range=rng, today=today, f=f, data=data, S=S, suppliers=suppliers, codes=codes, sup_map=sup_map, rec=rec, **{"def": de}, cases=cases, audits=audits, ce=ce, pi=pi)


def _distinct(arr, fn):
    return sorted({fn(x) for x in arr if fn(x) not in ("", None)}, key=str)


def filter_options(data):
    rd = data["rec"] + data["def"]
    return dict(name=_distinct(data["suppliers"], lambda s: s["name"]),
                part=_distinct(rd, lambda r: "" if r.get("lots") is not None else r["part"]), plant=_distinct(rd + data.get("ce", []), lambda r: r.get("plant", "")),
                commodity=_distinct(data["suppliers"], lambda s: s["commodity"]), sqe=_distinct(data["suppliers"] + data["def"] + data["cases"], lambda r: r["sqe"]))


# ------------------------------------------------------------------ case logic
def case_repeat_set(cases, S):
    g, rep = {}, set()
    for c in sorted(cases, key=lambda x: x["issue"]):
        g.setdefault("|".join([c["supplier"], c["part"], norm_key(c["defType"])]), []).append(c)
    for lst in g.values():
        for i, c in enumerate(lst):
            if c["repeat"] == "Yes":
                rep.add(c["no"])
            elif c["repeat"] != "No" and c["defType"] and i > 0 and diff_days(c["issue"], lst[i - 1]["issue"]) <= S["repeatDays"]:
                rep.add(c["no"])
    return rep


def case_state(c, today, S):
    if c["status"] == "Cancelled":
        return dict(state="cancelled", label="Cancelled", color="gray")
    if c["status"] == "Closed":
        late = c["closed"] and c["due"] and c["closed"] > c["due"]
        if late:
            return dict(state="closed-late", label="Closed late", color="gray", lateDays=diff_days(c["closed"], c["due"]))
        return dict(state="closed-ontime", label="Closed on time", color="green")
    if c.get("replied"):  # answered but not closed: the SCAR form no longer counts it as overdue
        return dict(state="replied", label="Replied, not closed", color="gray")
    if c["due"]:
        dd = diff_days(c["due"], today)
        if dd < 0:
            return dict(state="overdue", label="Overdue", color="red", overdueDays=-dd)
        if dd <= S["dueSoonDays"]:
            return dict(state="duesoon", label="Due soon", color="amber", daysToDue=dd)
    return dict(state="pending", label="Pending", color="gray")


def _step_no(s):
    return int(s[1:]) if s else 0


def case_flags(c, today, S, rep):
    is_open = c["status"] == "Open"
    age = diff_days(today, c["issue"])
    sn = _step_no(c["step"])
    fl = []
    if is_open and not c["rootCause"] and (sn >= 4 or age > S["rcDays"]):
        fl.append("No root cause")
    if is_open and not c["corrective"] and (sn >= 5 or age > S["caDays"]):
        fl.append("No corrective action")
    if c["status"] == "Closed" and c["no"] in rep:
        fl.append("Closed but repeat defect")
    if c["corrective"] and c["verified"] != "Yes" and (c["status"] == "Closed" or sn >= 6):
        fl.append("Effectiveness not verified")
    return fl


def case_stats(Fx):
    S, today = Fx.S, Fx.today
    rep = case_repeat_set(Fx.data["cases"], S)
    rows = []
    for c in Fx.cases:
        if c["status"] == "Cancelled":
            continue
        st = case_state(c, today, S)
        rows.append({**c, "st": st, "flags": case_flags(c, today, S, rep), "repeatFlag": c["no"] in rep, "overdueDays": st.get("overdueDays", 0), "closureDays": diff_days(c["closed"], c["issue"]) if c["closed"] else None})
    closed = [c for c in rows if c["status"] == "Closed"]
    open_ = [c for c in rows if c["status"] == "Open"]
    with_due = [c for c in closed if c["due"]]
    step_counts = {f"D{i}": 0 for i in range(1, 9)}
    for c in open_:
        step_counts[c["step"]] = step_counts.get(c["step"], 0) + 1
    cl_days = [c["closureDays"] for c in closed if c["closureDays"] is not None]
    return dict(rows=rows, total=len(rows), open=len(open_), closed=len(closed), overdue=sum(1 for c in open_ if c["st"]["state"] == "overdue"), dueSoon=sum(1 for c in open_ if c["st"]["state"] == "duesoon"),
                onTimeRate=(sum(1 for c in with_due if c["st"]["state"] == "closed-ontime") / len(with_due) * 100) if with_due else None, onTimeN=len(with_due),
                avgClosure=(sum(c["closureDays"] or 0 for c in closed) / len(closed)) if closed else None, repeat=sum(1 for c in rows if c["repeatFlag"]), stepCounts=step_counts, repSet=rep)


# ------------------------------------------------------------------ metrics
def lot_metrics(rec):
    insp = _sum(rec, lambda r: r["inspQty"])
    rq = _sum(rec, lambda r: r["recQty"])
    iqc = _sum(rec, lambda r: r["iqcDef"])
    lots = int(_sum(rec, lambda r: 1 if r.get("lots") is None else r["lots"]))
    rej = int(_sum(rec, lambda r: (r["result"] == "Rejected") if r.get("lots") is None else (r.get("rejLots") or 0)))
    aod = sum(1 for r in rec if r["result"] == "AOD")
    totals_only = bool(rec) and all(r.get("lots") is not None for r in rec)  # such totals say nothing about AOD
    return dict(recQty=rq, inspQty=insp, iqcDef=iqc, lots=lots, rej=rej, aod=aod, acc=lots - rej - aod, defRate=(iqc / insp * 100) if insp > 0 else None,
                lotRej=(rej / lots * 100) if lots else None, aodRate=(aod / lots * 100) if lots and not totals_only else None)


def from_ce(data):
    """True when DPPM comes from the CE quantity of the receiving data, not from the defect records."""
    return any(r.get("ceQty") is not None for r in data["rec"])


def defect_qty(data, rec, defs):
    """Numerator of DPPM."""
    if from_ce(data):
        return int(_sum(rec, lambda r: r.get("ceQty") or 0))
    return _sum(defs, lambda x: x["defQty"])


def ppm_of(def_qty, rec_qty):
    return def_qty / rec_qty * 1e6 if rec_qty > 0 else None


def comp(x, t):
    if x is None:
        return None
    if x <= t:
        return 100
    return max(0, 100 * (1 - (x - t) / (3 * t)))


def band_grade(ppm, S):
    if ppm is None:
        return "-"
    return "A" if ppm <= S["bandA"] else "B" if ppm <= S["bandB"] else "C" if ppm <= S["bandC"] else "D"


def overall_grade(score, S):
    if score is None:
        return "N/A"
    return "A" if score >= S["gradeA"] else "B" if score >= S["gradeB"] else "C" if score >= S["gradeC"] else "D"


def latest_audit(audits, code):
    b = None
    for a in audits:
        if a["supplier"] == code and (b is None or a["date"] > b["date"]):
            b = a
    return b


def audit_result(a, S):
    return a["result"] or ("Pass" if a["score"] >= S["auditPass"] else "Conditional" if a["score"] >= S["auditCond"] else "Fail")


def trend_worse(Fx, code):
    S, to, f, d = Fx.S, Fx.range["to"], Fx.f, Fx.data

    def mk(a, b):
        ok = lambda r: r["supplier"] == code and a <= r["date"] <= b and _picked(f, "part", r["part"]) and _picked(f, "plant", r.get("plant"))
        rr = [x for x in d["rec"] if ok(x)]
        return ppm_of(defect_qty(d, rr, [x for x in d["def"] if ok(x)]), _sum(rr, lambda x: x["recQty"]))

    cur = mk(add_days(to, -89), to)
    prev = mk(add_days(to, -179), add_days(to, -90))
    if cur is None or prev is None:
        return dict(worse=False, cur=cur, prev=prev)
    return dict(worse=cur >= S["ppmTarget"] and cur > prev * (1 + S["trendPct"] / 100), cur=cur, prev=prev)


def supplier_rows(Fx):
    S, out = Fx.S, []
    cs = case_stats(Fx)
    for s in Fx.suppliers:
        rec = [r for r in Fx.rec if r["supplier"] == s["code"]]
        de = [r for r in getattr(Fx, "def") if r["supplier"] == s["code"]]
        lm = lot_metrics(rec)
        def_qty = defect_qty(Fx.data, rec, de)
        ppm = ppm_of(def_qty, lm["recQty"])
        cases = [c for c in cs["rows"] if c["supplier"] == s["code"]]
        closed = [c for c in cases if c["status"] == "Closed" and c["due"]]
        on_time = (sum(1 for c in closed if c["st"]["state"] == "closed-ontime") / len(closed) * 100) if closed else None
        open_ = [c for c in cases if c["status"] == "Open"]
        overdue = [c for c in open_ if c["st"]["state"] == "overdue"]
        au = latest_audit(Fx.audits, s["code"])
        au_res = audit_result(au, S) if au else None
        crit = sum(1 for x in de if x["severity"] == "Critical")
        has_data = lm["lots"] > 0 or def_qty > 0 or len(cases) > 0
        comps = dict(ppm=comp(ppm, S["ppmTarget"]), lot=comp(lm["lotRej"], S["lotRejTarget"]), d8=on_time, audit=au["score"] if au else None)
        W = dict(ppm=S["wPpm"], lot=S["wLot"], d8=S["w8d"], audit=S["wAudit"])
        ws = tot = 0
        for k, v in comps.items():
            if v is not None and W[k] > 0:
                ws += W[k]
                tot += W[k] * v
        score = tot / ws if ws > 0 and has_data else None
        tw = trend_worse(Fx, s["code"])
        reasons = []
        risk = "Low" if has_data else "N/A"
        if has_data:
            hi, md = [], []
            if ppm is not None and ppm > 2 * S["ppmTarget"]:
                hi.append(f"PPM {jsround(ppm)} is above 2x target")
            elif ppm is not None and ppm > S["ppmTarget"]:
                md.append(f"PPM {jsround(ppm)} is above target")
            if lm["lotRej"] is not None and lm["lotRej"] > 2 * S["lotRejTarget"]:
                hi.append(f"Lot rejection {lm['lotRej']:.1f}% is above 2x target")
            elif lm["lotRej"] is not None and lm["lotRej"] > S["lotRejTarget"]:
                md.append(f"Lot rejection {lm['lotRej']:.1f}% is above target")
            if overdue:
                hi.append(f"{len(overdue)} overdue 8D/SCAR")
            if au_res == "Fail":
                hi.append(f"Last audit failed ({au['score']})")
            elif au_res == "Conditional":
                md.append(f"Last audit conditional ({au['score']})")
            if s["status"] in ("Probation", "Disqualified"):
                hi.append("Supplier status: " + s["status"])
            elif s["status"] == "Conditional":
                md.append("Supplier status: Conditional")
            if crit >= 2:
                hi.append(f"{crit} critical defect records")
            elif crit == 1:
                md.append("1 critical defect record")
            if tw["worse"]:
                md.append(f"PPM worsening (last 90 days {jsround(tw['cur'])} vs prior {jsround(tw['prev'])})")
            if any(c["repeatFlag"] for c in cases):
                md.append("Repeat defect case(s)")
            if any(c["st"]["state"] == "duesoon" for c in open_):
                md.append("8D due soon")
            if score is not None and score < S["gradeC"]:
                hi.append("Scorecard grade D")
            risk = "High" if hi else "Medium" if md else "Low"
            reasons += hi + md
        small = has_data and lm["lots"] < S["minLots"]
        if small:
            reasons.append(f"Small sample: only {lm['lots']} lot(s) in period (conclusions are indicative)")
        out.append(dict(small=small, s=s, code=s["code"], name=s["name"], commodity=s["commodity"], sqe=s["sqe"], status=s["status"], category=s["category"], lm=lm, defQty=def_qty, ppm=ppm, comps=comps,
                        score=score, grade=overall_grade(score, S), band=band_grade(ppm, S), cases=cases, open=len(open_), overdue=len(overdue), onTime=on_time, au=au, auRes=au_res, crit=crit,
                        risk=risk, reasons=reasons, trend=tw, hasData=has_data))
    return out


# ------------------------------------------------------------------ series / pareto
def buckets(rng):
    span = diff_days(rng["to"], rng["from_"]) + 1
    out = []
    if span <= 31:
        for i in range(span):
            d = add_days(rng["from_"], i)
            out.append(dict(key=d, label=d[5:], from_=d, to=d))
    elif span <= 120:
        s = add_days(rng["from_"], -_d(rng["from_"]).weekday())
        while s <= rng["to"]:
            e = add_days(s, 6)
            a, b = max(s, rng["from_"]), min(e, rng["to"])
            out.append(dict(key=s, label=a[5:], from_=a, to=b))
            s = add_days(s, 7)
    else:
        s = month_start(rng["from_"])
        while s <= rng["to"]:
            e = month_end(s)
            out.append(dict(key=s[:7], label=s[:7], from_=max(s, rng["from_"]), to=min(e, rng["to"])))
            s = add_months_start(s, 1)
    return out


def series(Fx, rec=None, de=None):
    rec = Fx.rec if rec is None else rec
    de = getattr(Fx, "def") if de is None else de
    res = []
    for b in buckets(Fx.range):
        rr = [r for r in rec if b["from_"] <= r["date"] <= b["to"]]
        dd = [r for r in de if b["from_"] <= r["date"] <= b["to"]]
        lm = lot_metrics(rr)
        dq = defect_qty(Fx.data, rr, dd)
        res.append({**b, **lm, "defQty": dq, "ppm": ppm_of(dq, lm["recQty"])})
    return res


DIMS = dict(type=("Defect Type", lambda r, Fx: r["type"] or "(blank)"), supplier=("Supplier", lambda r, Fx: Fx.sup_map[r["supplier"]]["name"] if r["supplier"] in Fx.sup_map else r["supplier"]),
            part=("Part Number", lambda r, Fx: r["part"] or "(blank)"), process=("Process", lambda r, Fx: r["process"] or "(blank)"), location=("Defect Location", lambda r, Fx: r["location"] or "(blank)"))


def pareto(Fx, dim, defs=None):
    if defs is None:
        defs = Fx.ce if from_ce_list(Fx, dim) else getattr(Fx, "def")
    g = {}
    for r in defs:
        k = DIMS[dim][1](r, Fx)
        g[k] = g.get(k, 0) + r["defQty"]
    total = sum(g.values())
    rows = sorted([dict(label=k, qty=v) for k, v in g.items()], key=lambda r: -r["qty"])
    c = 0
    for r in rows:
        r["pct"] = r["qty"] / total * 100 if total else 0
        c += r["qty"]
        r["cum"] = c / total * 100 if total else 0
    top5 = rows[:5]
    n80 = next((i + 1 for i, r in enumerate(rows) if r["cum"] >= 80), 0)
    return dict(rows=rows, total=total, top5=top5, top5Share=sum(r["pct"] for r in top5), n80=n80 or len(rows), dim=dim)


# ------------------------------------------------------------------ alerts
def _monthly_over(Fx, code, n):
    S, d, f = Fx.S, Fx.data, Fx.f
    count, end = 0, Fx.range["to"]
    for i in range(n + 3):
        a = add_months_start(end, -i)
        b = end if i == 0 else month_end(a)
        frm = month_start(end) if i == 0 else a
        ok = lambda r: r["supplier"] == code and frm <= r["date"] <= b and _picked(f, "part", r["part"]) and _picked(f, "plant", r.get("plant"))
        rr = [x for x in d["rec"] if ok(x)]
        p = ppm_of(defect_qty(d, rr, [x for x in d["def"] if ok(x)]), _sum(rr, lambda x: x["recQty"]))
        if p is not None and p > S["ppmTarget"]:
            count += 1
        elif p is not None:
            break
        elif i == 0:
            continue
        else:
            break
    return count


def alerts(Fx, rows=None, cs=None):
    rows = rows if rows is not None else supplier_rows(Fx)
    cs = cs if cs is not None else case_stats(Fx)
    S, out = Fx.S, []

    def R(sev, cat, text, **extra):
        out.append(dict(sev=sev, cat=cat, text=text, **extra))

    tot = lot_metrics(Fx.rec)
    all_ppm = ppm_of(defect_qty(Fx.data, Fx.rec, getattr(Fx, "def")), tot["recQty"])
    if all_ppm is not None and all_ppm > S["ppmTarget"]:
        R("red" if all_ppm > 2 * S["ppmTarget"] else "amber", "KPI", f"Overall PPM {jsround(all_ppm)} is above target {S['ppmTarget']}", page="perf")
    if tot["lotRej"] is not None and tot["lotRej"] > S["lotRejTarget"]:
        R("red" if tot["lotRej"] > 2 * S["lotRejTarget"] else "amber", "KPI", f"Lot rejection rate {tot['lotRej']:.1f}% is above target {S['lotRejTarget']}%", page="issues")
    if cs["onTimeRate"] is not None and cs["onTimeRate"] < S["onTimeTarget"]:
        R("amber", "KPI", f"8D on-time closure {cs['onTimeRate']:.0f}% is below target {S['onTimeTarget']}%", page="cases")
    for r in rows:
        if not r["hasData"]:
            continue
        if r["ppm"] is not None and r["ppm"] > S["ppmTarget"]:
            n = _monthly_over(Fx, r["code"], 6)
            R("red" if r["ppm"] > 2 * S["ppmTarget"] or n >= 3 else "amber", "Supplier PPM", f"{r['name']}: PPM {jsround(r['ppm'])} above target" + (f", above target for {n} consecutive months" if n >= 2 else ""), sup=r["code"], page="supplier")
        if r["trend"]["worse"]:
            R("amber", "Trend", f"{r['name']}: quality trend worsening (last 90 days PPM {jsround(r['trend']['cur'])} vs prior 90 days {jsround(r['trend']['prev'])})", sup=r["code"], page="supplier")
        if r["crit"]:
            R("red", "Critical defect", f"{r['name']}: {r['crit']} critical defect record(s) in period", sup=r["code"], page="issues")
        if r["auRes"] == "Fail":
            R("red", "Audit", f"{r['name']}: last audit failed (score {r['au']['score']})", sup=r["code"], page="supplier")
        elif r["auRes"] == "Conditional":
            R("amber", "Audit", f"{r['name']}: last audit conditional (score {r['au']['score']})", sup=r["code"], page="supplier")
        if r["au"] and r["au"]["next"] and r["au"]["next"] < Fx.today:
            R("amber", "Audit", f"{r['name']}: next audit was due {r['au']['next']}", sup=r["code"], page="supplier")
    for c in [c for c in cs["rows"] if c["status"] == "Open"]:
        nm = Fx.sup_map.get(c["supplier"], {}).get("name", c["supplier"])
        if c["st"]["state"] == "overdue":
            R("red", "8D overdue", f"{c['no']} ({nm}) is {c['st']['overdueDays']} days overdue at {c['step']}", sup=c["supplier"], page="cases", no=c["no"])
        elif c["st"]["state"] == "duesoon":
            R("amber", "8D due soon", f"{c['no']} ({nm}) is due in {c['st']['daysToDue']} day(s)", sup=c["supplier"], page="cases", no=c["no"])
    for c in cs["rows"]:
        for fl in c["flags"]:
            nm = Fx.sup_map.get(c["supplier"], {}).get("name", c["supplier"])
            R("red" if fl == "Closed but repeat defect" else "amber", fl, f"{c['no']} ({nm}): {fl.lower()}", sup=c["supplier"], page="cases", no=c["no"])
    out.sort(key=lambda a: 0 if a["sev"] == "red" else 1)
    return out


# ------------------------------------------------------------------ rule-based analysis (no AI service)
def target_for(risk, today):
    return add_days(today, 7 if risk == "High" else 14 if risk == "Medium" else 30)


def hypothesis_for(Fx, code, defs):
    d = [x for x in defs if x["supplier"] == code]
    total = _sum(d, lambda x: x["defQty"])
    if total < 5:
        return dict(text="Insufficient evidence in the data (fewer than 5 defects in period). No root cause is inferred.", evidence=False)

    def top_by(fn):
        g = {}
        for x in d:
            k = fn(x)
            g[k] = g.get(k, 0) + x["defQty"]
        if not g:
            return None
        k, v = sorted(g.items(), key=lambda kv: -kv[1])[0]
        return dict(k=k, share=v / total)

    lot = top_by(lambda x: x["lot"] or "(no lot)")
    part = top_by(lambda x: x["part"])
    typ = top_by(lambda x: x["type"])
    proc = top_by(lambda x: x["process"] or "(blank)")
    if lot and lot["k"] != "(no lot)" and lot["share"] >= 0.6:
        return dict(text=f"Hypothesis (not confirmed): a lot-specific deviation, because {jsround(lot['share'] * 100)}% of defect quantity comes from lot {lot['k']}. Verify with supplier lot traceability.", evidence=True)
    if part and part["share"] >= 0.7:
        return dict(text=f"Hypothesis (not confirmed): a part-specific issue with {part['k']} ({jsround(part['share'] * 100)}% of defect quantity). Verify against drawing, tooling and process for this part.", evidence=True)
    if typ and typ["share"] >= 0.7 and proc and proc["share"] >= 0.5:
        return dict(text=f"Hypothesis (not confirmed): {typ['k']} concentrated in process \"{proc['k']}\" ({jsround(typ['share'] * 100)}% of defects are this type). Verify with process audit.", evidence=True)
    return dict(text="Insufficient evidence: defects are spread across lots, parts and defect types. No root cause is inferred; request supplier root-cause analysis.", evidence=False)


def insights(Fx):
    S, today = Fx.S, Fx.today
    rows = supplier_rows(Fx)
    cs = case_stats(Fx)
    al = alerts(Fx, rows, cs)
    wd = [r for r in rows if r["hasData"]]
    out = []
    defs = getattr(Fx, "def")
    owner = lambda r: (r and r["sqe"]) or "Unassigned"

    def I(**o):
        out.append({**dict(hypothesis="Not applicable.", evidence=False), **o})

    def no_data(q):
        I(q=q, finding="No data in the selected period and filters.", support=[], risk="N/A", action="Import data or widen the filters.", owner="-", target="-")

    fmt_ppm = lambda v: "n/a" if v is None else str(jsround(v))
    scored = sorted([r for r in wd if r["score"] is not None], key=lambda r: r["score"])
    q1 = "1. Which supplier has the worst quality in the period?"
    if not scored:
        no_data(q1)
    else:
        w = scored[0]
        h = hypothesis_for(Fx, w["code"], defs)
        I(q=q1, finding=f"{w['name']} has the lowest scorecard score ({jsround(w['score'])}, grade {w['grade']}).",
          support=[f"PPM {fmt_ppm(w['ppm'])} (target {S['ppmTarget']})", "Lot rejection " + ("n/a" if w["lm"]["lotRej"] is None else f"{w['lm']['lotRej']:.1f}%"), "8D on-time " + ("n/a" if w["onTime"] is None else f"{w['onTime']:.0f}%"), "Latest audit " + (str(w["au"]["score"]) if w["au"] else "n/a")],
          risk=w["risk"], hypothesis=h["text"], evidence=h["evidence"], action=f"Hold a quality review with {w['name']} and agree a recovery plan covering the lowest scorecard components.", owner=owner(w), target=target_for(w["risk"], today))
    by_ppm = sorted([r for r in wd if r["ppm"] is not None and r["lm"]["recQty"] > 0], key=lambda r: -r["ppm"])
    q2 = "2. Which supplier has the highest PPM?"
    if not by_ppm:
        no_data(q2)
    else:
        w = by_ppm[0]
        h = hypothesis_for(Fx, w["code"], defs)
        rk = "High" if w["ppm"] > 2 * S["ppmTarget"] else "Medium" if w["ppm"] > S["ppmTarget"] else "Low"
        I(q=q2, finding=f"{w['name']} has the highest PPM: {jsround(w['ppm'])}" + (f" ({w['ppm'] / S['ppmTarget']:.1f}x target {S['ppmTarget']})" if w["ppm"] > S["ppmTarget"] else f" (within target {S['ppmTarget']})") + ".",
          support=[f"{w['defQty']} defect pcs on {w['lm']['recQty']:,} received pcs", "Next highest: " + (f"{by_ppm[1]['name']} {jsround(by_ppm[1]['ppm'])}" if len(by_ppm) > 1 else "none")], risk=rk, hypothesis=h["text"], evidence=h["evidence"],
          action=f"Request containment confirmation and a PPM improvement plan from {w['name']}." if w["ppm"] > S["ppmTarget"] else "No action needed beyond monitoring.", owner=owner(w), target=target_for(rk, today))
    pt = pareto(Fx, "type")
    q3 = "3. Which defect group has the largest share?"
    if not pt["rows"]:
        no_data(q3)
    else:
        t = pt["rows"][0]
        rk = "High" if t["pct"] >= 40 else "Medium" if t["pct"] >= 25 else "Low"
        I(q=q3, finding=f"Defect type \"{t['label']}\" is the largest: {t['qty']} pcs ({t['pct']:.1f}% of {pt['total']}).",
          support=[f"{r['label']}: {r['qty']} pcs, cumulative {r['cum']:.0f}%" for r in pt["top5"]] + [f"{pt['n80']} defect type(s) make up 80% of all defects"], risk=rk,
          action=f"Focus containment and corrective-action follow-up on \"{t['label']}\" across the suppliers that contribute most.", owner="SQE team lead", target=target_for("High" if t["pct"] >= 40 else "Medium", today))
    rep_by = {}
    for c in [c for c in cs["rows"] if c["repeatFlag"]]:
        rep_by.setdefault(c["supplier"], []).append(c)
    dm = {}
    for x in defs:
        dm.setdefault("|".join([x["supplier"], x["part"], x["type"]]), set()).add(x["date"][:7])
    rec_def = {}
    for k, st in dm.items():
        if len(st) >= 3:
            parts = k.split("|")
            rec_def.setdefault(parts[0], []).append(" / ".join(parts[1:]) + f" in {len(st)} months")
    rep_sup = list(dict.fromkeys(list(rep_by) + list(rec_def)))
    q4 = "4. Which suppliers have repeat defects?"
    if not rep_sup:
        I(q=q4, finding=f"No repeat defects detected in the period (rule: same supplier, part and defect type within {S['repeatDays']} days, or flagged Yes, or the same combination in 3 or more months).", support=[], risk="Low", action="Keep monitoring.", owner="-", target="-")
    else:
        nm = lambda c: Fx.sup_map.get(c, {}).get("name", c)
        sup_ = [nm(c) + ": " + (f"{len(rep_by[c])} repeat case(s) ({', '.join(x['no'] for x in rep_by[c])})" if c in rep_by else "") + (("; " if c in rep_by else "") + "; ".join(rec_def[c]) if c in rec_def else "") for c in rep_sup]
        I(q=q4, finding=f"{len(rep_sup)} supplier(s) have repeat defects: {', '.join(nm(c) for c in rep_sup)}.", support=sup_, risk="High",
          action="Reopen or escalate the earlier 8D for these suppliers and verify that the permanent corrective action was actually implemented.", owner=owner(next((r for r in rows if r["code"] == rep_sup[0]), None)), target=target_for("High", today))
    worse = [r for r in wd if r["trend"]["worse"]]
    q5 = "5. Which suppliers show a worsening quality trend?"
    if not worse:
        I(q=q5, finding=f"No supplier meets the worsening rule (last 90 days PPM at or above target and more than {S['trendPct']}% higher than the prior 90 days).", support=[], risk="Low", action="Keep monitoring.", owner="-", target="-")
    else:
        I(q=q5, finding=f"{len(worse)} supplier(s) are worsening: {', '.join(r['name'] for r in worse)}.", support=[f"{r['name']}: PPM {jsround(r['trend']['prev'])} to {jsround(r['trend']['cur'])} (last 90 days vs prior 90 days)" for r in worse], risk="Medium",
          action="Ask these suppliers for a trend explanation and check for process or material changes since the PPM started rising.", owner=owner(worse[0]), target=target_for("Medium", today))
    od = sorted([c for c in cs["rows"] if c["st"]["state"] == "overdue"], key=lambda c: -c["overdueDays"])
    q6 = "6. Which 8D cases are overdue and need priority?"
    if not od:
        I(q=q6, finding="No overdue 8D/SCAR/CAPA cases.", support=[f"{cs['dueSoon']} case(s) due within {S['dueSoonDays']} days"] if cs["dueSoon"] else [], risk="Low", action="Follow up cases that are due soon.", owner="-", target="-")
    else:
        rk = "High" if od[0]["overdueDays"] > 14 else "Medium"
        I(q=q6, finding=f"{len(od)} case(s) are overdue; oldest is {od[0]['no']} ({od[0]['overdueDays']} days).", support=[f"{c['no']} - {Fx.sup_map.get(c['supplier'], {}).get('name', c['supplier'])} - {c['overdueDays']} days overdue at {c['step']}" for c in od[:8]], risk=rk,
          action="Escalate to supplier management in order of days overdue and agree a new committed date for each.", owner=owner(next((r for r in rows if r["code"] == od[0]["supplier"]), None)), target=target_for(rk, today))
    last30 = add_days(today, -30)
    prod_risk = []
    for r in wd:
        rr = [x for x in Fx.data["rec"] if x["supplier"] == r["code"] and last30 <= x["date"] <= today]
        rej = sum(1 for x in rr if x["result"] != "Accepted")
        crit = sum(1 for x in defs if x["supplier"] == r["code"] and x["severity"] == "Critical" and x["date"] >= last30)
        reasons = []
        if rej >= 2:
            reasons.append(f"{rej} rejected/AOD lots in last 30 days")
        if crit:
            reasons.append(f"{crit} critical defect(s) in last 30 days")
        if r["overdue"]:
            reasons.append(f"{r['overdue']} overdue 8D")
        if r["ppm"] is not None and r["ppm"] > 2 * S["ppmTarget"]:
            reasons.append("PPM above 2x target")
        if len(reasons) >= 2:
            prod_risk.append((r, reasons))
    prod_risk.sort(key=lambda x: -len(x[1]))
    q7 = "7. Which suppliers may disrupt production?"
    if not prod_risk:
        I(q=q7, finding="No supplier shows two or more production-risk signals (rejected/AOD lots, critical defects, overdue 8D, PPM above 2x target).", support=[], risk="Low", action="Keep monitoring.", owner="-", target="-")
    else:
        I(q=q7, finding=f"{len(prod_risk)} supplier(s) show 2 or more production-risk signals: {', '.join(x[0]['name'] for x in prod_risk)}.", support=[f"{x[0]['name']}: {'; '.join(x[1])}" for x in prod_risk], risk="High",
          action="Check stock cover and alternative sources for these suppliers and confirm containment with Production Planning.", owner=owner(prod_risk[0][0]), target=target_for("High", today))
    red = [a for a in al if a["sev"] == "red"]
    I(q="8. What needs SQE action immediately?", finding=f"{len(red)} critical (red) alert(s) need action now." if red else "No red alerts at the current targets.", support=[a["text"] for a in red[:10]], risk="High" if red else "Low",
      action="Work the red alerts in order: overdue 8D, failed audits, critical defects, repeat defects." if red else "Review amber alerts at the next weekly meeting.", owner="Responsible SQE per supplier", target=target_for("High", today) if red else "-")

    def plan_key(r):
        return (0 if r["risk"] == "High" else 1, r["score"] if r["score"] is not None else 1e9)

    plan = sorted([r for r in wd if r["risk"] in ("High", "Medium")], key=plan_key)[:6]
    any_high = any(r["risk"] == "High" for r in plan)
    I(q="9. What should we do next month to improve quality?", finding=(f"Focus next month on {len(plan)} supplier(s): {', '.join(r['name'] for r in plan)}." if plan else "No Medium or High risk suppliers; maintain the current monitoring plan."),
      support=[f"{r['name']} [{r['risk']}]: " + ("; ".join(r["reasons"][:3]) or "monitor") for r in plan], risk="High" if any_high else "Medium" if plan else "Low",
      action="For each supplier: confirm containment, agree corrective-action dates, review PPM and 8D status at the next monthly review.", owner="Responsible SQE per supplier", target=target_for("High" if any_high else "Medium", today))
    for it in out:
        txt = it["finding"] + " " + " ".join(it["support"])
        cau = []
        sm = [r for r in wd if r["small"] and r["name"] in txt]
        if sm:
            cau.append("Small sample for " + ", ".join(f"{r['name']} ({r['lm']['lots']} lot{'' if r['lm']['lots'] == 1 else 's'})" for r in sm) + f": fewer than {S['minLots']} lots in the period, so treat this as indicative, not a conclusion.")
        if it["q"].startswith("3.") and 0 < pt["total"] < 30:
            cau.append(f"Only {pt['total']} defect pcs in the period; the ranking can change with a few more defects.")
        if it["q"][:2] in ("4.", "6.", "8.") and cs["total"] < 5:
            cau.append(f"Only {cs['total']} 8D/SCAR/CAPA case(s) in the period; rates based on so few cases are not reliable.")
        if it["risk"] != "N/A" and not wd:
            cau.append("No data.")
        it["caution"] = " ".join(cau)
        it["status"] = "Proposed: needs SQE review and approval"
    return out
