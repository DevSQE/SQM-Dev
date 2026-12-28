"""Supplier Quality Management dashboard - Streamlit version.
Run:  streamlit run app.py
"""
import datetime as dt
import pandas as pd
import streamlit as st

from sqm import core as Q, reports as RP, excel_io as X, store

try:
    import plotly.graph_objects as go
except Exception:  # plotly missing -> fall back to Streamlit native charts
    go = None

st.set_page_config(page_title="Supplier Quality Management", layout="wide")
TODAY = dt.date.today().isoformat()
NAVY, RED, AMBER, GREEN = "#1F3A5F", "#C0392B", "#E0A100", "#2E8B57"
PAGES = ["Overview", "Quality Performance", "SCAR", "Issue Tracking", "Supplier Detail", "AI Insights", "Reports", "Data & Settings"]
REVIEW = ["Supplier PPM and its trend (last 3-6 months)", "Defect Rate (IQC defect rate and lot rejection)", "8D / SCAR / CAPA status: open cases, overdue cases, on-time closure rate",
          "Audit results and open findings (major / minor NC)", "Compare each KPI with its target", "Decide which suppliers are priority", "Write down the action, the owner and the due date for each priority supplier"]


# ----------------------------------------------------------------------------- state
def init():
    if "data" in st.session_state:
        return
    d, s, n = store.load()
    st.session_state.data = d or Q.empty_data()
    st.session_state.S = {**Q.DEF_SET, **(s or {})}
    st.session_state.notes = n or {}
    st.session_state.photos = {}


def persist():
    store.save(st.session_state.data, st.session_state.S, st.session_state.notes)


def is_sample():
    return bool(st.session_state.data.get("meta", {}).get("sample"))


def has_data():
    d = st.session_state.data
    return bool(d["suppliers"] or d["rec"] or d["def"] or d["cases"])


# ----------------------------------------------------------------------------- helpers
def n0(v):
    return "-" if v is None else f"{Q.jsround(v):,}"


def badge(txt, kind="x"):
    col = dict(r=RED, a=AMBER, g=GREEN, x="#6B7280")[kind]
    return f"<span style='background:{col};color:#fff;padding:1px 8px;border-radius:10px;font-size:12px'>{txt}</span>"


def risk_kind(r):
    return dict(High="r", Medium="a", Low="g").get(r, "x")


def df(rows, cols):
    return pd.DataFrame(rows, columns=cols)


def show_table(rows, cols, key=None, height=None):
    kw = {} if height is None else {"height": height}
    st.dataframe(df(rows, cols), use_container_width=True, hide_index=True, **kw)


def csv_btn(rows, cols, name, label="Export Data (CSV)"):
    st.download_button(label, df(rows, cols).to_csv(index=False).encode("utf-8-sig"), file_name=name, mime="text/csv", key="csv_" + name)


def combo_chart(labels, ppm, target, rec_qty=None, title=""):
    if go is None:
        st.line_chart(pd.DataFrame({"PPM": ppm}, index=labels))
        return
    fig = go.Figure()
    if rec_qty:
        fig.add_bar(x=labels, y=rec_qty, name="Received pcs", marker_color="#C9D6E8", yaxis="y2")
    fig.add_scatter(x=labels, y=ppm, name="PPM", mode="lines+markers", line=dict(color=NAVY), connectgaps=False)
    fig.add_hline(y=target, line_dash="dash", line_color=RED, annotation_text=f"Target {target}")
    fig.update_layout(title=title, height=330, margin=dict(l=10, r=10, t=40, b=10), yaxis2=dict(overlaying="y", side="right", showgrid=False), legend=dict(orientation="h"))
    st.plotly_chart(fig, use_container_width=True)


def pareto_chart(p, title=""):
    rows = p["rows"][:15]
    if go is None:
        st.bar_chart(pd.DataFrame({"qty": [r["qty"] for r in rows]}, index=[r["label"] for r in rows]))
        return
    fig = go.Figure()
    fig.add_bar(x=[r["label"] for r in rows], y=[r["qty"] for r in rows], name="Defect pcs", marker_color=NAVY)
    fig.add_scatter(x=[r["label"] for r in rows], y=[r["cum"] for r in rows], name="Cumulative %", yaxis="y2", mode="lines+markers", line=dict(color=AMBER))
    fig.update_layout(title=title, height=340, margin=dict(l=10, r=10, t=40, b=10), yaxis2=dict(overlaying="y", side="right", range=[0, 100], showgrid=False), legend=dict(orientation="h"))
    st.plotly_chart(fig, use_container_width=True)


