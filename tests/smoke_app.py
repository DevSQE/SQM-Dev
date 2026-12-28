import sys, os, runpy
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_streamlit as fs
st = fs.install()
from sqm import core as Q
import datetime as dt
PAGES = ["Overview", "Quality Performance", "SCAR", "Issue Tracking", "Supplier Detail", "AI Insights", "Reports", "Data & Settings"]
today = dt.date.today().isoformat()
for sample in (False, True):
    for page in PAGES:
        st.session_state.clear()
        st.session_state["data"] = Q.make_sample(today) if sample else Q.empty_data()
        st.session_state["S"] = dict(Q.DEF_SET); st.session_state["notes"] = {}; st.session_state["photos"] = {}
        import builtins
        # force the radio for menu to return the page under test
        orig = fs.make
        def patched(name, _o=orig, _p=page):
            f = _o(name)
            if name == "radio":
                def g(*a, **k):
                    if a and a[0] == "Menu": return _p
                    return f(*a, **k)
                return g
            return f
        st.__getattr__ = patched
        st.sidebar.__class__.__getattr__ = lambda self, n, _p=patched: _p(n)
        try:
            runpy.run_path(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app.py"))
            print("OK ", "sample" if sample else "empty ", page, len(fs.CALLS), "calls"); fs.CALLS.clear()
        except Exception as e:
            import traceback; traceback.print_exc(); print("FAIL", sample, page, repr(e)); 
