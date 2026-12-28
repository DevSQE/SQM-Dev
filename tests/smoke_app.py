"""Runs every page of app.py in the real Streamlit test runner, without data and with sample data.  python tests/smoke_app.py"""
import datetime as dt, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from streamlit.testing.v1 import AppTest
from sqm import core as Q

bad = 0
for sample in (False, True):
    for page in ("dash", "alerts", "perf", "cases", "issues", "supplier", "ai", "reports", "data"):
        sys.modules.pop("sqm.ui", None)  # its HTML component has to be registered again for each test runner
        at = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=60)
        at.session_state["data"] = Q.make_sample(dt.date.today().isoformat()) if sample else Q.empty_data()
        at.session_state["S"], at.session_state["notes"], at.session_state["page"] = dict(Q.DEF_SET), {}, page
        at.run()
        bad += len(at.exception)
        print("FAIL" if at.exception else "OK  ", "sample" if sample else "empty ", page, *[e.value for e in at.exception])
# Case Detail for a record with and one without the action fields
d = Q.make_sample(dt.date.today().isoformat())
for r in (next(r for r in d["def"] if "shortTerm" not in r), next(r for r in d["def"] if r.get("shortTerm"))):
    sys.modules.pop("sqm.ui", None)
    at = AppTest.from_file(os.path.join(ROOT, "app.py"), default_timeout=60)
    at.session_state["data"], at.session_state["S"], at.session_state["notes"], at.session_state["page"] = d, dict(Q.DEF_SET), {}, "issues"
    at.session_state["issues"] = dict(dim="type", drill=None, view="defects", pg=0, res="", sel=f"{Q.KEY_FNS['def'](r)}|{r['defQty']}", v=0)
    at.run()
    bad += len(at.exception)
    print("FAIL" if at.exception else "OK  ", "case detail", *[e.value for e in at.exception])
sys.exit(bool(bad))
