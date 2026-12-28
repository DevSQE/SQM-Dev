"""Weekly / monthly / quarterly report builder (data only; rendering is done by the UI or exports)."""
from __future__ import annotations
from . import core as Q


def n0(v):
    return "-" if v is None else f"{Q.jsround(v):,}"


def f1(v, d=1):
    return "-" if v is None else f"{v:.{d}f}"


def period_of(kind, ref):
    r = ref
    if kind == "weekly":
        wd = Q._d(r).weekday()
        frm = Q.add_days(r, -wd)
        to = Q.add_days(frm, 6)
    elif kind == "monthly":
        frm, to = Q.month_start(r), Q.month_end(r)
    else:
        y, q = int(r[:4]), (int(r[5:7]) - 1) // 3
        frm = f"{y}-{q * 3 + 1:02d}-01"
        to = Q.month_end(Q.add_months_start(frm, 2))
    return dict(from_=frm, to=min(to, ref) if to > ref else to, fullTo=to)


def prev_period(kind, p):
    if kind == "weekly":
        return dict(from_=Q.add_days(p["from_"], -7), to=Q.add_days(p["from_"], -1))
    if kind == "monthly":
        f = Q.add_months_start(p["from_"], -1)
        return dict(from_=f, to=Q.month_end(f))
    f = Q.add_months_start(p["from_"], -3)
    return dict(from_=f, to=Q.month_end(Q.add_months_start(f, 2)))


def ctx_for(data, flt, S, today, rng):
    Fx = Q.apply_filters(data, {**flt, "range": "custom", "from_": rng["from_"], "to": rng["to"]}, S, today)
    rows, cs = Q.supplier_rows(Fx), Q.case_stats(Fx)
    lm = Q.lot_metrics(Fx.rec)
    dq = Q.defect_qty(data, Fx.rec, getattr(Fx, "def"))
    return dict(F=Fx, rows=rows, cs=cs, al=Q.alerts(Fx, rows, cs), lm=lm, defQty=dq)


def level(v, tg, inv=False):
    if v is None:
        return "x"
    if inv:
        return "g" if v >= tg else "a" if v >= tg * 0.85 else "r"
    return "g" if v <= tg else "a" if v <= 2 * tg else "r"


