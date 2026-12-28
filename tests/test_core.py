"""Run:  python tests/test_core.py   (or pytest)"""
import sys, os, io
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sqm import core as Q, reports as RP, excel_io as X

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
        assert X.report_pdf(R)[:4] == b"%PDF" and X.report_excel(R)[:2] == b"PK"
    F = fx(d)
    rows, cs = Q.supplier_rows(F), Q.case_stats(F)
    b = X.export_full_excel(F, rows, cs, Q.alerts(F, rows, cs), Q.insights(F), {}, True)
    assert b[:2] == b"PK" and X.template_bytes()[:2] == b"PK"


def test_template_roundtrip():
    rows, photos, ign = X.read_workbook(io.BytesIO(X.template_bytes()))
    assert set(rows) == set(Q.SCHEMA) and "Lookups" in ign


if __name__ == "__main__":
    n = 0
    for k, v in list(globals().items()):
        if k.startswith("test_"):
            v(); n += 1; print("ok", k)
    print(n, "tests passed")
