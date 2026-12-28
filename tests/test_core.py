"""Run:  python tests/test_core.py   (or pytest)"""
import sys, os, io
import datetime as dt
import tempfile
import PIL.Image
import importlib.util
import openpyxl
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sqm import core as Q, reports as RP, excel_io as X, scar_form, store

S = dict(Q.DEF_SET)
T = "2026-11-12"


def fx(data, **f):
    return Q.apply_filters(data, {**Q.DEF_FILTER, **f}, S, T)


def test_sample_numbers():
    d = Q.make_sample(T)
    F = fx(d)
    lm = Q.lot_metrics(F.rec)
    ppm = Q.ppm_of(sum(x["defQty"] for x in getattr(F, "def")), lm["recQty"])
    assert round(ppm) == 439 and round(lm["lotRej"], 1) == 2.8


def test_ppm_and_scores():
    d = Q.empty_data()
    d["suppliers"] = [dict(code="A", name="A", category="", commodity="", status="Approved", sqe="x", country="")]
    d["rec"] = [dict(date="2026-11-01", supplier="A", part="P", rev="", desc="", prodCat="", plant="", lot="L1", recQty=10000, inspQty=1000, iqcDef=5, result="Accepted"),
                dict(date="2026-11-02", supplier="A", part="P", rev="", desc="", prodCat="", plant="", lot="L2", recQty=10000, inspQty=1000, iqcDef=0, result="Rejected")]
    d["def"] = [dict(date="2026-11-01", supplier="A", part="P", lot="L1", type="Dim", defQty=10, severity="Minor", process="", location="", ddesc="", eightd="", sqe="", plant="", rev="", desc="", inspQty=None)]
    F = fx(d)
    r = Q.supplier_rows(F)[0]
    assert r["ppm"] == 500 and r["lm"]["lotRej"] == 50 and r["small"]
    assert Q.comp(500, 500) == 100 and Q.comp(2000, 500) == 0 and round(Q.comp(1000, 500)) == 67
    assert Q.band_grade(500, S) == "B" and Q.overall_grade(85, S) == "B"


def test_dates():
    assert Q.to_iso_date("2026-02-30") is None
    assert Q.to_iso_date("31/12/2026") == "2026-12-31"
    assert Q.to_iso_date(46000) == "2025-12-09"
    assert Q.to_iso_date("abc") is None


def test_import_validation():
    rows = {"Suppliers": [dict(SupplierCode="A", SupplierName="Alpha")],
            "Receiving": [dict(Date="2026-11-01", SupplierCode="A", PartNumber="P", LotNumber="L1", ReceivedQty=100, LotResult="ok"),
                          dict(Date="bad", SupplierCode="A", PartNumber="P", LotNumber="L2", ReceivedQty=100, LotResult="ok"),
                          dict(Date="2026-11-01", SupplierCode="ZZ", PartNumber="P", LotNumber="L3", ReceivedQty=100, LotResult="ok"),
                          dict(Date="2026-11-01", SupplierCode="A", PartNumber="P", LotNumber="L4", ReceivedQty=-1, LotResult="ok")]}
    res = Q.import_workbook(rows)
    assert res["counts"]["rec"] == 3 or len(res["data"]["rec"]) == 1
    assert len(res["data"]["rec"]) == 1 and len(res["errors"]) == 3, res["errors"]
    miss = Q.import_workbook({"Receiving": [dict(Date="2026-11-01")]})
    assert miss["errors"] and "Missing required" in miss["errors"][0]["msg"]
    # merge replaces same key
    r2 = Q.import_workbook({"Suppliers": [dict(SupplierCode="A", SupplierName="Alpha2")]}, res["data"], "merge")
    assert r2["data"]["suppliers"][0]["name"] == "Alpha2" and len(r2["data"]["rec"]) == 1


def test_case_logic():
    c = dict(no="1", status="Open", due="2026-11-05", closed="", issue="2026-10-20", step="D3", rootCause="", corrective="", verified="Pending", repeat="", supplier="A", part="P", defType="Dim")
    st = Q.case_state(c, T, S)
    assert st["state"] == "overdue" and st["overdueDays"] == 7
    assert "No root cause" in Q.case_flags(c, T, S, set())
    assert Q.case_state({**c, "replied": "2026-11-08"}, T, S)["state"] == "replied"
    cl = {**c, "status": "Closed", "closed": "2026-11-06"}
    assert Q.case_state(cl, T, S)["state"] == "closed-late"


def test_no_data_and_caution():
    F = fx(Q.empty_data())
    ins = Q.insights(F)
    assert len(ins) == 9 and all(i["status"].startswith("Proposed") for i in ins)
    d = Q.make_sample(T)
    ins = Q.insights(fx(d))
    assert all("owner" in i and "target" in i for i in ins)


def test_hide_lines():
    t = "Supplier stock:\n- On the way: 3\nTTI Capa: 5\nReal action here\nDemand:"
    assert X.clean_action(t) == "Real action here"


