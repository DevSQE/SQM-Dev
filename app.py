"""Supplier Quality Management dashboard - Streamlit version (same look and behaviour as the approved HTML version).
Run:  streamlit run app.py
"""
import datetime as dt
import io

import pandas as pd
import streamlit as st

from sqm import core as Q, reports as RP, excel_io as X, store, ui
from sqm.ui import C, cell, chip, esc, fx, kpi, level, link, n0, note, pill, table

st.set_page_config(page_title="Supplier Quality Management", layout="wide", initial_sidebar_state="expanded")
TODAY = dt.date.today().isoformat()
PAGES = dict(dash="Overview", perf="Quality Performance", cases="SCAR", issues="Issue Tracking", supplier="Supplier Detail", ai="AI Insights", reports="Reports", data="Data & Settings")
RANGES = dict(today="Today", week="This Week", month="This Month", lastMonth="Last Month", quarter="This Quarter", year="This Year", custom="Custom Date Range")
FSEL = dict(name="Supplier Name", part="Part Number", plant="Plant / Factory", commodity="Commodity", sqe="SQE Owner")
PG = 25  # rows per page in the long tables
CASE_PG = 10  # rows per page in the SCAR tracking table
REVIEW = ["Supplier PPM and its trend (last 3-6 months)", "Defect Rate (IQC defect rate and lot rejection)", "8D / SCAR / CAPA status: open cases, overdue cases, on-time closure rate",
          "Audit results and open findings (major / minor NC)", "Compare each KPI with its target", "Decide which suppliers are priority", "Write down the action, the owner and the due date for each priority supplier"]
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ss = st.session_state


# ----------------------------------------------------------------------------- state
def init():
    if "data" not in ss:
        d, s, n = store.load()
        ss.data = d or Q.empty_data()
        ss.S = {**Q.DEF_SET, **(s or {})}
        ss.notes = n or {}
    for k, v in dict(page="dash", sup="", flt=dict(Q.DEF_FILTER), ver=0, exp=None, log=None, perf=dict(sort="score", dir=1), cases=dict(chip="all", sel="", pg=0),
                     issues=dict(dim="type", drill=None, pg=0, sel="", v=0), rtype="monthly").items():
        ss.setdefault(k, v)


def persist():
    store.save(ss.data, ss.S, ss.notes)


def now():
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def is_sample():
    return bool(ss.data.get("meta", {}).get("sample"))


def defs_of(F):
    return getattr(F, "def")


def has_any(F):
    return bool(F.rec or defs_of(F) or F.cases or F.audits)


def context():
    """Filtered data and its KPIs; computed once per change of data, filter or settings."""
    sig = (ss.ver, tuple(sorted(ss.flt.items())), tuple(sorted(ss.S.items())), TODAY)
    if ss.get("ctx_sig") != sig:
        F = Q.apply_filters(ss.data, ss.flt, ss.S, TODAY)
        rows, cs = Q.supplier_rows(F), Q.case_stats(F)
        ss.ctx, ss.ctx_sig = (F, rows, cs, Q.alerts(F, rows, cs)), sig
    return ss.ctx


def set_data(d):
    ss.data = d
    ss.ver += 1
    ss.issues.update(drill=None, sel="", pg=0)
    ss.cases.update(sel="", pg=0)
    reset_filter()


def load_sample():
    set_data(Q.make_sample(TODAY))
    st.toast("Sample data loaded. All figures are SAMPLE DATA, not real results.")


def go_page(p):
    ss.page = p


# ----------------------------------------------------------------------------- clicks inside the HTML parts
def on_act(cmd, arg):
    I, K = ss.issues, ss.cases
    if cmd == "go":
        go_page(arg)
    elif cmd == "sup":
        ss.sup = arg
        go_page("supplier")
    elif cmd == "case":
        K.update(sel=arg, chip="all", pg=0)
        ss.case_q = ""
        go_page("cases")
    elif cmd == "chip":
        K.update(chip=arg, sel="", pg=0)
    elif cmd == "sort":
        P = ss.perf
        P.update(dir=-P["dir"]) if P["sort"] == arg else P.update(sort=arg, dir=1 if arg in ("name", "score") else -1)
    elif cmd == "dim":
        I.update(dim=arg, drill=None, pg=0, v=I["v"] + 1)
    elif cmd == "pg":
        I["pg"] = max(0, I["pg"] + int(arg))
    elif cmd == "cpg":
        K["pg"] = max(0, K["pg"] + int(arg))
    elif cmd == "drill":  # a row of the Top 5 table; the same row again clears the filter
        same = I["drill"] == (I["dim"], arg)
        I.update(drill=None if same else (I["dim"], arg), pg=0, sel="", v=I["v"] + 1)
    elif cmd == "undrill":
        I.update(drill=None, pg=0, v=I["v"] + 1)
    elif cmd == "defect":
        I["sel"] = arg
    elif cmd == "closecase":
        K["sel"] = ""
    elif cmd == "closedetail":
        I["sel"] = ""
    elif cmd == "rtype":
        ss.rtype = arg
    elif cmd == "rv":
        key, i = "review:" + TODAY[:7], int(arg)
        done = set((ss.notes.get(key) or {}).get("done", [])) ^ {i}
        ss.notes[key] = dict(done=sorted(done), at=now())
        persist()


def html(markup, key, **kw):
    ui.html(markup, key, on_act, **kw)


# ----------------------------------------------------------------------------- frame: menu, title, filters, exports
def reset_filter():
    ss.flt = dict(Q.DEF_FILTER)
    ss.f_range = ss.flt["range"]
    for k in FSEL:
        ss["f_" + k] = []


def filter_changed(k):
    if k == "range" and ss.f_range == "custom":
        return  # applied with the Apply Filter button, once both dates are set
    ss.flt[k] = ss.f_range if k == "range" else tuple(ss["f_" + k])
    ss.issues["pg"] = ss.cases["pg"] = 0


def apply_filter():
    if ss.f_range == "custom":
        a, b = ss.get("f_from"), ss.get("f_to")
        if not a or not b:
            return st.toast("Custom Date Range needs both From and To dates.", icon="⚠️")
        if a > b:
            return st.toast("From date must be on or before To date.", icon="⚠️")
        ss.flt.update(range="custom", from_=a.isoformat(), to=b.isoformat())
    ss.issues["pg"] = ss.cases["pg"] = 0
    st.toast("Filter applied.")


def filter_text():
    r = Q.resolve_range(ss.flt, TODAY)
    return " | ".join([f"{r['from_']} to {r['to']}"] + [f"{l}: {', '.join(ss.flt[k])}" for k, l in FSEL.items() if ss.flt[k]])


def frame():
    """Draws everything around the page. Returns the slot of the export buttons (filled after the page is known)."""
    with st.sidebar:
        nav = "".join(f'<button class="nav{" on" if k == ss.page else ""}" data-act="go:{k}">{esc(l)}</button>' for k, l in PAGES.items())
        html('<div class="brand">Supplier Quality<br>Management<small>SQE Dashboard</small></div><nav>' + nav + "</nav>", "nav", top=ss.page)
    badge = '<span class="badge">SAMPLE DATA</span>' if is_sample() else ""
    banner = '<div id="sampleBanner"><b>SAMPLE DATA:</b> the numbers shown are generated demo data, not real results. Use Import Excel to load your own data (the sample is then removed).</div>' if is_sample() else ""
    ui.static(f'<div class="topbar"><span class="ttl">{esc(PAGES.get(ss.page, "Alerts"))}</span>{badge}</div>')
    if banner:
        ui.static(banner)
    if ss.page == "data":
        return None
    opts = Q.filter_options(ss.data)
    with st.container(key="filters"):
        with st.container(key="fgrid"):
            ss.setdefault("f_range", ss.flt["range"])
            st.selectbox("Date Range", list(RANGES), format_func=RANGES.get, key="f_range", on_change=filter_changed, args=("range",))
            if ss.f_range == "custom":
                r = Q.resolve_range(ss.flt, TODAY)
                ss.setdefault("f_from", dt.date.fromisoformat(r["from_"]))
                ss.setdefault("f_to", dt.date.fromisoformat(r["to"]))
                st.date_input("From", key="f_from", format="YYYY-MM-DD")
                st.date_input("To", key="f_to", format="YYYY-MM-DD")
            for k, l in FSEL.items():
                ss.flt[k] = tuple(v for v in ss.flt[k] if v in opts[k])
                ss["f_" + k] = list(ss.flt[k])
                st.multiselect(l, opts[k], key="f_" + k, placeholder="All", on_change=filter_changed, args=(k,))
        with st.container(horizontal=True, gap="small", vertical_alignment="center"):
            if st.button("Import Excel", type="primary", key="imp_top"):
                import_dialog()
            st.button("Apply Filter", type="primary", on_click=apply_filter)
            st.button("Reset Filter", on_click=reset_filter)
            r = Q.resolve_range(ss.flt, TODAY)
            st.html(f'<span class="rl">Period: <b>{r["from_"]} to {r["to"]}</b></span>', width="stretch")
            return st.container(horizontal=True, gap="small", width="content")


def set_export(name, heads, rows):
    ss.exp = (name, heads, rows)


@st.dialog("Export Data - preview", width="large")
def export_dialog(name, heads, rows):
    """Shows what will be in the CSV; the file is only downloaded from the button here."""
    file = f"SQM_{name}_{TODAY}.csv"
    st.write(f"**{file}**: {len(rows):,} rows, {len(heads)} columns. Filters: {filter_text()}")
    df = pd.DataFrame(rows, columns=heads)
    st.dataframe(df.astype(str).replace({"None": ""}), hide_index=True, height=420)
    st.download_button("Download CSV", lambda: df.to_csv(index=False).encode("utf-8-sig"), file_name=file, mime="text/csv", type="primary", on_click="ignore")