def kpi_row(items):
    cols = st.columns(len(items))
    for c, (label, value, kind, sub) in zip(cols, items):
        c.markdown(f"<div style='border:1px solid #e5e7eb;border-left:5px solid {dict(r=RED, a=AMBER, g=GREEN, x='#9CA3AF')[kind]};border-radius:6px;padding:8px 12px'>"
                   f"<div style='font-size:12px;color:#6B7280'>{label}</div><div style='font-size:24px;font-weight:600'>{value}</div><div style='font-size:11px;color:#6B7280'>{sub}</div></div>", unsafe_allow_html=True)


def lvl(v, tg, inv=False):
    return RP.level(v, tg, inv)


# ----------------------------------------------------------------------------- filters
def filter_bar():
    ss = st.session_state
    opts = Q.filter_options(ss.data)
    f = ss.get("flt") or dict(Q.DEF_FILTER)
    ss.flt = f
    with st.sidebar.expander("Filters", expanded=True):
        ranges = [("today", "Today"), ("week", "This week"), ("month", "This month"), ("lastMonth", "Last month"), ("quarter", "This quarter"), ("year", "This year"), ("custom", "Custom range")]
        idx = [r[0] for r in ranges].index(f["range"])
        f["range"] = st.selectbox("Date range", [r[0] for r in ranges], index=idx, format_func=lambda k: dict(ranges)[k], key="f_range")
        if f["range"] == "custom":
            a = st.date_input("From", value=dt.date.fromisoformat(f["from_"]) if f["from_"] else dt.date.today().replace(month=1, day=1), key="f_from")
            b = st.date_input("To", value=dt.date.fromisoformat(f["to"]) if f["to"] else dt.date.today(), key="f_to")
            f["from_"], f["to"] = a.isoformat(), b.isoformat()
        for k, label in (("name", "Supplier name"), ("code", "Supplier code"), ("category", "Supplier category"), ("part", "Part No"), ("prodCat", "Product category"), ("plant", "Plant"), ("commodity", "Commodity"), ("sqe", "SQE owner"), ("status", "Supplier status")):
            o = [""] + opts[k]
            cur = f.get(k, "")
            f[k] = st.selectbox(label, o, index=o.index(cur) if cur in o else 0, format_func=lambda v: "All" if v == "" else v, key="f_" + k)
        if st.button("Reset Filter", use_container_width=True):
            for k in list(st.session_state.keys()):
                if k.startswith("f_"):
                    del st.session_state[k]
            ss.flt = dict(Q.DEF_FILTER)
            st.rerun()
    return f


def context():
    ss = st.session_state
    Fx = Q.apply_filters(ss.data, ss.flt, ss.S, TODAY)
    rows = Q.supplier_rows(Fx)
    cs = Q.case_stats(Fx)
    al = Q.alerts(Fx, rows, cs)
    return Fx, rows, cs, al


def filter_summary(Fx):
    f = Fx.f
    parts = [f"{Fx.range['from_']} to {Fx.range['to']}"] + [f"{k}={v}" for k, v in f.items() if k not in ("range", "from_", "to") and v]
    return " | ".join(parts)


def empty_card():
    st.info("No data loaded. Nothing is shown or calculated until you import your data (Data & Settings).")
    c1, c2 = st.columns(2)
    if c1.button("Load sample data (demo only)"):
        load_sample()
        st.rerun()
    c2.caption("Sample data is clearly labelled SAMPLE DATA and is never saved.")


def load_sample():
    st.session_state.data = Q.make_sample(TODAY)
    st.session_state.photos = {}