def test_reports_and_exports():
    d = Q.make_sample(T)
    for k in ("weekly", "monthly", "quarterly", "custom"):
        R = RP.build_report(d, dict(Q.DEF_FILTER), S, T, k)
        assert R["sections"] and R["sample"]
        pdf = X.report_pdf(R)
        assert pdf[:4] == b"%PDF" and X.pdf_pages(pdf) >= 1 and X.pdf_page_image(pdf, 0).width > 1000 and X.report_excel(R)[:2] == b"PK"
    F = fx(d)
    rows, cs = Q.supplier_rows(F), Q.case_stats(F)
    b = X.export_full_excel(F, rows, cs, Q.alerts(F, rows, cs), Q.insights(F), {}, True)
    assert b[:2] == b"PK" and X.template_bytes()[:2] == b"PK"


def test_pdf_chinese_and_short_conclusions():
    d = Q.make_sample(T)
    d["suppliers"][0]["name"] = "廣州華元機械"
    R = RP.build_report(d, dict(Q.DEF_FILTER), S, T, "monthly")
    import pypdf
    text = "".join(p.extract_text() for p in pypdf.PdfReader(io.BytesIO(X.report_pdf(R))).pages) if importlib.util.find_spec("pypdf") else None
    assert text is None or "廣州華元機械" in text
    many = next(c for c in R["conclusions"] if "high-risk" in c or "high risk" in c)
    assert many.count(",") <= 6


def test_added_photo(tmp_path=None):
    old = store.PATH
    store.PATH = os.path.join(tempfile.mkdtemp(), "data", "sqm_data.json")
    try:
        raw = io.BytesIO()
        PIL.Image.new("RGBA", (3000, 100)).save(raw, "PNG")
        small = store.shrink_photo(raw.getvalue())
        assert PIL.Image.open(io.BytesIO(small)).size == (1600, 53)
        store.save_photo("k|1", small)
        assert store.load_photo("k|1") == small and store.load_photo("k|2") is None
        store.wipe()
        assert store.load_photo("k|1") is None
    finally:
        store.PATH = old


def test_template_roundtrip():
    b = X.read_workbook(io.BytesIO(X.template_bytes()))
    assert set(b["rows"]) == set(Q.SCHEMA) and "Lookups" in b["ignored"]



def test_sqe_filter():
    d = Q.empty_data()
    d["suppliers"] = [dict(code=c, name=c, commodity="", category="", status="", country="", sqe=s) for c, s in (("A", ""), ("B", "Binh"), ("C", ""))]
    case = lambda no, sup, sqe: dict(no=no, supplier=sup, part="P", issue="2026-10-01", due="", closed="", status="Open", sqe=sqe)
    d["cases"] = [case("1", "A", "An"), case("2", "A", "Binh"), case("3", "B", ""), case("4", "C", "An")]
    assert Q.filter_options(d)["sqe"] == ["An", "Binh"]
    F = fx(d, sqe=("Binh",))
    assert [c["no"] for c in F.cases] == ["2", "3"] and F.codes == {"A", "B"}
    assert len(fx(d, sqe=("An", "Binh")).cases) == 4 and len(fx(d, sqe=("An", "Binh"), name=("A", "C")).cases) == 3
    assert len(fx(d).cases) == 4 and Q.responsible_sqes(d, "A") == "An (1), Binh (1)"


def test_dppm_lar_sheet():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "DPPM and LAR"
    ws.append([None] * 6 + ["=SUBTOTAL(9,G3:G4)"])
    ws.append(["Month", "Site", "Commd.", "Supplier", "Common Name", "COO", "Receiving qty.", "CE qty.", "Receiving lot", "Reject lot"])
    ws.append(["JAN", "P1", "PCBA", "Alpha", "A", "VN", 1000, 2, 10, 1])
    ws.append(["JAN", "P1", "PCBA", "Alpha", "A", "VN", 3000, 2, 30, 0])
    ce = wb.create_sheet("CE")
    ce.append(["CE_NO(MR)", "Vendor Code", "Supplier", "Item", "Rev", "Item Desc", "Transaction Date", "Defect Quantity", "Remark", "Created By", "Site"])
    for no, item, qty in (("M1", 111, 4), ("M1", 222, 9), ("M2", 111, 7), ("M3", 111, None)):
        ce.append([no, 1234, "Alpha", item, 1, "Part", dt.datetime(2026, 1, 8, 9, 30), qty, "note", "u", "P1"])
    f = io.BytesIO()
    wb.save(f)
    b = X.read_workbook(io.BytesIO(f.getvalue()))
    r = Q.import_workbook(b["rows"], None, "replace", T)
    assert not r["errors"] and [e["row"] for e in b["errors"]] == [5] and r["counts"] == {"suppliers": 1, "rec": 2, "ce": 3}, (r, b)
    d = r["data"]
    m = Q.lot_metrics(d["rec"])
    assert (m["lots"], m["rej"], m["lotRej"], m["aodRate"], m["defRate"]) == (40, 1, 2.5, None, None)
    assert d["rec"][0]["date"] == "2026-01-01" and Q.ppm_of(Q.defect_qty(d, d["rec"], d["def"]), m["recQty"]) == 1000
    F = Q.apply_filters(d, {**Q.DEF_FILTER, "name": ("Alpha",)}, S, T)
    assert [(x["label"], x["qty"]) for x in Q.pareto(F, "part")["rows"]] == [("111", 11), ("222", 9)]
    assert not Q.apply_filters(d, {**Q.DEF_FILTER, "plant": ("P2",)}, S, T).ce