@st.dialog("Export PDF - preview", width="large")
def pdf_dialog(data):
    """Shows the pages of the report; the file is only downloaded from the button here."""
    file = f"SQM_report_{TODAY}.pdf"
    pages = X.pdf_pages(data)
    st.write(f"**{file}**: {pages} page(s). Filters: {filter_text()}")
    st.download_button("Download PDF", data, file_name=file, mime="application/pdf", type="primary", on_click="ignore")
    n = st.number_input("Page", 1, pages, key="pdf_page") if pages > 1 else 1
    st.image(X.pdf_page_image(data, n - 1), width="stretch")


def export_buttons(slot):
    if slot is None:
        return
    data, S, notes, flt, exp, sample = ss.data, ss.S, ss.notes, dict(ss.flt), ss.exp, is_sample()
    empty = not has_any(context()[0])
    F, rows, cs, al = context()

    # built only when the button is clicked
    def excel():
        return X.export_full_excel(F, rows, cs, al, Q.insights(F), notes, sample)
    with slot:
        preview = st.button("Export Data", disabled=empty or not exp, help="Preview the table of this page, then download it as CSV")
        show_pdf = st.button("Export PDF", disabled=empty, help="Preview the report, then download it")
        st.download_button("Export Excel", excel, file_name=f"SQM_export_{TODAY}.xlsx", mime=XLSX_MIME, disabled=empty, on_click="ignore")
    if preview:
        export_dialog(*exp)
    if show_pdf:
        ss.pop("pdf_page", None)
        with st.spinner("Building the PDF..."):
            built = X.report_pdf(RP.build_report(data, flt, S, TODAY, "custom", notes))
        pdf_dialog(built)


# ----------------------------------------------------------------------------- import / clear dialogs
@st.dialog("Import Excel", width="large")
def import_dialog():
    up = st.file_uploader("Excel file: the import template (sheets Suppliers, Receiving, Defects, Cases, Audits, any subset) or the SUPPLIER ISSUE COLLECT DATA FORM", type=["xlsx"])
    if up is None:
        return
    sig = (up.name, up.size, up.file_id)
    if ss.get("imp_sig") != sig:
        try:
            ss.imp, ss.imp_sig = X.read_workbook(io.BytesIO(up.getvalue())), sig
        except Exception as e:
            return st.error(f"Could not read this file: {e}")
    book = ss.imp
    rows, photos, ignored = book["rows"], book["photos"], book["ignored"]
    if not rows:
        return st.error("No recognizable sheets. Expected: Suppliers, Receiving, Defects, Cases, Audits (download the template on the Data & Settings page), or the SUPPLIER ISSUE COLLECT DATA FORM.")
    fresh = is_sample() or not ss.data["suppliers"]
    mode = st.radio("Import mode", ["replace", "merge"], index=0 if fresh else 1, format_func=dict(replace="Replace all data", merge="Merge (update rows with the same key, add new rows)").get)
    res = Q.import_workbook(rows, ss.data if mode == "merge" else None, mode, TODAY)
    res["errors"], res["warnings"] = book["errors"] + res["errors"], book["warnings"] + res["warnings"]
    total = sum(res["counts"].values())
    msg = lambda a, n: '<ul class="elist">' + "".join(f"<li>{esc(e['sheet'])}{' row ' + str(e['row']) if e['row'] else ''}: {esc(e['msg'])}</li>" for e in a[:n]) + (f"<li>... and {len(a) - n} more</li>" if len(a) > n else "") + "</ul>"
    ui.static(ui.kgrid(*[kpi(Q.KEYS.get(k, k), n0(v), "valid rows") for k, v in res["counts"].items()])
              + (f'<p class="bad"><b>{len(res["errors"])} row(s) rejected</b> (invalid rows are skipped, valid rows are imported)</p>{msg(res["errors"], 40)}' if res["errors"] else '<p class="good">No validation errors.</p>')
              + (f'<p class="warn"><b>{len(res["warnings"])} warning(s)</b></p>{msg(res["warnings"], 15)}' if res["warnings"] else "")
              + (note("Ignored sheets (not recognised): " + esc(", ".join(ignored))) if ignored else ""))
    if st.button("Apply import", type="primary", disabled=not total):
        X.attach_photos(res["data"], photos)
        set_data_later(res["data"])
        ss.log = dict(file=up.name, errors=res["errors"], warnings=res["warnings"], at=now())
        ss.pop("imp", None), ss.pop("imp_sig", None)
        st.rerun()


def set_data_later(d):
    """Widget values can't be changed after the widgets are drawn, so new data is put in place at the start of the next run."""
    ss.pending = d


@st.dialog("Clear all data?")
def clear_dialog():
    st.write("This removes all imported data, added photos, SQE notes and report comments. Keep your source Excel file.")
    if st.button("Clear everything", key="clear_yes"):
        ss.notes, ss.log = {}, None
        store.wipe()
        set_data_later(Q.empty_data())
        st.rerun()


def take_pending():
    if "pending" in ss:
        set_data(ss.pop("pending"))
        persist()
        st.toast("Import complete." if ss.log else "All data cleared.")


# ----------------------------------------------------------------------------- shared pieces
def empty_all():
    with ui.widget_card("empty", ""):
        ui.static('<div class="empty" style="padding:12px"><b>No data loaded.</b><br>Nothing is shown or calculated until you import your data.</div>')
        with st.container(horizontal=True, horizontal_alignment="center"):
            if st.button("Import Excel", type="primary", key="imp_empty"):
                import_dialog()
            template_button("tpl_empty")
            st.button("Load sample data (demo only)", on_click=load_sample, key="sample_empty")


def template_button(key):
    st.download_button("Download import template", X.template_bytes, file_name="SQM_import_template.xlsx", mime=XLSX_MIME, key=key, on_click="ignore")


def no_data(msg="No data for the selected period and filters."):
    ui.static(f'<div class="card empty-card">{esc(msg)}</div>')


def period(F):
    return f"{F.range['from_']} to {F.range['to']}"


def r0(v):
    return None if v is None else Q.jsround(v)


def state_cls(c):
    return {"closed-ontime": "g", "overdue": "r", "duesoon": "a"}.get(c["st"]["state"], "x")


def scar_cell(c):
    """SCAR status exactly as written in the imported file; the app's own status when the file has none."""
    t = c.get("scar")
    if not t:
        return cell(c["st"]["label"], state_cls(c))
    low = t.lower()
    return cell(t, "r" if "overdue" in low else "a" if "late" in low or "expiry" in low else "g" if "on schedule" in low else "x")


def ppm_cell(v):
    return "-" if v is None else cell(n0(v), level(v, ss.S["ppmTarget"]))


def rej_cell(v):
    return "-" if v is None else cell(f"{v:.1f}", level(v, ss.S["lotRejTarget"]))


def lar_cell(lot_rej):
    return "-" if lot_rej is None else cell(f"{100 - lot_rej:.2f}", level(lot_rej, ss.S["lotRejTarget"]))


def name_cell(r):
    return link(r["code"], r["name"]) + (" " + chip("small sample", "a") if r["small"] else "")


def sup_name(F, code):
    return F.sup_map.get(code, {}).get("name", code)


def pager_html(cmd, pg, pages, n):
    off = lambda x: " disabled" if x else ""
    return f'<div class="pager"><button class="btn sm" data-act="{cmd}:-1"{off(pg <= 0)}>Previous</button><span>Page {pg + 1} of {pages} ({n} rows)</span><button class="btn sm" data-act="{cmd}:1"{off(pg >= pages - 1)}>Next</button></div>'


def is_repeat(c):
    return c["repeatFlag"] or c["repeat"] == "Yes"


# ----------------------------------------------------------------------------- Overview
def review_card():
    mo = TODAY[:7]
    done = (ss.notes.get("review:" + mo) or {}).get("done", [])
    prev = Q.add_months_start(TODAY, -1)[:7]
    boxes = "".join(f'<label class="ck"><input type="checkbox" data-act="rv:{i}"{" checked" if i in done else ""}><span>{i + 1}. {esc(t)}</span></label>' for i, t in enumerate(REVIEW))
    html(ui.card("Monthly SQE KPI Review - reminder", f"{len(done)} / {len(REVIEW)} done for {mo}",
                 f'<div class="note" style="margin:0 0 6px">A reminder for you to do the review yourself (suggested period: {prev}). Ticking a box only records your own progress; this page does not review anything for you.</div><div class="chk">{boxes}</div>', "review"), "review")