# ----------------------------------------------------------------------------- pages
def review_card():
    notes = st.session_state.notes
    mo = TODAY[:7]
    key = "review:" + mo
    done = (notes.get(key) or {}).get("done", [])
    prev = Q.add_months_start(TODAY, -1)[:7]
    with st.expander(f"Monthly SQE KPI Review - reminder ({len(done)} / {len(REVIEW)} done for {mo})", expanded=len(done) < len(REVIEW)):
        st.caption(f"A reminder for you to do the review yourself (suggested period: {prev}). Ticking a box only records your own progress; this page does not review anything for you.")
        new = []
        for i, t in enumerate(REVIEW):
            if st.checkbox(f"{i + 1}. {t}", value=i in done, key=f"rv_{mo}_{i}"):
                new.append(i)
        if sorted(new) != sorted(done):
            notes[key] = dict(done=new, at=dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
            persist()


def page_overview():
    review_card()
    if not has_data():
        return empty_card()
    Fx, rows, cs, al = context()
    S = st.session_state.S
    lm = Q.lot_metrics(Fx.rec)
    dq = sum(x["defQty"] for x in getattr(Fx, "def"))
    ppm = Q.ppm_of(dq, lm["recQty"])
    hi = [r for r in rows if r["risk"] == "High"]
    kpi_row([("Overall PPM", n0(ppm), lvl(ppm, S["ppmTarget"]), f"target ≤ {S['ppmTarget']}"),
             ("IQC defect rate", "-" if lm["defRate"] is None else f"{lm['defRate']:.2f}%", lvl(lm["defRate"], S["defRateTarget"]), f"target ≤ {S['defRateTarget']}%"),
             ("Lot rejection", "-" if lm["lotRej"] is None else f"{lm['lotRej']:.1f}%", lvl(lm["lotRej"], S["lotRejTarget"]), f"{lm['rej']} rejected / {lm['lots']} lots · AOD {lm['aod']}"),
             ("Open 8D", cs["open"], "a" if cs["open"] else "g", f"overdue {cs['overdue']}"),
             ("8D on-time closure", "-" if cs["onTimeRate"] is None else f"{cs['onTimeRate']:.0f}%", lvl(cs["onTimeRate"], S["onTimeTarget"], True), f"target ≥ {S['onTimeTarget']}%"),
             ("High-risk suppliers", len(hi), "r" if hi else "g", f"of {sum(1 for r in rows if r['hasData'])}")])
    st.caption("Period: " + filter_summary(Fx))
    s = Q.series(Fx)
    c1, c2 = st.columns([3, 2])
    with c1:
        st.subheader("PPM trend")
        combo_chart([b["label"] for b in s], [None if b["ppm"] is None else Q.jsround(b["ppm"]) for b in s], S["ppmTarget"], [b["recQty"] for b in s])
    with c2:
        st.subheader("Highlight")
        if not al:
            st.success("No alerts at the current targets.")
        for a in al[:8]:
            st.markdown(("🔴 " if a["sev"] == "red" else "🟠 ") + f"**{a['cat']}** — {a['text']}")
        if len(al) > 8:
            st.caption(f"+{len(al) - 8} more alerts (AI Insights → question 8)")
    st.subheader("Supplier risk")
    vis = sorted([r for r in rows if r["hasData"]], key=lambda r: (0 if r["risk"] == "High" else 1 if r["risk"] == "Medium" else 2, r["score"] if r["score"] is not None else 999))
    show_table([[r["name"], r["risk"], n0(r["ppm"]), r["grade"], r["open"], r["overdue"], "; ".join(r["reasons"][:2])] for r in vis[:10]], ["Supplier", "Risk", "PPM", "Grade", "Open 8D", "Overdue", "Reasons"])
    with st.expander("Export"):
        export_buttons(Fx, rows, cs, al)


def export_buttons(Fx, rows, cs, al):
    c1, c2 = st.columns(2)
    ins = Q.insights(Fx)
    c1.download_button("Export Excel (full filtered dataset)", X.export_full_excel(Fx, rows, cs, al, ins, st.session_state.notes, is_sample()), file_name=f"SQM_export_{TODAY}.xlsx",
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    R = RP.build_report(st.session_state.data, st.session_state.flt, st.session_state.S, TODAY, "custom", st.session_state.notes)
    c2.download_button("Export PDF", X.report_pdf(R), file_name=f"SQM_report_{TODAY}.pdf", mime="application/pdf")


def page_quality():
    if not has_data():
        return empty_card()
    Fx, rows, cs, al = context()
    S = st.session_state.S
    st.caption("Period: " + filter_summary(Fx))
    s = Q.series(Fx)
    st.subheader("DPPM / PPM by period")
    combo_chart([b["label"] for b in s if b["lots"] or b["defQty"]], [None if b["ppm"] is None else Q.jsround(b["ppm"]) for b in s if b["lots"] or b["defQty"]], S["ppmTarget"], [b["recQty"] for b in s if b["lots"] or b["defQty"]])
    st.caption("Periods without receiving or defect data are hidden.")
    dim = st.radio("PPM by", ["Supplier", "Commodity"], horizontal=True)
    grp = {}
    for r in rows:
        if r["hasData"]:
            k = r["name"] if dim == "Supplier" else (r["commodity"] or "(blank)")
            g = grp.setdefault(k, [0, 0])
            g[0] += r["defQty"]
            g[1] += r["lm"]["recQty"]
    pp = sorted([(k, Q.ppm_of(a, b), a, b) for k, (a, b) in grp.items() if b > 0], key=lambda x: -x[1])
    if go is not None and pp:
        fig = go.Figure(go.Bar(x=[p[0] for p in pp], y=[round(p[1]) for p in pp], marker_color=[RED if p[1] > S["ppmTarget"] else NAVY for p in pp]))
        fig.add_hline(y=S["ppmTarget"], line_dash="dash", line_color=RED)
        fig.update_layout(height=300, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
    st.subheader("Supplier ranking and scorecard")
    vis = sorted([r for r in rows if r["hasData"]], key=lambda r: 999 if r["score"] is None else r["score"])
    cols = ["Rank", "Supplier", "Receiving YTD (pcs)", "Defect pcs", "PPM", "PPM band", "Lot rej %", "8D on-time %", "Audit", "Score", "Grade", "Risk", "Sample"]
    data = [[i + 1, r["name"], n0(r["lm"]["recQty"]), n0(r["defQty"]), n0(r["ppm"]), r["band"], RP.f1(r["lm"]["lotRej"]), RP.f1(r["onTime"], 0), r["au"]["score"] if r["au"] else "-", n0(r["score"]), r["grade"], r["risk"],
             f"small ({r['lm']['lots']} lots)" if r["small"] else ""] for i, r in enumerate(vis)]
    show_table(data, cols)
    csv_btn(data, cols, "supplier_ranking.csv")
    st.caption(f"Score = weighted components (PPM {S['wPpm']}, lot rejection {S['wLot']}, 8D on-time {S['w8d']}, audit {S['wAudit']}); unavailable components are excluded and weights renormalised. Grade A ≥ {S['gradeA']}, B ≥ {S['gradeB']}, C ≥ {S['gradeC']}, else D.")
    if any(r["small"] for r in vis):
        st.warning(f"CAUTION: suppliers marked 'small' have fewer than {S['minLots']} lots in the period; their grade is indicative only.")


def page_scar():
    if not has_data():
        return empty_card()
    Fx, rows, cs, al = context()
    S = st.session_state.S
    kpi_row([("Total cases", cs["total"], "x", ""), ("Open", cs["open"], "a" if cs["open"] else "g", ""), ("Overdue", cs["overdue"], "r" if cs["overdue"] else "g", ""), ("Due soon", cs["dueSoon"], "a" if cs["dueSoon"] else "g", f"≤ {S['dueSoonDays']} days"),
             ("On-time closure", "-" if cs["onTimeRate"] is None else f"{cs['onTimeRate']:.0f}%", lvl(cs["onTimeRate"], S["onTimeTarget"], True), f"n={cs['onTimeN']}"), ("Avg closure (days)", RP.f1(cs["avgClosure"], 0), "x", ""), ("Repeat", cs["repeat"], "r" if cs["repeat"] else "g", "")])
    st.subheader("Open cases by D-step")
    sc = cs["stepCounts"]
    if go is not None:
        fig = go.Figure(go.Bar(x=list(sc), y=list(sc.values()), marker_color=NAVY))
        fig.update_layout(height=240, margin=dict(l=10, r=10, t=10, b=10))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.bar_chart(pd.Series(sc))
    nm = lambda c: Fx.sup_map.get(c, {}).get("name", c)
    st.subheader("Case tracking")
    stf = st.multiselect("Show", ["overdue", "duesoon", "pending", "closed-ontime", "closed-late"], default=["overdue", "duesoon", "pending"])
    rws = [c for c in cs["rows"] if c["st"]["state"] in stf]
    rws.sort(key=lambda c: (-c["overdueDays"], c["issue"]))
    cols = ["Case", "Type", "Supplier", "Part", "Issue", "Due", "Step", "State", "Overdue d", "Flags", "Repeat"]
    data = [[c["no"], c["type"], nm(c["supplier"]), c["part"], c["issue"], c["due"] or "-", c["step"], c["st"]["label"], c["overdueDays"], "; ".join(c["flags"]), "Yes" if c["repeatFlag"] else ""] for c in rws]
    show_table(data, cols)
    csv_btn(data, cols, "case_tracking.csv")
    st.subheader("Alerts")
    for a in [a for a in al if a["page"] == "cases"][:30]:
        st.markdown(("🔴 " if a["sev"] == "red" else "🟠 ") + f"**{a['cat']}** — {a['text']}")
    if rws:
        pick = st.selectbox("D1–D8 tracker for case", [c["no"] for c in rws])
        c = next(x for x in rws if x["no"] == pick)
        step = Q._step_no(c["step"])
        st.markdown(" → ".join(f"**[D{i}]**" if i == step else (f"D{i} ✓" if i < step or c["status"] == "Closed" else f"D{i}") for i in range(1, 9)))
        st.markdown(f"Problem: {c['problem'] or '-'}  \nRoot cause (as reported): {c['rootCause'] or '— none recorded —'}  \nCorrective action (as reported): {c['corrective'] or '— none recorded —'}  \nEffectiveness verified: {c['verified']}")


def case_detail(Fx, d):
    nm = Fx.sup_map.get(d["supplier"], {}).get("name", d["supplier"])
    st.markdown(f"#### Case Detail — {d['date']} | {d['type']} | {d['severity']}")
    c1, c2 = st.columns([3, 2])
    rate = "-"
    ins = d.get("inspQty")
    if ins:
        rate = f"{d['defQty'] / ins * 100:.2f}% ({d['defQty']}/{ins})"
    with c1:
        st.markdown(f"**Supplier:** {nm}  \n**Part No:** {d['part']} {d.get('rev') or ''}  \n**Issue:** {d['ddesc'] or '-'}  \n**Defect Rate:** {rate}  \n**Detect at:** {d['location'] or '-'}  \n**SCAR No:** {d['eightd'] or '-'}")
        st.markdown("**Containment Action**")
        txt = "\n\n".join(t for t in (X.clean_action(d.get("shortTerm")), X.clean_action(d.get("lesson"))) if t)
        st.text(txt or "— none recorded —")
        st.markdown("**Corrective Action**")
        st.text(X.clean_action(d.get("improve")) or "— none recorded —")
        if d.get("rootCause"):
            st.caption("Root cause (as recorded): " + d["rootCause"])
    with c2:
        ph = d.get("_photo") or st.session_state.photos.get(d.get("_row"))
        if ph:
            st.image(ph, caption="Defect photo (from the import file)")
        else:
            st.caption("No photo for this case. Embed the picture on the same row of the Defects sheet and import again.")


def page_issues():
    if not has_data():
        return empty_card()
    Fx, rows, cs, al = context()
    defs = getattr(Fx, "def")
    st.caption("Period: " + filter_summary(Fx))
    per = st.radio("Group by", ["Auto", "Month", "Quarter", "Year"], horizontal=True)
    dims = {"Defect Type": "type", "Supplier": "supplier", "Part Number": "part", "Process": "process", "Defect Location": "location"}
    dlabel = st.radio("Pareto by", list(dims), horizontal=True)
    p = Q.pareto(Fx, dims[dlabel])
    if not p["rows"]:
        st.info("No defect records in this period and filters.")
    else:
        pareto_chart(p, f"Defects by {dlabel}")
        st.caption(f"{p['total']} defect pcs; top 5 = {p['top5Share']:.0f}%; {p['n80']} item(s) make up 80%.")
        if p["total"] < 30:
            st.warning(f"CAUTION: only {p['total']} defect pcs in the period; the ranking can change with a few more defects.")
        sel = st.selectbox("Drill down: show only", ["(all)"] + [r["label"] for r in p["rows"]])
        sub = defs if sel == "(all)" else [d for d in defs if Q.DIMS[dims[dlabel]][1](d, Fx) == sel]
        if per != "Auto":
            fmt = dict(Month=7, Quarter=None, Year=4)[per]
            key = (lambda d: d["date"][:fmt]) if fmt else (lambda d: f"{d['date'][:4]}-Q{(int(d['date'][5:7]) - 1) // 3 + 1}")
            g = {}
            for d in sub:
                g[key(d)] = g.get(key(d), 0) + d["defQty"]
            st.bar_chart(pd.Series(g).sort_index())
        lots = Q.lot_metrics([r for r in Fx.rec if sel == "(all)" or dlabel != "Supplier" or Fx.sup_map.get(r["supplier"], {}).get("name") == sel])
        st.markdown(f"**Lots:** Accepted {lots['acc']} · Rejected {lots['rej']} · AOD {lots['aod']} (AOD is reported separately from rejection)")
        st.subheader("Defect records (select a row for Case Detail)")
        sub = sorted(sub, key=lambda d: d["date"], reverse=True)
        cols = ["Date", "Supplier", "Part", "Lot", "Type", "Qty", "Severity", "Process", "Location", "SCAR"]
        data = [[d["date"], Fx.sup_map.get(d["supplier"], {}).get("name", d["supplier"]), d["part"], d["lot"], d["type"], d["defQty"], d["severity"], d["process"], d["location"], d["eightd"]] for d in sub[:500]]
        ev = st.dataframe(df(data, cols), use_container_width=True, hide_index=True, on_select="rerun", selection_mode="single-row", key="defect_tbl")
        csv_btn(data, cols, "defect_records.csv")
        selrows = ev.selection.rows if ev is not None and hasattr(ev, "selection") else []
        if selrows:
            case_detail(Fx, sub[selrows[0]])
        elif sub:
            st.caption("Click a row above to open Case Detail.")


def page_supplier():
    if not has_data():
        return empty_card()
    Fx, rows, cs, al = context()
    S = st.session_state.S
    vis = [r for r in rows if r["hasData"]]
    if not vis:
        return st.info("No supplier has data in the selected period.")
    name = st.selectbox("Supplier", [r["name"] for r in vis])
    r = next(x for x in vis if x["name"] == name)
    st.subheader(f"{r['name']} ({r['code']}) — {r['commodity'] or '-'} · SQE {r['sqe'] or '-'} · {r['status']}")
    kpi_row([("PPM", n0(r["ppm"]), lvl(r["ppm"], S["ppmTarget"]), f"band {r['band']}"), ("Lot rejection", "-" if r["lm"]["lotRej"] is None else f"{r['lm']['lotRej']:.1f}%", lvl(r["lm"]["lotRej"], S["lotRejTarget"]), f"{r['lm']['lots']} lots"),
             ("8D on-time", "-" if r["onTime"] is None else f"{r['onTime']:.0f}%", lvl(r["onTime"], S["onTimeTarget"], True), f"open {r['open']} / overdue {r['overdue']}"),
             ("Latest audit", r["au"]["score"] if r["au"] else "-", "x", r["auRes"] or ""), ("Score / Grade", f"{n0(r['score'])} / {r['grade']}", "x", ""), ("Risk", r["risk"], risk_kind(r["risk"]), "")])
    if r["small"]:
        st.warning(f"CAUTION: only {r['lm']['lots']} lot(s) in the period — conclusions are indicative.")
    sup_F = Q.apply_filters(Fx.data, {**Fx.f, "name": r["name"], "code": r["code"]}, S, TODAY)
    s = Q.series(sup_F)
    combo_chart([b["label"] for b in s], [None if b["ppm"] is None else Q.jsround(b["ppm"]) for b in s], S["ppmTarget"], [b["recQty"] for b in s])
    st.markdown("**Why this risk level**: " + ("; ".join(r["reasons"]) or "no risk signal"))
    cc = [c for c in cs["rows"] if c["supplier"] == r["code"]]
    if cc:
        show_table([[c["no"], c["type"], c["part"], c["issue"], c["due"] or "-", c["step"], c["st"]["label"], "; ".join(c["flags"])] for c in cc], ["Case", "Type", "Part", "Issue", "Due", "Step", "State", "Flags"])
    au = sorted([a for a in Fx.audits if a["supplier"] == r["code"]], key=lambda a: a["date"], reverse=True)
    if au:
        show_table([[a["date"], a["type"], a["score"], Q.audit_result(a, S), a["majorNC"], a["minorNC"], a["next"] or "-"] for a in au], ["Date", "Type", "Score", "Result", "Major NC", "Minor NC", "Next audit"])
    key = "sup:" + r["code"]
    nt = st.session_state.notes.get(key, {})
    cm = st.text_area("SQE comment (your own note)", nt.get("comment", ""), key="cm_" + key)
    ac = st.text_area("Recommended action (your own note)", nt.get("action", ""), key="ac_" + key)
    if st.button("Save notes"):
        st.session_state.notes[key] = dict(comment=cm, action=ac, at=dt.datetime.now().strftime("%Y-%m-%d %H:%M"))
        persist()
        st.success("Saved. Notes are included in Export Excel.")


def page_insights():
    if not has_data():
        return empty_card()
    Fx, rows, cs, al = context()
    st.subheader("AI Quality Insights & Recommendations")
    st.info("No AI service is connected: this area runs on fixed KPI and alert rules applied to the filtered data (not a language model, not randomised). Nothing here is sent to anyone or approved automatically. "
            "FACT = measured from your data. HYPOTHESIS = only shown when the data shows a clear concentration, always unconfirmed. RECOMMENDATION = a proposed next step (owner and date are suggestions) that the SQE must review and approve. "
            "CAUTION = small-sample warning. Root cause is never stated without evidence in the data.")
    st.caption("Scope: " + filter_summary(Fx))
    for i in Q.insights(Fx):
        with st.expander(f"{i['q']}  —  risk: {i['risk']}", expanded=False):
            st.markdown(f"**FACT:** {i['finding']}")
            for s in i["support"]:
                st.markdown(f"- {s}")
            if i["hypothesis"] != "Not applicable.":
                st.markdown(f"**HYPOTHESIS:** {i['hypothesis']}")
            if i.get("caution"):
                st.warning("CAUTION: " + i["caution"])
            st.markdown(f"**RECOMMENDATION:** {i['action']}  \nProposed owner: **{i['owner']}** · Proposed target date: **{i['target']}** · _{i['status']}_")


def page_reports():
    if not has_data():
        return empty_card()
    ss = st.session_state
    kind = st.radio("Report", ["weekly", "monthly", "quarterly"], horizontal=True, format_func=str.capitalize)
    R = RP.build_report(ss.data, ss.flt, ss.S, TODAY, kind, ss.notes)
    st.subheader(R["title"])
    st.caption(f"Period {R['per']['from_']} to {R['per']['to']}" + ("  ·  SAMPLE DATA - not real" if R["sample"] else ""))
    st.markdown("**Conclusions (computed from the data):**")
    for c in R["conclusions"]:
        st.markdown("- " + c)
    cm = st.text_area("Management comment (saved with this report period, included in exports)", R["comment"], key="rc_" + R["key"])
    if st.button("Save comment"):
        ss.notes["report:" + R["key"]] = dict(comment=cm)
        persist()
        st.rerun()
    for s in R["sections"]:
        st.markdown(f"##### {s['title']}")
        if s.get("kpis"):
            kpi_row([(l, v, k, "") for l, v, k in s["kpis"]])
        if s.get("line"):
            ln = s["line"]
            combo_chart(ln["labels"], ln["values"], ln["target"])
        if s.get("pareto"):
            pareto_chart(s["pareto"])
        if s.get("table"):
            show_table(s["table"]["rows"], s["table"]["head"])
    R2 = RP.build_report(ss.data, ss.flt, ss.S, TODAY, kind, ss.notes)
    c1, c2 = st.columns(2)
    c1.download_button("Export PDF", X.report_pdf(R2), file_name=f"{kind}_report_{TODAY}.pdf", mime="application/pdf")
    c2.download_button("Export Excel", X.report_excel(R2), file_name=f"{kind}_report_{TODAY}.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def page_data():
    ss = st.session_state
    st.subheader("Import Excel")
    st.download_button("Download import template", X.template_bytes(), file_name="SQM_Input_Template.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    up = st.file_uploader("Excel file (sheets: Suppliers, Receiving, Defects, Cases, Audits)", type=["xlsx"])
    mode = st.radio("Mode", ["replace", "merge"], horizontal=True, format_func=lambda m: "Replace all data" if m == "replace" else "Merge (update same keys, add new)")
    if up is not None:
        rows, photos, ignored = X.read_workbook(up)
        res = Q.import_workbook(rows, ss.data if mode == "merge" else None, mode, TODAY)
        st.write("Rows accepted:", res["counts"])
        if ignored:
            st.caption("Ignored sheets (not recognised): " + ", ".join(ignored))
        if res["errors"]:
            st.error(f"{len(res['errors'])} error row(s) will be skipped (nothing is deleted from your file).")
            show_table([[e["sheet"], e["row"], e["msg"]] for e in res["errors"][:500]], ["Sheet", "Row", "Message"])
        if res["warnings"]:
            st.warning(f"{len(res['warnings'])} warning(s)")
            show_table([[e["sheet"], e["row"], e["msg"]] for e in res["warnings"][:200]], ["Sheet", "Row", "Message"])
        if st.button("Apply import", type="primary"):
            n = X.attach_photos(res["data"], photos)
            ss.data = res["data"]
            persist()
            st.success(f"Imported. {n} photo(s) attached (photos are kept for this session only).")
            st.rerun()
    st.divider()
    c1, c2 = st.columns(2)
    if c1.button("Load sample data (demo only)"):
        load_sample()
        st.rerun()
    if c2.button("Clear all data"):
        ss.data = Q.empty_data()
        store.wipe()
        st.rerun()
    st.divider()
    st.subheader("Targets, weights and rules")
    S = ss.S
    labels = dict(ppmTarget="PPM target", lotRejTarget="Lot rejection target %", defRateTarget="IQC defect rate target %", onTimeTarget="8D on-time target %", auditPass="Audit pass ≥", auditCond="Audit conditional ≥", dueSoonDays="Due soon (days)",
                  rcDays="Root cause expected within (days)", caDays="Corrective action expected within (days)", repeatDays="Repeat window (days)", bandA="PPM band A ≤", bandB="PPM band B ≤", bandC="PPM band C ≤", wPpm="Weight PPM", wLot="Weight lot rejection",
                  w8d="Weight 8D on-time", wAudit="Weight audit", gradeA="Grade A ≥", gradeB="Grade B ≥", gradeC="Grade C ≥", trendPct="Worsening trend threshold %", minLots="Minimum lots for reliable conclusions")
    cols = st.columns(3)
    new = {}
    for i, (k, l) in enumerate(labels.items()):
        new[k] = cols[i % 3].number_input(l, value=float(S[k]), key="set_" + k)
    if st.button("Save settings"):
        ss.S = {k: (int(v) if float(v).is_integer() else v) for k, v in new.items()}
        persist()
        st.success("Saved.")
    if st.button("Reset to defaults"):
        ss.S = dict(Q.DEF_SET)
        for k in labels:
            st.session_state.pop("set_" + k, None)
        persist()
        st.rerun()
    st.subheader("KPI definitions")
    show_table([["PPM", "Σ Defects.DefectQty ÷ Σ Receiving.ReceivedQty × 1,000,000"], ["IQC defect rate", "Σ IQCDefectQty ÷ Σ InspectedQty"], ["Lot rejection", "Rejected lots ÷ lots (AOD reported separately)"],
                ["8D on-time", "Closed on/before due date ÷ closed cases with a due date"], ["Component score", "100 if value ≤ target, else linear down to 0 at 4× target"], ["Scorecard", "Weighted average of available components (weights renormalised)"]], ["KPI", "Formula"])


# ----------------------------------------------------------------------------- main
def main():
    init()
    st.sidebar.title("SQM Dashboard")
    page = st.sidebar.radio("Menu", PAGES, key="page")
    if is_sample():
        st.sidebar.error("SAMPLE DATA - not real. Demo only, never saved.")
    if has_data():
        filter_bar()
    else:
        st.session_state.flt = st.session_state.get("flt") or dict(Q.DEF_FILTER)
    if is_sample():
        st.warning("SAMPLE DATA - generated for demonstration. Do not use these numbers for decisions.")
    st.title(page)
    dict(zip(PAGES, [page_overview, page_quality, page_scar, page_issues, page_supplier, page_insights, page_reports, page_data]))[page]()


main()