def build_report(data, flt, S, today, kind, notes=None, ref=None):
    """ref: any date inside the wanted week / month / quarter (default today)."""
    custom = kind == "custom"
    t = "monthly" if custom else kind
    per = Q.resolve_range(flt, today) if custom else period_of(t, ref or today)
    X = ctx_for(data, flt, S, today, per)
    Fx, rows, cs, al, lm, dq = X["F"], X["rows"], X["cs"], X["al"], X["lm"], X["defQty"]
    ppm = Q.ppm_of(dq, lm["recQty"])
    vis = [r for r in rows if r["hasData"]]
    ins = Q.insights(Fx)
    title = "Supplier Quality Report" if custom else {"weekly": "Weekly Supplier Quality Report", "monthly": "Monthly Supplier Quality Report", "quarterly": "Quarterly Supplier Quality Review"}[t]
    nm = lambda c: Fx.sup_map.get(c, {}).get("name", c)
    sec = []
    kp = lambda l, v, c="x": (l, v, c)
    hi = [r for r in vis if r["risk"] == "High"]
    actions = [i for i in ins if i["q"][:2] in ("6.", "8.", "9.")] + [i for i in ins if i["q"][:2] == "7."]
    act_tab = dict(head=["Item", "Action", "Responsible", "Target date"], rows=[[a["q"].split(". ", 1)[-1], a["action"], a["owner"], a["target"]] for a in actions])
    rank_tab = dict(head=["Rank", "Supplier", "Received (pcs)", "Defect pcs", "PPM", "Lot rej %", "8D on-time %", "Audit", "Score", "Grade", "Risk"],
                    rows=[[i + 1, r["name"], n0(r["lm"]["recQty"]), n0(r["defQty"]), n0(r["ppm"]), f1(r["lm"]["lotRej"]), f1(r["onTime"], 0), r["au"]["score"] if r["au"] else "-", n0(r["score"]), r["grade"], r["risk"]]
                          for i, r in enumerate(sorted(vis, key=lambda r: 999 if r["score"] is None else r["score"]))])
    audit_tab = dict(head=["Supplier", "Last audit", "Score", "Result", "Major NC", "Minor NC", "Next audit"],
                     rows=[[r["name"], r["au"]["date"], r["au"]["score"], r["auRes"], r["au"]["majorNC"] or 0, r["au"]["minorNC"] or 0, r["au"]["next"] or "-"] for r in sorted([r for r in vis if r["au"]], key=lambda r: r["au"]["score"])])
    risk_tab = dict(head=["Supplier", "Risk", "PPM", "Open 8D", "Overdue 8D", "Reasons"],
                    rows=[[r["name"], r["risk"], n0(r["ppm"]), r["open"], r["overdue"], "; ".join(r["reasons"][:3])] for r in sorted([r for r in vis if r["risk"] in ("High", "Medium")], key=lambda r: 0 if r["risk"] == "High" else 1)])

    def trend(months):
        G = Q.apply_filters(data, {**flt, "range": "custom", "from_": Q.add_months_start(per["from_"], -(months - 1)), "to": per["to"]}, S, today)
        return Q.series(G)

    def pareto_sec(dim, label):
        p = Q.pareto(Fx, dim)
        return dict(title="Defect Pareto by " + label, pareto=p, table=dict(head=[label, "Qty", "%", "Cumulative %"], rows=[[r["label"], n0(r["qty"]), f1(r["pct"]), f1(r["cum"])] for r in p["rows"][:10]]))

    conc = [f"Overall PPM for {per['from_']} to {per['to']} is " + ("not available (no receiving data)" if ppm is None else f"{n0(ppm)} against a target of {S['ppmTarget']} ({'target met' if ppm <= S['ppmTarget'] else 'target missed'}).")]
    lr = "n/a" if lm["lotRej"] is None else "%.1f%%" % lm["lotRej"]
    conc.append(f"Lot rejection is {lr} ({lm['rej']} rejected, {lm['aod']} AOD of {lm['lots']} lots). {cs['open']} 8D case(s) open, {cs['overdue']} overdue.")
    top = sorted(hi, key=lambda r: (-r["overdue"], 999 if r["score"] is None else r["score"], -(r["ppm"] or 0), -r["open"], -r["defQty"], r["name"]))[:5]
    names = ", ".join(r["name"] + (f" ({r['overdue']} overdue)" if r["overdue"] else "") for r in top)
    order = " Top 5 (most overdue 8D first, then lowest score)" if len(hi) > 5 else ""
    conc.append(f"{len(hi)} high-risk supplier(s).{order}{':' if order else ' Names:'} {names}." if hi else "No supplier is currently classified as high risk.")
    reds = [a for a in al if a["sev"] == "red"]
    if reds:
        conc.append(f"{len(reds)} red alert(s) need SQE action.")
    defs = getattr(Fx, "def")
    if t == "weekly" and not custom:
        crit = [d for d in defs if d["severity"] == "Critical"]
        ds = Q.series(Fx)
        top = sorted([r for r in vis if r["defQty"] > 0], key=lambda r: -r["defQty"])[:5]
        sec += [dict(title="Weekly KPIs", kpis=[kp("Weekly PPM", n0(ppm), level(ppm, S["ppmTarget"])), kp("New defect cases (records)", len(defs)), kp("Open 8D", cs["open"], "a" if cs["open"] else "g"), kp("Overdue 8D", cs["overdue"], "r" if cs["overdue"] else "g"), kp("Critical quality issues", len(crit), "r" if crit else "g")]),
                dict(title="Daily PPM", line=dict(labels=[b["label"] for b in ds], values=[None if b["ppm"] is None else Q.jsround(b["ppm"]) for b in ds], target=S["ppmTarget"])),
                dict(title="Top Defect Suppliers", table=dict(head=["Supplier", "Defect pcs", "PPM", "Critical records"], rows=[[r["name"], n0(r["defQty"]), n0(r["ppm"]), r["crit"]] for r in top])),
                dict(title="New Defect Cases", table=dict(head=["Date", "Supplier", "Part", "Defect type", "Qty", "Severity"], rows=[[d["date"], nm(d["supplier"]), d["part"], d["type"], d["defQty"], d["severity"]] for d in sorted(defs, key=lambda d: d["date"], reverse=True)[:15]])),
                dict(title="Open and Overdue 8D", table=dict(head=["8D", "Supplier", "Step", "Due", "Status", "Overdue d"], rows=[[c["no"], nm(c["supplier"]), c["step"], c["due"] or "-", c["st"]["label"], c["overdueDays"]] for c in sorted([c for c in cs["rows"] if c["status"] == "Open"], key=lambda c: -c["overdueDays"])[:20]])),
                dict(title="Critical Quality Issues", table=dict(head=["Date", "Supplier", "Part", "Lot", "Defect type", "Qty"], rows=[[d["date"], nm(d["supplier"]), d["part"], d["lot"] or "-", d["type"], d["defQty"]] for d in crit[:15]])),
                dict(title="Action Plan", table=act_tab)]
    elif t == "monthly":
        tr = trend(12)
        sec += [dict(title="Overall Performance", kpis=[kp("PPM", n0(ppm), level(ppm, S["ppmTarget"])), kp("IQC defect rate", "-" if lm["defRate"] is None else f"{lm['defRate']:.2f}%", level(lm["defRate"], S["defRateTarget"])), kp("Lot rejection", "-" if lm["lotRej"] is None else f"{lm['lotRej']:.1f}%", level(lm["lotRej"], S["lotRejTarget"])), kp("High-risk suppliers", len(hi), "r" if hi else "g")]),
                dict(title="Monthly PPM Trend (12 months)", line=dict(labels=[b["label"] for b in tr], values=[None if b["ppm"] is None else Q.jsround(b["ppm"]) for b in tr], target=S["ppmTarget"])),
                dict(title="Supplier Ranking", table=rank_tab), pareto_sec("type", "Defect Type"),
                dict(title="8D Performance", kpis=[kp("Total 8D", cs["total"]), kp("Open", cs["open"], "a" if cs["open"] else "g"), kp("Overdue", cs["overdue"], "r" if cs["overdue"] else "g"), kp("On-time closure", "-" if cs["onTimeRate"] is None else f"{cs['onTimeRate']:.0f}%", level(cs["onTimeRate"], S["onTimeTarget"], True)), kp("Avg closure days", f1(cs["avgClosure"], 0)), kp("Repeat cases", cs["repeat"], "r" if cs["repeat"] else "g")]),
                dict(title="Audit Performance", table=audit_tab), dict(title="High Risk Suppliers", table=risk_tab), dict(title="Improvement Plan", table=act_tab)]
    else:
        P = prev_period("quarterly", per)
        Y = ctx_for(data, flt, S, today, P)
        pp = Q.ppm_of(Y["defQty"], Y["lm"]["recQty"])
        tr = trend(6)
        pr = {r["code"]: r for r in Y["rows"]}

        def dlt(a, b, d=0):
            return "-" if a is None or b is None else f"{a - b:+.{d}f}"

        sec += [dict(title="Quarter Overview", kpis=[kp("PPM", n0(ppm), level(ppm, S["ppmTarget"])), kp("Previous quarter PPM", n0(pp)), kp("Lot rejection", "-" if lm["lotRej"] is None else f"{lm['lotRej']:.1f}%", level(lm["lotRej"], S["lotRejTarget"])), kp("High-risk suppliers", len(hi), "r" if hi else "g")]),
                dict(title="Supplier Scorecard", table=rank_tab),
                dict(title=f"Performance Comparison vs Previous Quarter ({P['from_']} to {P['to']})", table=dict(head=["Metric", "This quarter", "Previous quarter", "Change"], rows=[
                    ["PPM", n0(ppm), n0(pp), dlt(ppm, pp)], ["Lot rejection %", f1(lm["lotRej"]), f1(Y["lm"]["lotRej"]), dlt(lm["lotRej"], Y["lm"]["lotRej"], 1)],
                    ["IQC defect rate %", f1(lm["defRate"], 2), f1(Y["lm"]["defRate"], 2), dlt(lm["defRate"], Y["lm"]["defRate"], 2)], ["8D on-time %", f1(cs["onTimeRate"], 0), f1(Y["cs"]["onTimeRate"], 0), dlt(cs["onTimeRate"], Y["cs"]["onTimeRate"])],
                    ["Defect pcs", n0(dq), n0(Y["defQty"]), dlt(dq, Y["defQty"])]])),
                dict(title="Supplier PPM Change", table=dict(head=["Supplier", "PPM now", "PPM previous", "Change"], rows=[[r["name"], n0(r["ppm"]), n0(pr[r["code"]]["ppm"]) if r["code"] in pr else "-", dlt(r["ppm"], pr[r["code"]]["ppm"] if r["code"] in pr else None)] for r in vis if r["ppm"] is not None])),
                dict(title="Quality Improvement Trend (6 months)", line=dict(labels=[b["label"] for b in tr], values=[None if b["ppm"] is None else Q.jsround(b["ppm"]) for b in tr], target=S["ppmTarget"])),
                dict(title="Supplier Risk Review", table=risk_tab), dict(title="Audit Performance", table=audit_tab), dict(title="Strategic Improvement Actions", table=act_tab)]
    key = f"{'custom' if custom else kind}:{per['from_']}"
    comment = ((notes or {}).get("report:" + key) or {}).get("comment", "")
    return dict(title=title, type=kind, key=key, per=per, sections=sec, conclusions=conc, comment=comment, sample=bool(data.get("meta", {}).get("sample")))