def page_dash():
    review_card()
    F, rows, cs, al = context()
    if not has_any(F):
        return empty_all()
    S, lm = ss.S, Q.lot_metrics(F.rec)
    dq = Q.defect_qty(F.data, F.rec, defs_of(F))
    ce = Q.from_ce(F.data)
    ppm = Q.ppm_of(dq, lm["recQty"])
    hi, wd, auds = sum(r["risk"] == "High" for r in rows), sum(r["hasData"] for r in rows), [r for r in rows if r["au"]]
    avg = sum(r["au"]["score"] for r in auds) / len(auds) if auds else None
    html(ui.kgrid(
        kpi("Overall PPM", n0(ppm), f"Target ≤ {S['ppmTarget']} | {n0(dq)} {'CE' if ce else 'defect'} pcs", level(ppm, S["ppmTarget"])),
        kpi("IQC Defect Rate", fx(lm["defRate"], 2, "%"), f"Target ≤ {S['defRateTarget']}%", level(lm["defRate"], S["defRateTarget"])),
        kpi("Lot Rejection Rate", fx(lm["lotRej"], 1, "%"), f"{lm['rej']} of {lm['lots']} lots | target ≤ {S['lotRejTarget']}%", level(lm["lotRej"], S["lotRejTarget"])),
        kpi("AOD Lots", fx(lm["aodRate"], 1, "%"), "not in the receiving data" if ce else f"{lm['aod']} lots accepted on deviation"),
        kpi("Open 8D / SCAR", cs["open"], f"{cs['dueSoon']} due within {S['dueSoonDays']} days", ("a" if cs["dueSoon"] else "g") if cs["open"] else "x", "go:cases"),
        kpi("Overdue 8D", cs["overdue"], "Past response due date", ("r" if cs["overdue"] else "g") if cs["total"] else "x", "go:cases"),
        kpi("8D On-time Closure", fx(cs["onTimeRate"], 0, "%"), f"Target ≥ {S['onTimeTarget']}% | n={cs['onTimeN']}", level(cs["onTimeRate"], S["onTimeTarget"], True)),
        kpi("High-risk Suppliers", hi, f"of {wd} suppliers with data", ("r" if hi else "g") if wd else "x"),
        kpi("Avg Audit Score", fx(avg, 0), f"{len(auds)} suppliers audited | pass ≥ {S['auditPass']}", "x" if avg is None else "g" if avg >= S["auditPass"] else "a" if avg >= S["auditCond"] else "r")), "dash_kpi")
    s, lab = Q.series(F), [b["label"] for b in Q.series(F)]
    a, b = st.columns(2)
    with a, ui.widget_card("ppm", "PPM Trend", f"PPM = {'CE' if ce else 'defect'} pcs / received pcs x 1,000,000 | {period(F)}", f"Red dashed line = target {S['ppmTarget']} PPM. Periods without receiving are blank."):
        ui.ppm_chart("c_ppm", lab, [r0(x["ppm"]) for x in s], S["ppmTarget"])
    with b, ui.widget_card("dr", "IQC Defect Rate and Lot Rejection Rate", "Percent (%) by period", "Defect rate = IQC defects / inspected qty. Lot rejection = rejected lots / lots received."):
        ui.chart("c_dr", lab, [dict(name="IQC defect rate %", color=C["navy2"], data=[None if x["defRate"] is None else round(x["defRate"], 2) for x in s], fmt=lambda v: f"{v:.2f}"),
                               dict(name="Lot rejection %", color=C["red"], axis=2, data=[None if x["lotRej"] is None else round(x["lotRej"], 1) for x in s], fmt=lambda v: f"{v:.1f}")], unit="Defect rate %", unit2="Lot rejection %", height=270)
    top = sorted([r for r in rows if r["ppm"] is not None], key=lambda r: -r["ppm"])[:10]
    pt = Q.pareto(F, "type")
    a, b, c = st.columns([1.2, .8, 1.2])
    with a, ui.widget_card("top", "Top Suppliers by PPM", "PPM, highest first (max 10)", f"Red dashed line = target {S['ppmTarget']}."):
        ui.chart("c_top", [r["name"] for r in top], [dict(name="PPM", type="bar", color=C["navy2"], data=[r0(r["ppm"]) for r in top])], unit="PPM", target=S["ppmTarget"], height=280)
    with b, ui.widget_card("pie", "Lot Disposition", "Lots (count and %)", "Accepted / Rejected / Accepted on deviation (AOD)."):
        ui.donut("c_pie", ["Accepted", "Rejected", "AOD"], [lm["acc"], lm["rej"], lm["aod"]], [C["green"], C["red"], C["amber"]], 280)

    def drill(i):
        ss.issues.update(dim="type", drill=("type", pt["rows"][i]["label"]), pg=0)
        go_page("issues")
    with c, ui.widget_card("par", "Defect Pareto by Type", "Defect qty (pcs) and cumulative %", f"Largest: {esc(pt['rows'][0]['label'])} ({pt['rows'][0]['pct']:.1f}%). Top 5 = {pt['top5Share']:.0f}% of defects. Click a bar to see its records." if pt["rows"] else "No defects in period."):
        ui.pareto_chart("c_par", pt, drill)
    order = dict(High=0, Medium=1, Low=2)
    rk = sorted(rows, key=lambda r: (order.get(r["risk"], 3), -(r["ppm"] or 0)))
    a, b = st.columns([1.6, 1])
    with a:
        html(ui.card("Supplier Risk Overview", "Click a supplier for details", table(["Supplier", "PPM", "Lot rej %", "Open 8D", "Overdue", "Score", "Risk", "Main reasons"], [
            [name_cell(r), ppm_cell(r["ppm"]), rej_cell(r["lm"]["lotRej"]), r["open"], cell(r["overdue"], "r") if r["overdue"] else 0, "-" if r["score"] is None else f"{n0(r['score'])} {ui.grade_chip(r['grade'])}", ui.risk_chip(r["risk"]),
             f'<span class="small">{esc("; ".join(r["reasons"][:2]) or ("No issue" if r["hasData"] else "No data"))}</span>'] for r in rk], (1, 2, 3, 4))), "dash_risk")
    with b:
        n = lambda sev: sum(x["sev"] == sev for x in al)
        html(ui.card("Highlight", f"{n('red')} red, {n('amber')} amber alerts", (ui.alert_list(al[:9], alert_act) + (note(f'<a class="lnk" data-act="go:alerts">All {len(al)} alerts</a>') if len(al) > 9 else "")) if al else '<div class="empty">No alerts at the current targets.</div>'), "dash_al")
    html(ui.card("AI Quality Insights (preview)", "Rule-based analysis of the filtered data", "".join(f'<div class="insl"><span class="q">{esc(i["q"])}</span> {ui.risk_chip(i["risk"])}<div>{esc(i["finding"])}</div></div>' for i in Q.insights(F)[:3]) + note('<a class="lnk" data-act="go:ai">Open all 9 insights</a>')), "dash_ins")
    set_export("supplier_risk", ["Supplier", "Code", "PPM", "Lot rejection %", "Open 8D", "Overdue 8D", "Score", "Grade", "Risk", "Reasons"],
               [[r["name"], r["code"], r0(r["ppm"]), fx(r["lm"]["lotRej"]), r["open"], r["overdue"], r0(r["score"]), r["grade"], r["risk"], "; ".join(r["reasons"])] for r in rk])


def alert_act(a):
    return "sup:" + a["sup"] if a.get("sup") else "go:" + a["page"] if a.get("page") in PAGES else None


def page_alerts():
    al = context()[3]
    set_export("alerts", ["Severity", "Category", "Alert"], [[a["sev"], a["cat"], a["text"]] for a in al])
    html(ui.card("All Alerts", "Red = needs action now, amber = warning", ui.alert_list(al, alert_act) if al else '<div class="empty">No alerts.</div>'), "alerts")


# ----------------------------------------------------------------------------- Quality Performance
def rate_card(F, rows, lar=False):
    """DPPM (or LAR) per period, by commodity and supplier."""
    groups = {}
    for r in rows:
        if r["hasData"]:
            groups.setdefault(r["commodity"] or "(No commodity)", []).append(r)
    S, ce = ss.S, Q.from_ce(F.data)
    pick = (lambda m: None if m["lotRej"] is None else 100 - m["lotRej"]) if lar else (lambda m: m["ppm"])
    show = (lambda v: "-" if v is None else cell(f"{v:.2f}", level(100 - v, S["lotRejTarget"]))) if lar else ppm_cell
    raw = (lambda v: fx(v, 2)) if lar else r0

    def line(codes):
        rec = [x for x in F.rec if x["supplier"] in codes]
        de = [x for x in defs_of(F) if x["supplier"] in codes]
        total = Q.lot_metrics(rec)
        total["ppm"] = Q.ppm_of(Q.defect_qty(F.data, rec, de), total["recQty"])
        return Q.series(F, rec, de), pick(total)
    tot, _ = line({r["code"] for r in rows})
    keep = [i for i, b in enumerate(tot) if pick(b) is not None]  # periods without receiving are hidden
    heads, body, exp = ["Commodity / Supplier", *[tot[i]["label"] for i in keep], "Period"], [], []

    def add(label, text, codes):
        s, p = line(codes)
        body.append([label, *[show(pick(s[i])) for i in keep], f"<b>{show(p)}</b>"])
        exp.append([text, *[raw(pick(s[i])) for i in keep], raw(p)])
    add("<b>All suppliers</b>", "All suppliers", {r["code"] for r in rows})
    for g in sorted(groups):
        add(f"<b>{esc(g)}</b>", g, {r["code"] for r in groups[g]})
        for r in groups[g]:
            add(f'<span class="ind">{esc(r["name"])}</span>', r["name"], {r["code"]})
    if lar:
        title, sub, legend = "LAR by Commodity and Supplier", f"Lot acceptance rate % per period | target ≥ {100 - S['lotRejTarget']:g}%", '<span class="cell g">≥ target</span> <span class="cell a">rejection ≤ 2x target</span> <span class="cell r">below that</span> <span class="na">-</span> no receiving lots'
    else:
        title, sub, legend = "DPPM by Commodity and Supplier", f"{'CE qty / Receiving qty' if ce else 'PPM'} per period | colors vs target {S['ppmTarget']}", '<span class="cell g">≤ target</span> <span class="cell a">≤ 2x target</span> <span class="cell r">&gt; 2x target</span> <span class="na">-</span> no receiving'
    ui.static(ui.card(title, sub + " | periods with no receiving are hidden", table(heads, body, range(1, len(heads)), "dppm") + note(legend)))