def test_scar_form():
    D = lambda s: dt.datetime.fromisoformat(s)
    assert [scar_form.defect_rate(v) for v in ("25% (5/20)", "1/10 (10%)", "73.6% (12,000/16,304)", "5pcs", 1, D("2026-01-05"), "20% (1/5) & 40% (10/25)", "5-6 pcs/Shift", "100%(5%)")] == \
        [(5, 20), (1, 10), (12000, 16304), (5, None)] + [(None, None)] * 5
    head = ["SCAR No.", "Start time", "Name", "Occurrence Date", "Detected at", "Organization Code", "Vendor Code", "Vendor Name", "Defect Category", "Classification", "Defect Rate", "Commodity", "Part Number", "Revision", "Defect Description", "Request Reply Date", "Actual Reply Date", "Final status", "Repeat Issue", "SCAR status"]
    row = lambda no, code, rate, status, reply=None: [no, D("2026-10-02T08:00"), "An (VN.QM)", D("2026-10-01"), "Incoming", "TC5-CC 2F", code, "Alpha", "Wrong part/ Mix-up", "Major (defect rate)", rate, "Plastic", "111/222", D("2026-01-01"), "x", D("2026-10-09"), reply, status, "NO", {"Closed": "Late reply", "Opening": "Reply on schedule"}.get(status, "") if no != "A-5" else ""]
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Form1"
    for r in (["Tracking list"], head, row("A-1", 1234, "25% (5/20)", "Closed", D("2026-10-05")), row("A-2", 1234, 1, "Opening", D("2026-10-12")), row("A-3", 1234, "2pcs", "Cancelled"), row("A-1", 5678, "2pcs", None), row("A-5", 111222333, "2pcs", "Closed")):
        ws.append(r)
    f = io.BytesIO()
    wb.save(f)
    b = X.read_workbook(io.BytesIO(f.getvalue()))
    r = Q.import_workbook(b["rows"], None, "replace", T)
    assert not r["errors"] and r["counts"] == {"suppliers": 2, "def": 2, "cases": 3}, r
    assert [e["row"] for e in b["errors"]] == [6, 7]
    d = r["data"]["def"][0]
    assert (d["part"], d["rev"], d["type"], d["plant"], d["defQty"], d["inspQty"], d["sqe"]) == ("111", "1/1", "Wrong Part / Mix-up", "TC5-CC", 5, 20, "An")
    assert [c["status"] for c in r["data"]["cases"]] == ["Closed", "Open", "Cancelled"]
    c = r["data"]["cases"][0]
    assert (c["rev"], c["location"], c["defQty"], c["inspQty"], c["rate"]) == ("1/1", "Incoming", 5, 20, "25% (5/20)")
    assert [scar_form.rate_cell(v) for v in (0.005, 1, D("2026-01-05"), D("1980-06-01"), None)] == ["0.5%", "100%", "5-Jan", "Jun-80", ""]
    assert [c["scar"] for c in r["data"]["cases"]] == ["Late reply", "Reply on schedule", ""]
    assert [c["final"] for c in r["data"]["cases"]] == ["Closed", "Opening", "Cancelled"]
    ws.title = "SCAR"
    it = wb.create_sheet("Issue Tracking")
    it.append(["Item", "Date", "PIC", "Defect Mode", "Problem Description", "Part No.", "Defect Qty", "Prod Qty/\nLot size", "Supplier", "Detected area"])
    it.append([1, D("2026-10-03"), "An", "Wrong part", "y", 111, 3, 10, "ALPHA", "Production line"])
    it.append([2, D("2026-10-04"), "Binh", "Dimension", "z", 222, 1, 10, "Unknown Co", "OBA"])
    f = io.BytesIO()
    wb.save(f)
    b2 = X.read_workbook(io.BytesIO(f.getvalue()))
    r2 = Q.import_workbook(b2["rows"], None, "replace", T)
    assert not r2["errors"] and r2["counts"] == {"suppliers": 3, "def": 2, "cases": 3}, (r2, b2)
    assert [(x["supplier"], x["type"], x["defQty"], x["severity"]) for x in r2["data"]["def"]] == [("1234", "Wrong Part / Mix-up", 3, "-"), ("Unknown Co", "Dimension", 1, "-")]
    assert [(c["replied"], c["closed"] or "") for c in r["data"]["cases"][:2]] == [("2026-10-05", "2026-10-05"), ("2026-10-12", "")]


if __name__ == "__main__":
    n = 0
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); n += 1; print("ok", k)
    print(n, "tests passed")