def page_perf():
    F, rows, cs, al = context()
    if not has_any(F):
        return empty_all()
    # with the "DPPM and LAR" sheet, this page is about the suppliers that have receiving data there
    S, s, vis = ss.S, Q.series(F), [r for r in rows if (r["lm"]["lots"] or r["lm"]["recQty"] if Q.from_ce(F.data) else r["hasData"])]
    cnt = {g: sum(r["grade"] == g for r in vis) for g in "ABCD"}
    above = sum(r["ppm"] is not None and r["ppm"] > S["ppmTarget"] for r in vis)
    sub = dict(A=f"score ≥ {S['gradeA']}", B=f"score ≥ {S['gradeB']}", C=f"score ≥ {S['gradeC']}", D=f"score < {S['gradeC']}")
    ce, lm = Q.from_ce(F.data), Q.lot_metrics(F.rec)
    ppm = Q.ppm_of(Q.defect_qty(F.data, F.rec, defs_of(F)), lm["recQty"])
    lar = None if lm["lotRej"] is None else 100 - lm["lotRej"]
    qty_name, dp = "CE qty" if ce else "Defect pcs", "DPPM" if ce else "PPM"
    ui.static(ui.kgrid(kpi("DPPM", n0(ppm), f"{'CE qty / Receiving qty' if ce else 'defect pcs / received pcs'} | target ≤ {S['ppmTarget']}", level(ppm, S["ppmTarget"])),
                       kpi("LAR", fx(lar, 2, "%"), f"{lm['lots'] - lm['rej']:,} of {lm['lots']:,} lots accepted | target ≥ {100 - S['lotRejTarget']:g}%", level(lm["lotRej"], S["lotRejTarget"])),
                       kpi("Suppliers in scope", len(vis), "with data in period"), kpi(f"Above {dp} target", above, f"target {S['ppmTarget']} {dp}", ("a" if above else "g") if vis else "x"),
                       *[kpi("Grade " + g, cnt[g], sub[g], "r" if g == "D" and cnt[g] else "a" if g == "C" and cnt[g] else "g" if vis else "x") for g in "ABCD"],
                       kpi("No score", sum(r["score"] is None for r in vis), "insufficient data")))
    with ui.widget_card("combo", f"{qty_name} and {dp}", f"Bars: {qty_name} (left axis) | Line: {dp} (right axis) | {period(F)}", f"Red dashed line = {dp} target {S['ppmTarget']} (right axis)."):
        ui.chart("c_combo", [b["label"] for b in s], [dict(name=f"{qty_name}", type="bar", color=C["blue2"], data=[None if ce and not (b["lots"] or b["recQty"]) else b["defQty"] for b in s], fmt=(lambda v: "") if ce else n0), dict(name=dp, axis=2, color=C["navy"], data=[r0(b["ppm"]) for b in s])],
                 unit=qty_name, unit2=dp, target=S["ppmTarget"], target_axis=2, target_label=f"{dp} target {S['ppmTarget']}", height=300)
    lars = [None if b["lotRej"] is None else round(100 - b["lotRej"], 2) for b in s]
    with ui.widget_card("lar", "LAR Trend", f"LAR = accepted lots / receiving lots | {period(F)}", f"Red dashed line = LAR target {100 - S['lotRejTarget']:g}%. Periods without receiving are blank."):
        ui.chart("c_lar", [b["label"] for b in s], [dict(name="LAR %", color=C["navy2"], data=lars, fmt=lambda v: f"{v:.2f}")], unit="LAR %", target=100 - S["lotRejTarget"], target_label=f"Target {100 - S['lotRejTarget']:g}%", height=260)
    rate_card(F, vis)
    rate_card(F, vis, lar=True)
    low = lambda v: -1 if v is None else v
    by = dict(name=lambda r: r["name"].lower(), qty=lambda r: r["lm"]["recQty"], defects=lambda r: r["defQty"], ppm=lambda r: low(r["ppm"]), lot=lambda r: low(r["lm"]["lotRej"]), lots=lambda r: r["lm"]["lots"], rej=lambda r: r["lm"]["rej"], lar=lambda r: -1 if r["lm"]["lotRej"] is None else 100 - r["lm"]["lotRej"], d8=lambda r: low(r["onTime"]),
              audit=lambda r: r["au"]["score"] if r["au"] else -1, score=lambda r: 1e9 if r["score"] is None else r["score"])
    ranked = sorted(vis, key=by[ss.perf["sort"]], reverse=ss.perf["dir"] < 0)
    ytd = "Receiving YTD (pcs)" if ss.flt["range"] == "year" else "Receiving (pcs, period)"
    au_cell = lambda r: cell(r["au"]["score"], ui.result_cls(r["auRes"])) if r["au"] else "-"
    html(ui.card("Supplier Ranking", f"Click a column header to sort | grade A-D from scorecard, {dp} band from {dp} only (A ≤ {S['bandA']}, B ≤ {S['bandB']}, C ≤ {S['bandC']})", table(
        ["Rank", ("Supplier", "name"), (ytd, "qty"), (qty_name, "defects"), (dp, "ppm"), f"{dp} band", ("Lots", "lots"), ("Reject lots", "rej"), ("LAR %", "lar"), ("8D on-time %", "d8"), ("Audit", "audit"), ("Score", "score"), "Grade", "Risk"],
        [[i, name_cell(r), n0(r["lm"]["recQty"]), n0(r["defQty"]), ppm_cell(r["ppm"]), ui.grade_chip(r["band"]), n0(r["lm"]["lots"]), n0(r["lm"]["rej"]), lar_cell(r["lm"]["lotRej"]), "-" if r["onTime"] is None else cell(f"{r['onTime']:.0f}", level(r["onTime"], S["onTimeTarget"], True)), au_cell(r),
          f"<b>{n0(r['score'])}</b>", ui.grade_chip(r["grade"]), ui.risk_chip(r["risk"])] for i, r in enumerate(ranked, 1)], (0, 2, 3, 4, 6, 7, 8, 9, 10, 11))), "perf_rank")
    sc = lambda v: '<span class="na">n/a</span>' if v is None else cell(n0(v), "g" if v >= 90 else "a" if v >= 70 else "r")
    html(ui.card("Supplier Scorecard Components", "Component score 0-100 (100 = on target). Weights are editable in Data &amp; Settings; missing components are excluded and weights renormalized.", table(
        ["Supplier", f"PPM score ({S['wPpm']}%)", f"Lot rejection score ({S['wLot']}%)", f"8D on-time score ({S['w8d']}%)", f"Audit score ({S['wAudit']}%)", "Total", "Grade"],
        [[link(r["code"], r["name"]), *[sc(r["comps"][k]) for k in ("ppm", "lot", "d8", "audit")], f"<b>{n0(r['score'])}</b>", ui.grade_chip(r["grade"])] for r in ranked], (1, 2, 3, 4, 5))), "perf_score")
    late = lambda d: "-" if not d else cell(d + " (overdue)", "a") if d < TODAY else d
    html(ui.card("Supplier Audit Performance", f"Latest audit up to {F.range['to']} | pass ≥ {S['auditPass']}, conditional ≥ {S['auditCond']}", table(["Supplier", "Last audit", "Type", "Score", "Result", "Major NC", "Minor NC", "Next audit"],
         [[link(r["code"], r["name"]), r["au"]["date"], esc(r["au"]["type"] or "-"), au_cell(r), chip(r["auRes"], ui.result_cls(r["auRes"])), n0(r["au"]["majorNC"] or 0), n0(r["au"]["minorNC"] or 0), late(r["au"]["next"])]
          for r in sorted([r for r in vis if r["au"]], key=lambda r: r["au"]["score"])], (3, 5, 6))), "perf_audit")
    set_export("supplier_ranking", ["Rank", "Supplier", "Code", ytd, qty_name, dp, f"{dp} band", "Receiving lots", "Reject lots", "LAR %", "8D on-time %", "Audit score", "Score", "Grade", "Risk"],
               [[i, r["name"], r["code"], r["lm"]["recQty"], r["defQty"], r0(r["ppm"]), r["band"], r["lm"]["lots"], r["lm"]["rej"], "" if r["lm"]["lotRej"] is None else round(100 - r["lm"]["lotRej"], 2), fx(r["onTime"], 0), r["au"]["score"] if r["au"] else "", r0(r["score"]), r["grade"], r["risk"]] for i, r in enumerate(ranked, 1)])


# ----------------------------------------------------------------------------- SCAR
CHIPS = dict(all="All", open="Open", closed="Closed", overdue="Overdue", duesoon="Due soon", repeat="Repeat defect", flag="Has alert")
STATE_ORDER = dict(overdue=0, duesoon=1, pending=2, replied=2)


def case_match(F, c, q):
    k = ss.cases["chip"]
    ok = dict(all=True, open=c["status"] == "Open", closed=c["status"] == "Closed", overdue=c["st"]["state"] == "overdue", duesoon=c["st"]["state"] == "duesoon", repeat=is_repeat(c), flag=bool(c["flags"]))[k]
    return ok and q.lower() in " ".join([c["no"], c["part"], c["problem"], c["defType"], sup_name(F, c["supplier"])]).lower()


def page_cases():
    F, rows, cs, al = context()
    if not cs["total"]:
        return no_data("No 8D / SCAR / CAPA cases in the selected period and filters.") if has_any(F) else empty_all()
    S, K = ss.S, ss.cases
    ui.static(ui.kgrid(kpi("Total 8D", cs["total"], "cases active in period"), kpi("Open", cs["open"], f"{cs['dueSoon']} due soon", "a" if cs["open"] else "g"), kpi("Closed", cs["closed"], "", "g"),
                       kpi("Overdue", cs["overdue"], "past due date", "r" if cs["overdue"] else "g"), kpi("On-time Closure Rate", fx(cs["onTimeRate"], 0, "%"), f"Target ≥ {S['onTimeTarget']}% | n={cs['onTimeN']}", level(cs["onTimeRate"], S["onTimeTarget"], True)),
                       kpi("Avg Closure Days", fx(cs["avgClosure"], 0), "issue to actual closure"), kpi("Repeat Defect Cases", cs["repeat"], f"same supplier/part/defect within {S['repeatDays']} d", "r" if cs["repeat"] else "g")))
    states = [sum(c["st"]["state"] == x for c in cs["rows"]) for x in ("closed-ontime", "closed-late", "pending", "replied", "duesoon", "overdue")]
    nz = lambda v: str(v) if v else ""

    def count_by(fn):
        """{group: [open, closed]}, most cases first."""
        by = {}
        for c in cs["rows"]:
            by.setdefault(fn(c), [0, 0])[c["status"] != "Open"] += 1
        return dict(sorted(by.items(), key=lambda x: -sum(x[1])))

    def case_bars(key, by, top, label_len=14):
        names = list(by)[:top]
        ui.chart(key, names, [dict(name="Open", type="bar", color=C["amber"], data=[by[n][0] for n in names], fmt=nz), dict(name="Closed", type="bar", color=C["blue2"], data=[by[n][1] for n in names], fmt=nz)], unit="Cases", stacked=True, height=280, label_len=label_len)
    by_sup, by_sqe, by_com = count_by(lambda c: sup_name(F, c["supplier"])), count_by(lambda c: Q.sqe_of(c, F.sup_map) or "(No SQE)"), count_by(lambda c: F.sup_map[c["supplier"]]["commodity"] or "(No commodity)")
    a, b = st.columns(2)
    with a, ui.widget_card("st", "Case Status", "Cases (count and %)", "Green closed on time, gray closed late / on track, yellow due soon, red overdue."):
        ui.donut("c_st", ["Closed on time", "Closed late", "Open - on track", "Replied, not closed", "Due soon", "Overdue"], states, [C["green"], C["gray"], "#B8C2D0", C["blue2"], C["amber"], C["red"]])
    with b, ui.widget_card("bysup", "Cases by Supplier", "Cases (max 10 suppliers)", "Stacked: open and closed cases."):
        case_bars("c_bysup", by_sup, 10)
    rest = list(by_sqe.values())[15:]
    with ui.widget_card("bysqe", "Cases by SQE Owner", f"Cases ({min(15, len(by_sqe))} of {len(by_sqe)} SQE owners)", "Responsible SQE of each case." + (f" Not shown: {len(rest)} SQE owners with {sum(map(sum, rest))} cases in total; select them in the SQE Owner filter." if rest else "")):
        case_bars("c_bysqe", by_sqe, 15, 24)
    a, b = st.columns(2)
    with a, ui.widget_card("bycom", "Cases by Commodity", "Cases", "Commodity of the supplier, the same as in the Commodity filter."):
        case_bars("c_bycom", by_com, 10)
    top5 = {n: sum(v) for n, v in list(by_sup.items())[:5]}
    with b, ui.widget_card("top5", "Top 5 Suppliers by Number of SCAR", "SCAR (count and % of all)", f"Top 5 = {Q.jsround(sum(top5.values()) / cs['total'] * 100)}% of {cs['total']} cases. Cancelled cases are not counted."):
        ui.hbar("c_top5", list(top5), list(top5.values()), cs["total"])
    alc = [a for a in al if a.get("page") == "cases"]
    if alc:
        more = f'<div class="note">... and {len(alc) - 12} more</div>' if len(alc) > 12 else ""
        html(ui.card("Case Alerts", str(len(alc)), ui.alert_list(alc[:12], lambda a: "case:" + a["no"] if a.get("no") else None) + more), "case_alerts")
    q = (ss.get("case_q") or "").strip()
    lst = sorted([c for c in cs["rows"] if case_match(F, c, q)], key=lambda c: (STATE_ORDER.get(c["st"]["state"], 3), -c["overdueDays"], c["due"] or "9"))
    heads = ["8D Number", "Supplier Name", "Part Number", "Problem Description", "Defect Type", "Defect Rate", "Detected at", "Issue Date", "Actual Reply", "Actual Closure", "Final Status", "SCAR Status", "Responsible SQE", "Repeat Defect"]
    pages = max(1, -(-len(lst) // CASE_PG))
    K["pg"] = min(K["pg"], pages - 1)
    with ui.widget_card("track", "8D / SCAR / CAPA Tracking", f"{len(lst)} of {cs['total']} cases | click a row for details"):
        a, b = st.columns([3, 1], vertical_alignment="center")
        with a:
            html('<div class="bar" style="margin:0">' + "".join(pill(l, "chip:" + k, K["chip"] == k) for k, l in CHIPS.items()) + "</div>", "case_chips")
        b.text_input("Search", key="case_q", on_change=lambda: K.update(pg=0), placeholder="Search case, supplier, part...", label_visibility="collapsed")
        html(table(heads, [dict(act="case:" + c["no"], sel=c["no"] == K["sel"], cells=[f"<b>{esc(c['no'])}</b>", esc(sup_name(F, c["supplier"])), esc(c["part"] or "-"), f'<span class="small">{esc((c["problem"] or "-")[:70])}</span>', esc(c["defType"] or "-"), esc(c.get("rate") or "-"), esc(c.get("location") or "-"), c["issue"], c.get("replied") or "-", c["closed"] or "-", esc(c.get("final") or "-"),
                   scar_cell(c), esc(c["sqe"] or "-"), cell("Yes", "r") if is_repeat(c) else "No"]) for c in lst[K["pg"] * CASE_PG:(K["pg"] + 1) * CASE_PG]], cls="cases") + (pager_html("cpg", K["pg"], pages, len(lst)) if pages > 1 else ""), "case_tbl")
    c = next((c for c in cs["rows"] if c["no"] == K["sel"]), None)
    if c:
        scar_detail(F, c)
    set_export("cases", heads, [[c["no"], sup_name(F, c["supplier"]), c["part"], c["problem"], c["defType"], c.get("rate"), c.get("location"), c["issue"], c.get("replied"), c["closed"], c.get("final"), c.get("scar") or c["st"]["label"], c["sqe"], "Yes" if is_repeat(c) else "No"] for c in lst])


# ----------------------------------------------------------------------------- Issue Tracking
DIMN = dict(type="Defect Type", supplier="Supplier", part="Part Number", process="Process", location="Defect Location")


def rec_id(r):
    return f"{Q.KEY_FNS['def'](r)}|{r['defQty']}"  # two records can differ only in quantity


@st.dialog("Add photo")
def photo_dialog(r, key):
    up = st.file_uploader("Picture of the defect", type=["png", "jpg", "jpeg", "webp"])
    if up is None:
        return
    try:
        data = store.shrink_photo(up.getvalue())
    except Exception:
        return st.error("This file is not a picture that can be read.")
    st.image(data)
    if st.button("Save photo", type="primary"):
        if is_sample():
            r["_photo"] = data  # sample data is never written to disk
        else:
            store.save_photo(key, data)
        st.rerun()


def remove_photo(r, key):
    r.pop("_photo", None)
    store.delete_photo(key)


def photo_area(r, key):
    data = (None if is_sample() else store.load_photo(key)) or r.get("_photo")
    if data:
        ui.static(f'<img class="dphoto" alt="Defect photo" src="{ui.photo_uri(data)}">')
    elif str(r.get("photo") or "").startswith("https://"):
        ui.static(f'<div class="nophoto"><a class="lnk" href="{esc(r["photo"])}" target="_blank" rel="noopener">Open picture (SharePoint)</a></div>')
    with st.container(horizontal=True, key="photo_btns"):
        if st.button("+ Add photo" if not data else "Change photo", key="photo_add", width="content" if data else "stretch"):
            photo_dialog(r, key)
        if data:
            st.button("Remove photo", key="photo_del", on_click=remove_photo, args=(r, key))


def detail_lines(F, supplier, part, rev, issue, qty, insp, location, scar, rate_text=""):
    line = lambda l, v: f"<div><b>{l}:</b> {v}</div>"
    rate = esc(rate_text) if rate_text else f"{qty / insp * 100:.2f}%" if qty is not None and insp else "-"
    return (line("Supplier", esc(sup_name(F, supplier))) + line("Part No", esc(part or "-") + (f" ({esc(rev)})" if rev else "")) + line("Issue", f'<span class="pre">{esc(issue or "-")}</span>')
            + line("Defect Qty", "-" if qty is None else n0(qty) + (f" of {n0(insp)} inspected" if insp else "")) + line("Defect Rate", rate) + line("Detect at", esc(location or "-")) + line("SCAR No", esc(scar or "-")))


def detail_actions(r, c):
    """r: defect record, c: case; either may be empty."""
    pre = lambda v: f'<div class="pre">{esc(X.clean_action(v))}</div>' if X.clean_action(v) else '<div class="pre na">Not provided</div>'
    return ('<div class="dh">Containment Action</div><div class="dsub">Short term action</div>' + pre(r.get("shortTerm")) + '<div class="dsub">Lesson learned</div>' + pre(r.get("lesson"))
            + '<div class="dh">Root Cause</div>' + pre(r.get("rootCause") or c.get("rootCause")) + '<div class="dh">Corrective Action</div>' + pre(r.get("improve") or c.get("corrective")))


def detail_box(head, left, right, photo_rec, photo_key, scroll, comp, foot=""):
    with st.container(key="detail"):
        html(head, comp, scroll=scroll)
        a, b = st.columns([1, 1.1])
        with a:
            ui.static(f'<div class="dleft">{left}</div>')
            photo_area(photo_rec, photo_key)
        with b:
            ui.static(f'<div class="dright">{right}</div>')
        if foot:
            html(foot, comp + "_foot")


def defect_detail(F, r, case_by, scroll):
    head = f'<div class="chd"><h3>Case Detail</h3><span class="unit">{esc(r["date"])} | {esc(r["type"])} | {ui.sev_chip(r["severity"])}</span><button class="btn sm" data-act="closedetail">Close</button></div>'
    left = detail_lines(F, r["supplier"], r["part"], r["rev"], r["ddesc"] or r["type"], r["defQty"], r["inspQty"], r["location"], r["eightd"])
    detail_box(head, left, detail_actions(r, case_by.get(r["eightd"]) or {}), r, rec_id(r), scroll, "iss_detail")


def scar_detail(F, c):
    """Same panel as in Issue Tracking. What the SCAR sheet lacks comes from the Issue Tracking record with this SCAR number."""
    r = next((x for x in ss.data["def"] if x["eightd"] == c["no"]), {})
    pick = lambda k: c.get(k) if c.get(k) not in (None, "") else r.get(k)
    head = (f'<div class="chd"><h3>Case Detail {esc(c["no"])}</h3><span class="unit">{esc(c["issue"])} | {esc(c["defType"] or "-")} | {chip(c["st"]["label"], state_cls(c))}</span>'
            '<button class="btn sm" data-act="closecase">Close</button></div>')
    left = detail_lines(F, c["supplier"], c["part"], pick("rev"), c["problem"], pick("defQty"), pick("inspQty"), pick("location"), c["no"], c.get("rate"))
    old = "" if is_sample() or "rate" in c else "Import the Excel file again (Replace all data) to show Defect Rate and Detected at. "
    foot = (old + ("".join(chip(f, "a") + " " for f in c["flags"])) + f'<a class="lnk" data-act="sup:{esc(c["supplier"])}">Open supplier detail</a>')
    # a photo added on the Issue Tracking record shows here too
    detail_box(head, left, detail_actions(r, c), r or c, rec_id(r) if r else "case|" + c["no"], c["no"], "case_detail", note(foot))


def page_issues():
    F, rows, cs, al = context()
    if not has_any(F):
        return empty_all()
    I, defs, lm = ss.issues, defs_of(F), Q.lot_metrics(F.rec)
    dim, drill = I["dim"], I["drill"]
    p, dn = Q.pareto(F, dim), DIMN[dim].lower()
    ce = Q.from_ce_list(F, dim)
    top = p["rows"][0] if p["rows"] else None
    ui.static(ui.kgrid(kpi("Total defect pcs", n0(p["total"]), f"{n0(len(F.ce))} CE lines" if ce else f"{n0(len(defs))} defect records"), kpi("Largest contributor", top["label"] if top else "-", f"{top['pct']:.1f}% of defects" if top else "", "x" if not top else "r" if top["pct"] >= 40 else "a" if top["pct"] >= 25 else "x"),
                       kpi("Top 5 share", f"{p['top5Share']:.0f}%" if top else "-", f"{p['n80']} {dn}(s) = 80% of defects"), kpi("Accepted lots", lm["acc"], f"of {lm['lots']} lots", "g"),
                       kpi("Rejected lots", lm["rej"], fx(lm["lotRej"], 1, "%"), "r" if lm["rej"] else "g"), kpi("AOD lots", "-" if lm["aodRate"] is None else lm["aod"], fx(lm["aodRate"], 1, "%"), "a" if lm["aod"] else "g")))

    def pick(i):
        I.update(drill=(dim, p["rows"][i]["label"]), pg=0, sel="", v=I["v"] + 1)  # new chart key: the next click counts again
    with ui.widget_card("ipar", "Pareto Analysis", f"Defect qty (pcs){' from sheet CE' if ce else ''} | {period(F)}"):
        html('<div class="bar" style="margin:0">' + "".join(pill(l, "dim:" + k, dim == k) for k, l in DIMN.items()) + "</div>", "iss_dims")
        a, b = st.columns([1.5, 1])
        with a:
            ui.pareto_chart(f"c_ipar_{I['v']}", p, pick, 300)
            ui.static(note(f"Bars: defect qty (left axis, value above bar). Line: cumulative % (right axis). Click a bar or a Top 5 row to list its records below. Showing top 10 of {len(p['rows'])}."))
        with b:
            if top:
                spread = f"Only {p['n80']} categor{'y' if p['n80'] == 1 else 'ies'} cause 80% of the defects, so improvement effort can be concentrated." if p["n80"] <= 3 else f"Defects are spread over {len(p['rows'])} categories; {p['n80']} make up 80%."
                auto = f"<b>Automatic finding:</b> {esc(top['label'])} is the largest {dn} contributor with {n0(top['qty'])} pcs ({top['pct']:.1f}%). {spread}"
                if p["total"] < 30:
                    auto += f"<br><b>CAUTION:</b> only {p['total']} defect pcs in the period; the ranking can change with a few more defects."
            else:
                auto = "No defect records in the period."
            top5 = [dict(act="drill:" + r["label"], sel=drill == (dim, r["label"]), cells=[i, esc(r["label"]), n0(r["qty"]), f"{r['pct']:.1f}%", f"{r['cum']:.1f}%"]) for i, r in enumerate(p["rows"][:5], 1)]
            html(table(["#", "Top 5 " + DIMN[dim], "Qty", "%", "Cum %"], top5, (2, 3, 4), "mini") + f'<div class="auto">{auto}</div>', "iss_top5")
    case_by = {c["no"]: c for c in cs["rows"]}
    lst = [r for r in defs if not drill or Q.DIMS[drill[0]][1](r, F) == drill[1]]
    heads = ["Date", "Supplier Code", "Supplier Name", "Part Number", "Revision", "Part Description", "Lot Number", "Defect Type", "Defect Description", "Defect Qty", "Inspected Qty", "Defect Rate", "Severity", "Detection Location", "Responsible SQE", "8D Status"]

    def values(r):
        c = case_by.get(r["eightd"])
        return [r["date"], r["supplier"], sup_name(F, r["supplier"]), r["part"], r["rev"], r["desc"], r["lot"], r["type"], r["ddesc"], r["defQty"], r["inspQty"] or "", f"{r['defQty'] / r['inspQty'] * 100:.2f}%" if r["inspQty"] else "", r["severity"], r["location"],
                r["sqe"] or F.sup_map.get(r["supplier"], {}).get("sqe", ""), f"{c['st']['label']} ({c['no']})" if c else r["eightd"] or "No 8D"]

    def row(r):
        v, k = [esc(x) for x in values(r)], rec_id(r)
        v[2], v[8], v[12] = link(r["supplier"], sup_name(F, r["supplier"])), f'<span class="small">{v[8]}</span>', ui.sev_chip(r["severity"])
        return dict(cells=v, act="defect:" + k, sel=k == I["sel"])
    rec = next((r for r in defs if rec_id(r) == I["sel"]), None) if I["sel"] else None
    lst = sorted(lst, key=lambda r: r["date"], reverse=True)
    pages = max(1, -(-len(lst) // PG))
    I["pg"] = min(I["pg"], pages - 1)
    pager = pager_html("pg", I["pg"], pages, len(lst))
    if drill and Q.from_ce_list(F, drill[0]):
        return ce_records(F, drill)
    with ui.widget_card("records", f"Drill-down: {DIMN[drill[0]]} = {drill[1]}" if drill else "Detailed Records", "Defect records"):
        if drill:
            html(f'<div class="bar" style="margin:0">{pill("Clear drill-down &times;", "undrill", True)}</div>', "iss_bar", scroll="|".join(drill))
        if rec:
            defect_detail(F, rec, case_by, I["sel"])
        else:
            ui.static('<div class="note hint">Click a row to see its detail (containment, root cause, corrective action, photo).</div>')
        html(table(heads, [row(r) for r in lst[I["pg"] * PG:(I["pg"] + 1) * PG]], (9, 10, 11)) + pager, "iss_tbl")
    set_export("defect_records", heads, [values(r) for r in lst])


def ce_records(F, drill):
    """Lines of the CE sheet behind one bar of the Part Number Pareto."""
    I = ss.issues
    heads = ["Date", "CE No", "Supplier Code", "Supplier Name", "Part Number", "Revision", "Part Description", "Defect Qty", "Remark", "Site"]
    lst = sorted((r for r in F.ce if r["part"] == drill[1]), key=lambda r: r["date"], reverse=True)
    values = [[r["date"], r["no"], r["supplier"], r["name"], r["part"], r["rev"], r["desc"], r["defQty"], r["remark"], r["plant"]] for r in lst]
    pages = max(1, -(-len(lst) // PG))
    I["pg"] = min(I["pg"], pages - 1)
    with ui.widget_card("records", f"Drill-down: {DIMN[drill[0]]} = {drill[1]}", "CE lines (sheet CE)"):
        html(f'<div class="bar" style="margin:0">{pill("Clear drill-down &times;", "undrill", True)}</div>', "iss_bar", scroll="|".join(drill))
        html(table(heads, [dict(cells=[esc(x) for x in v]) for v in values[I["pg"] * PG:(I["pg"] + 1) * PG]], (7,)) + pager_html("pg", I["pg"], pages, len(lst)), "iss_tbl")
    set_export("ce_lines", heads, values)


# ----------------------------------------------------------------------------- Supplier Detail
def part_table(p):
    """Top 10 parts of a Pareto, the rest as one "Others" row, then the grand total."""
    share = lambda v: "<1%" if 0 < v < 1 else f"{v:.0f}%"
    top, rest = p["rows"][:10], p["rows"][10:]
    body = [[esc(r["label"]), n0(r["qty"]), share(r["pct"]), f"{r['cum']:.0f}%"] for r in top]
    if rest:
        qty = sum(r["qty"] for r in rest)
        body.append([f"Others ({len(rest):,} part number{'s' if len(rest) > 1 else ''})", n0(qty), share(qty / p["total"] * 100 if p["total"] else 0), "100%"])
    if body:
        body.append(["<b>Grand Total</b>", f"<b>{n0(p['total'])}</b>", "<b>100%</b>" if p["total"] else "-", ""])
    small = note(f"<b>CAUTION:</b> only {n0(p['total'])} defect pcs in the period; the ranking can change with a few more defects.") if 0 < p["total"] < 30 else ""
    return table(["Part number", "Defect Quantity", "Rate", "Progress"], body, (1, 2, 3)) + small


def page_supplier():
    sups = sorted(ss.data["suppliers"], key=lambda s: s["name"])
    if not sups:
        return empty_all()
    names = {s["code"]: f"{s['name']} ({s['code']})" for s in sups}
    if ss.sup not in names:
        ss.sup = ss.data["suppliers"][0]["code"]
    ss.sup_sel = ss.sup
    with st.container(horizontal=True, vertical_alignment="center"):
        st.selectbox("Supplier", list(names), format_func=names.get, key="sup_sel", on_change=lambda: ss.update(sup=ss.sup_sel), label_visibility="collapsed", width=280)
        ui.static('<span class="unit">Date range and Plant/Part/Product filters from the top bar apply here.</span>')
    S = ss.S
    F = Q.apply_filters(ss.data, {**ss.flt, "name": (), "code": ss.sup, "commodity": (), "sqe": ()}, S, TODAY)
    rows = Q.supplier_rows(F)
    if not rows:
        return no_data("Supplier not found.")
    r, cs, s, defs = rows[0], Q.case_stats(F), Q.series(F), defs_of(F)
    lm, al, pt, ptp = r["lm"], Q.alerts(F, rows, cs), Q.pareto(F, "type"), Q.pareto(F, "part")
    info = lambda l, v: f"<div><b>{l}</b><br>{esc(v or '-')}</div>"
    ui.static(ui.card(f"{r['name']}  {r['code']}", f"{ui.risk_chip(r['risk'])} {ui.grade_chip(r['grade'])}", '<div class="dgrid">' + info("Category", r["category"]) + info("Commodity", r["commodity"]) + info("Status", r["status"]) + info("SQE owner", r["sqe"] or Q.responsible_sqes(ss.data, r["code"])) + info("Country", r["s"].get("country")) + "</div>"
                      + note("<b>Risk reasons:</b> " + (esc("; ".join(r["reasons"])) or ("None" if r["hasData"] else "No data in period")))))
    ui.static(ui.kgrid(kpi("PPM", n0(r["ppm"]), f"Target ≤ {S['ppmTarget']} | band {r['band']}", level(r["ppm"], S["ppmTarget"])), kpi("IQC Defect Rate", fx(lm["defRate"], 2, "%"), f"Target ≤ {S['defRateTarget']}%", level(lm["defRate"], S["defRateTarget"])),
                       kpi("Lot Rejection", fx(lm["lotRej"], 1, "%"), f"{lm['rej']} rejected, {lm['aod']} AOD of {lm['lots']}", level(lm["lotRej"], S["lotRejTarget"])), kpi("Scorecard", n0(r["score"]), "Grade " + r["grade"], "x" if r["score"] is None else dict(D="r", C="a").get(r["grade"], "g")),
                       kpi("Open / Overdue 8D", f"{r['open']} / {r['overdue']}", "8D on-time " + fx(r["onTime"], 0, "%"), "r" if r["overdue"] else "a" if r["open"] else "g"), kpi("Risk Level", r["risk"], r["status"], dict(High="r", Medium="a", Low="g").get(r["risk"], "x"))))
    a, b = st.columns(2)
    with a, ui.widget_card("sppm", "PPM Trend", f"PPM | {period(F)}", f"Red dashed line = target {S['ppmTarget']}."):
        ui.ppm_chart("c_sppm", [x["label"] for x in s], [r0(x["ppm"]) for x in s], S["ppmTarget"], 250)
    with b, ui.widget_card("spar", "Defect Pareto by Type", "Defect qty (pcs) and cumulative %", f"Largest type: {esc(pt['rows'][0]['label'])} ({pt['rows'][0]['pct']:.0f}% of defects)" if pt["rows"] else "No defect records in period"):
        ui.pareto_chart("c_spar", pt, height=250)
    src = "Defect qty from sheet CE" if Q.from_ce_list(F, "part") else "Defect qty (pcs)"
    a, b = st.columns(2)
    with a, ui.widget_card("sppart", "Defect Pareto by Part Number", f"{src} | {period(F)}", "Top 10 part numbers. Line: cumulative %." if ptp["rows"] else "No defects in period"):
        ui.pareto_chart("c_sppart", ptp, height=300)
    with b:
        ui.static(ui.card("Top 10 Part Numbers", src, part_table(ptp)))
    a, b = st.columns(2)
    with a:
        html(ui.card("8D / SCAR Cases", f"{len(cs['rows'])} in period", table(["8D Number", "Part Number", "Defect Type", "Problem", "Issue", "Status"], [dict(act="case:" + c["no"], cells=[f"<b>{esc(c['no'])}</b>", esc(c["part"] or "-"), esc(c["defType"] or "-"),
                     f'<span class="small">{esc((c["problem"] or "-")[:60])}</span>', c["issue"], cell(c["st"]["label"], state_cls(c))]) for c in cs["rows"]])), "sup_cases")
    with b:
        aud = sorted([a for a in ss.data["audits"] if a["supplier"] == r["code"]], key=lambda a: a["date"], reverse=True)
        res = lambda a: Q.audit_result(a, S)
        ui.static(ui.card("Audit History", f"Pass ≥ {S['auditPass']}, conditional ≥ {S['auditCond']}", table(["Date", "Type", "Score", "Result", "Major NC", "Minor NC", "Next audit", "Auditor"], [[a["date"], esc(a["type"] or "-"), cell(a["score"], ui.result_cls(res(a))), chip(res(a), ui.result_cls(res(a))),
                          n0(a["majorNC"] or 0), n0(a["minorNC"] or 0), a["next"] or "-", esc(a["auditor"] or "-")] for a in aud], (2, 4, 5))))
    ui.static(ui.card("Latest Defect Records", "Newest 12 (full list in Issue Tracking / Export Data)", table(["Date", "Part", "Lot", "Defect type", "Qty", "Severity"], [[d["date"], esc(d["part"]), esc(d["lot"] or "-"), esc(d["type"]), d["defQty"], ui.sev_chip(d["severity"])] for d in sorted(defs, key=lambda d: d["date"], reverse=True)[:12]], (4,))))
    if al:
        ui.static(ui.card("Supplier Alerts", "", ui.alert_list(al)))
    key = "sup:" + r["code"]
    nt = ss.notes.get(key, {})
    with ui.widget_card("notes", "SQE Comments and Recommended Actions", (f"last saved {esc(nt['at'])} | " if nt.get("at") else "") + "included in Excel export"):
        a, b = st.columns(2)
        cm = a.text_area("SQE Comments (facts, discussions, supplier feedback)", nt.get("comment", ""), key="cm_" + key, height=120)
        ac = b.text_area("Recommended Actions (action, owner, due date)", nt.get("action", ""), key="ac_" + key, height=120)
        if st.button("Save notes", type="primary"):
            ss.notes[key] = dict(comment=cm, action=ac, at=now())
            persist()
            st.toast("Notes saved. They are included in Export Excel.")
    set_export(f"supplier_{r['code']}_defects", ["Date", "Part", "Lot", "Defect type", "Qty", "Severity"], [[d["date"], d["part"], d["lot"], d["type"], d["defQty"], d["severity"]] for d in defs])


# ----------------------------------------------------------------------------- AI Insights
def page_ai():
    F = context()[0]
    if not has_any(F):
        return empty_all()
    ins = Q.insights(F)
    tag = lambda c, t: f'<span class="tag {c}">{t}</span>'
    out = [ui.card("AI Quality Insights & Recommendations", esc(filter_text()), note("No AI service is connected: this area runs on fixed KPI and alert rules applied to the filtered data (not a language model, not randomized). Nothing here is sent to anyone or approved automatically. <b>FACT</b> = measured from your data. "
           "<b>HYPOTHESIS</b> = only shown when the data shows a clear concentration, always unconfirmed. <b>RECOMMENDATION</b> = a proposed next step (owner and date are suggestions) that the SQE must review and approve. <b>CAUTION</b> = small sample warning. Root cause is never stated without evidence in the data."))]
    for i in ins:
        b = f'<div class="isec">{tag("f", "FACT")}<b>Finding:</b> {esc(i["finding"])}</div>'
        if i.get("caution"):
            b += f'<div class="isec caut">{tag("c", "CAUTION")}{esc(i["caution"])}</div>'
        if i["support"]:
            b += f'<div class="isec">{tag("f", "FACT")}<b>Supporting data:</b><ul>' + "".join(f"<li>{esc(x)}</li>" for x in i["support"]) + "</ul></div>"
        b += f'<div class="isec">{tag("h", "HYPOTHESIS")}<b>Root cause:</b> {esc(i["hypothesis"])}</div><div class="isec">{tag("r", "RECOMMENDATION")}<b>Action:</b> {esc(i["action"])}'
        b += f'<div class="meta">Proposed owner: <b>{esc(i["owner"])}</b> &nbsp;|&nbsp; Proposed target date: <b>{esc(i["target"])}</b> &nbsp;|&nbsp; <i>{esc(i.get("status", ""))}</i></div></div>'
        out.append(ui.card(i["q"], ui.risk_chip(i["risk"]), b, "ins"))
    ui.static("".join(out))
    set_export("ai_insights", ["Question", "Finding", "Supporting data", "Risk level", "Root cause hypothesis", "Caution", "Recommended action", "Proposed owner", "Proposed target date"],
               [[i["q"], i["finding"], " | ".join(i["support"]), i["risk"], i["hypothesis"], i.get("caution", ""), i["action"], i["owner"], i["target"]] for i in ins])


# ----------------------------------------------------------------------------- Reports
def page_reports():
    if not ss.data["suppliers"]:
        return empty_all()
    kind = ss.rtype
    with ui.widget_card("rep", "Reports", "Supplier filters from the top bar apply; the date range is set by the report type and reference date"):
        with st.container(horizontal=True, vertical_alignment="bottom"):
            with st.container(width="content"):
                html('<div class="bar" style="margin:0">' + "".join(pill(k.capitalize(), "rtype:" + k, kind == k) for k in ("weekly", "monthly", "quarterly")) + "</div>", "rep_types")
            ref = st.date_input("Reference date", dt.date.today(), max_value=dt.date.today(), format="YYYY-MM-DD", key="r_ref", width=150)
            ref = (ref or dt.date.today()).isoformat()
            slot = st.container(horizontal=True, width="content")
        R = RP.build_report(ss.data, ss.flt, ss.S, TODAY, kind, ss.notes, ref)
        cm = st.text_area("Management comment (saved with this report period, included in exports)", R["comment"], key="rc_" + R["key"], height=80)
        if st.button("Save comment", type="primary"):
            ss.notes["report:" + R["key"]] = dict(comment=cm, at=now())
            persist()
            R["comment"] = cm
            st.toast("Comment saved.")
        name = f"SQM_{R['title'].replace(' ', '_')}_{R['per']['from_']}"
        with slot:
            st.download_button("Export report PDF", lambda: X.report_pdf(R), file_name=name + ".pdf", mime="application/pdf", on_click="ignore")
            st.download_button("Export report Excel", lambda: X.report_excel(R), file_name=name + ".xlsx", mime=XLSX_MIME, on_click="ignore")
    with ui.widget_card("preview", R["title"], f"{R['per']['from_']} to {R['per']['to']}"):
        ui.static(note("Filters: " + esc(" | ".join(filter_text().split(" | ")[1:]) or "none")))
        for i, s in enumerate(R["sections"]):
            ui.static(f'<div class="rsec" style="margin:6px 0"><h4>{esc(s["title"])}</h4>' + (ui.kgrid(*[kpi(l, v, "", k) for l, v, k in s["kpis"]]) if s.get("kpis") else "") + "</div>")
            if s.get("line"):
                ui.ppm_chart(f"rc_{kind}_{i}", s["line"]["labels"], s["line"]["values"], s["line"]["target"], 240)
            if s.get("pareto"):
                ui.pareto_chart(f"rp_{kind}_{i}", s["pareto"], height=240)
            if s.get("table"):
                ui.static(table(s["table"]["head"], [[esc(x) for x in r] for r in s["table"]["rows"]]))
        ui.static('<div class="rsec"><h4>Management Conclusions</h4><ul>' + "".join(f"<li>{esc(c)}</li>" for c in R["conclusions"]) + "</ul></div>")


# ----------------------------------------------------------------------------- Data & Settings
SETF = {
    "Targets": dict(ppmTarget="PPM target (PPM)", defRateTarget="IQC defect rate target (%)", lotRejTarget="Lot rejection target (%)", onTimeTarget="8D on-time closure target (%)", dueSoonDays="Due-soon window (days)", auditPass="Audit pass score (≥)", auditCond="Audit conditional score (≥)"),
    "PPM band (A-D)": dict(bandA="Band A up to (PPM)", bandB="Band B up to (PPM)", bandC="Band C up to, above = D (PPM)"),
    "Scorecard weights": dict(wPpm="PPM weight", wLot="Lot rejection weight", w8d="8D on-time weight", wAudit="Audit weight", gradeA="Grade A from score", gradeB="Grade B from score", gradeC="Grade C from score"),
    "Alert rules": dict(minLots="Small-sample warning below (lots)", rcDays="Root cause expected within (days)", caDays="Corrective action expected within (days)", repeatDays="Repeat defect window (days)", trendPct="Worsening trend threshold (%)")}
FORM = [("SQE Owner filter", "Defects and cases: Responsible SQE of the record (SQEOwner of the supplier if blank). Receiving and audits have no SQE, so they follow SQEOwner of the supplier.", "-"),
        ("PPM", "Sum of Defects.DefectQty / Sum of Receiving.ReceivedQty x 1,000,000, same suppliers, parts, plants and period.", "Target in settings (default 500)"),
        ("IQC Defect Rate %", "Sum of Receiving.IQCDefectQty / Sum of Receiving.InspectedQty x 100.", "Default 0.5%"),
        ("Lot Rejection Rate %", "Lots with LotResult = Rejected / all lots received x 100. AOD lots are counted separately and are not rejections.", "Default 2%"),
        ("8D On-time Closure %", "Closed cases closed on or before ResponseDueDate / closed cases that have a due date x 100.", "Default 90%"),
        ("Avg Closure Days", "Average of (ActualClosureDate - IssueDate) over closed cases.", ""), ("Overdue 8D", "Open case without a supplier reply and with ResponseDueDate before today. Overdue days = today - due date.", ""),
        ("Due soon", "Open case due within the due-soon window (default 7 days).", ""), ("Repeat defect", "RepeatDefect = Yes, or an earlier case with the same supplier + part + defect type within the repeat window (default 365 days).", ""),
        ("Component score", "100 if the value is at or better than target, falling linearly to 0 at 4x target (PPM, lot rejection). 8D component = on-time %. Audit component = latest audit score.", ""),
        ("Scorecard score", "Weighted average of available components (default PPM 40, lot rejection 20, 8D 20, audit 20). Missing components are excluded and weights are renormalized.", "A ≥ 90, B ≥ 80, C ≥ 70, else D"),
        ("PPM band", "Based on PPM alone: A ≤ 300, B ≤ 500, C ≤ 800, D above (editable).", ""),
        ("Risk level", "High: PPM or lot rejection above 2x target, overdue 8D, failed audit, Probation/Disqualified, 2+ critical defects, grade D. Medium: above target, conditional audit/status, 1 critical, worsening trend, repeat, due-soon 8D. Else Low. N/A = no data.", ""),
        ("Worsening trend", "Last 90 days PPM at or above target and more than the threshold above the prior 90 days.", "")]
GUIDE = [("Prepare data", "download the import template, paste your lots into <i>Receiving</i>, defects into <i>Defects</i>, 8D/SCAR/CAPA into <i>Cases</i>, audits into <i>Audits</i>, and supplier master into <i>Suppliers</i>. PPM needs both Receiving (denominator) and Defects (numerator)."),
         ("Import", "click Import Excel, review the validation summary, choose Replace or Merge, then Apply. Merge updates rows with the same key and adds new ones."),
         ("Filter", "choose a date range and any filters at the top. Dropdown changes apply immediately; for a custom date range, set both dates and click Apply Filter. Reset Filter clears everything."),
         ("Review", "Overview for the summary, Quality Performance for ranking and scorecards, SCAR for 8D tracking, Issue Tracking for Pareto and drill-down (click a bar), Supplier Detail for one supplier, AI Insights for the 9 standard questions."),
         ("Annotate", "in Supplier Detail enter SQE comments and recommended actions and save; they appear in the Excel export."),
         ("Report", "Reports builds weekly, monthly and quarterly packs; export to PDF or Excel. Export Data previews the table currently shown, then downloads it as CSV; Export Excel saves the full filtered dataset with scorecard, alerts and insights."),
         ("Maintain", "change targets and weights under Targets, Weights and Rules. Keep the master Excel file as your source of truth.")]


def setting_changed(k):
    v = ss["set_" + k]
    N = {**ss.S, k: v if v is None or v % 1 else int(v)}
    err = ("Enter a number of 0 or more." if v is None else "At least one scorecard weight must be above 0." if N["wPpm"] + N["wLot"] + N["w8d"] + N["wAudit"] <= 0 else "PPM bands must increase: A ≤ B ≤ C." if not N["bandA"] <= N["bandB"] <= N["bandC"]
           else "Grade thresholds must decrease: A ≥ B ≥ C." if not N["gradeA"] >= N["gradeB"] >= N["gradeC"] else "Audit pass score must be at least the conditional score." if N["auditPass"] < N["auditCond"] else "")
    if err:
        return st.toast(err, icon="⚠️")
    ss.S = N
    persist()
    st.toast("Setting updated; all figures recalculated.")


def restore_defaults():
    ss.S = dict(Q.DEF_SET)
    persist()
    st.toast("Defaults restored.")


def page_data():
    d = ss.data
    state = chip("SAMPLE DATA loaded", "a") if is_sample() else chip("Imported data", "g") if d["suppliers"] else chip("No data")
    with ui.widget_card("data", "Data", state, "Import accepts .xlsx with sheets Suppliers, Receiving, Defects, Cases, Audits (any subset), or the SUPPLIER ISSUE COLLECT DATA FORM as it is (cases from sheet SCAR, defect records from sheet Issue Tracking). Invalid rows are rejected with row-level messages; valid rows are imported. Sample data is never saved; pictures inside an import file are kept for the current session only, photos added in Issue Tracking are saved on the server."):
        ui.static(ui.kgrid(*[kpi(l, n0(len(d[k])), "rows") for l, k in (("Suppliers", "suppliers"), ("Receiving", "rec"), ("Defects", "def"), ("Cases", "cases"), ("Audits", "audits"))]))
        with st.container(horizontal=True):
            if st.button("Import Excel", type="primary", key="imp_data"):
                import_dialog()
            template_button("tpl_data")
            st.button("Load sample data", on_click=load_sample, key="sample_data")
            if st.button("Clear all data", key="clear_all"):
                clear_dialog()
    if ss.log:
        L = ss.log
        items = "".join(f"<li>{esc(e['sheet'])}{' row ' + str(e['row']) if e['row'] else ''}: {esc(e['msg'])}</li>" for e in L["errors"][:50] + L["warnings"][:20])
        ui.static(ui.card("Last Import Log", f"{esc(L['file'])} | {L['at']}", note((f'<b class="bad">{len(L["errors"])} rejected row(s)</b>' if L["errors"] else '<b class="good">No errors</b>') + f", {len(L['warnings'])} warning(s).") + (f'<ul class="elist">{items}</ul>' if items else "")))
        if items:
            st.download_button("Download full import log (CSV)", pd.DataFrame([dict(type=t, sheet=e["sheet"], row=e["row"] or "", message=e["msg"]) for t, k in (("rejected", "errors"), ("warning", "warnings")) for e in L[k]]).to_csv(index=False).encode("utf-8-sig"),
                               file_name=f"SQM_import_log_{TODAY}.csv", mime="text/csv", on_click="ignore")
    with ui.widget_card("set", "Targets, Weights and Rules", "Editable. All KPIs and charts recalculate immediately"):
        for col, (g, fields) in zip(st.columns(4), SETF.items()):
            with col:
                ui.static(f'<div class="sgrid"><h4>{esc(g)}</h4></div>')
                for k, l in fields.items():
                    ss["set_" + k] = float(ss.S[k])
                    st.number_input(l, min_value=0.0, key="set_" + k, format="%g", on_change=setting_changed, args=(k,))
        st.button("Restore defaults", on_click=restore_defaults)
    ui.static(ui.card("KPI Formulas and Assumptions", "How every number is calculated", table(["KPI / rule", "Formula", "Target / scale"], [[f"<b>{esc(a)}</b>", esc(b), esc(c)] for a, b, c in FORM]))
              + ui.card("User Guide", "", '<ol class="guide">' + "".join(f"<li><b>{a}:</b> {b}</li>" for a, b in GUIDE) + "</ol>"))


# ----------------------------------------------------------------------------- run
init()
take_pending()
ui.inject_css()
ss.exp = None
export_slot = frame()
with st.container(key="page"):
    dict(dash=page_dash, alerts=page_alerts, perf=page_perf, cases=page_cases, issues=page_issues, supplier=page_supplier, ai=page_ai, reports=page_reports, data=page_data)[ss.page]()
export_buttons(export_slot)
