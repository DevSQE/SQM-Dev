"""Look and small building blocks of the approved HTML dashboard, for Streamlit.

Tables, KPI tiles, chips and the menu are HTML rendered by one small component; clicking an element that has
data-act="command:argument" calls the handler given to `html()`. All text from the data must go through esc().
"""
import base64
import html as _html
import pathlib
from contextlib import contextmanager

import plotly.graph_objects as go
import streamlit as st

from . import core as Q
from .reports import level, n0  # noqa: F401  (re-exported for app.py)

C = dict(navy="#0B2A4A", navy2="#153E6B", blue="#2F6DB5", blue2="#7FA6D6", gray="#8A94A6", green="#1E8E3E", amber="#E8A800", red="#D32F2F", grid="#E3E8EF")
FONT = '"Segoe UI",system-ui,Arial,sans-serif'
CSS = (pathlib.Path(__file__).parent / "style.css").read_text(encoding="utf-8")

_JS = """
export default function({ data, parentElement, setTriggerValue }) {
  const root = parentElement.querySelector('.sqm');
  if (root.__html !== data.html) { root.innerHTML = data.html; root.__html = data.html; }
  root.querySelectorAll('[data-act]').forEach(el => { if (!/^(BUTTON|INPUT)$/.test(el.tagName)) el.tabIndex = 0; });
  const fire = e => { const el = e.target.closest('[data-act]'); if (el && !el.disabled) setTriggerValue('act', el.dataset.act); };
  root.onclick = fire;
  root.onkeydown = e => { if (e.key === 'Enter' && !/^(BUTTON|INPUT)$/.test(e.target.tagName)) fire(e); };
  if (data.top !== undefined && window.__sqmPage !== data.top) {
    window.__sqmPage = data.top;
    const m = document.querySelector('[data-testid="stMain"]'); if (m) m.scrollTop = 0;
  }
  if (data.scroll && root.__scroll !== data.scroll) { root.__scroll = data.scroll; setTimeout(() => root.scrollIntoView({ behavior: 'smooth', block: 'center' }), 150); }
}
"""
_component = st.components.v2.component("sqm_html", html='<div class="sqm"></div>', js=_JS, isolate_styles=False)


def inject_css():
    st.html(f"<style>{CSS}</style>")


def html(markup, key, on_act, **extra):
    """Clickable HTML. on_act(command, argument) runs as a callback, before the page is redrawn."""
    def changed():
        act = st.session_state[key].act
        if act:
            cmd, _, arg = act.partition(":")
            on_act(cmd, arg)
    _component(data=dict(html=markup, **extra), key=key, on_act_change=changed)


def static(markup):
    st.html(f'<div class="sqm">{markup}</div>')


# ------------------------------------------------------------------ html pieces
def esc(v):
    return _html.escape("" if v is None else str(v), quote=True)


def fx(v, d=1, suffix=""):
    return "-" if v is None else f"{v:.{d}f}{suffix}"


def kpi(label, value, sub="", cls="x", act=None):
    a = f' data-act="{esc(act)}"' if act else ""
    return f'<div class="kpi {cls}"{a}><div class="kl">{esc(label)}</div><div class="kv">{esc(value)}</div><div class="ks">{esc(sub) or "&nbsp;"}</div></div>'


def kgrid(*items):
    return '<div class="kgrid">' + "".join(items) + "</div>"


def chip(txt, cls="x"):
    return f'<span class="chip {cls}">{esc(txt)}</span>'


def risk_chip(r):
    return chip(r, dict(High="r", Medium="a", Low="g").get(r, "x"))


def grade_chip(g):
    return chip(g, dict(A="g", B="g2", C="a", D="r").get(g, "x"))


def sev_chip(s):
    return chip(s, dict(Critical="r", Major="a").get(s, "x"))


def result_cls(r):
    return dict(Pass="g", Conditional="a").get(r, "r")


def cell(txt, cls):
    return f'<span class="cell {cls}">{esc(txt)}</span>'


def link(code, name):
    return f'<a class="lnk" data-act="sup:{esc(code)}">{esc(name)}</a>'


def head(title, unit=""):
    return f'<div class="chd"><h3>{esc(title)}</h3>' + (f'<span class="unit">{unit}</span>' if unit else "") + "</div>"


def card(title, unit, inner, cls=""):
    return f'<div class="card {cls}">{head(title, unit)}{inner}</div>'


def note(txt):
    return f'<div class="note">{txt}</div>'


def pill(txt, act, on=False, small=False):
    return f'<button class="pill{" on" if on else ""}{" sm" if small else ""}" data-act="{esc(act)}">{txt}</button>'


def table(heads, rows, num=(), cls=""):
    """heads: str (plain text) or (html text, sort key, arrow); rows: list of cells (html), or dict(cells=, act=, sel=)."""
    right = lambda i: ' style="text-align:right"' if i in num else ""
    th = "".join(f'<th{right(i)}>{esc(h)}</th>' if isinstance(h, str) else f'<th class="sortable"{right(i)} data-act="sort:{h[1]}">{esc(h[0])}</th>' for i, h in enumerate(heads))
    body = []
    for r in rows:
        r = r if isinstance(r, dict) else dict(cells=r)
        a = f' class="rowlink{" sel" if r.get("sel") else ""}" data-act="{esc(r["act"])}"' if r.get("act") else ""
        body.append(f"<tr{a}>" + "".join(f"<td{right(i)}>{c}</td>" for i, c in enumerate(r["cells"])) + "</tr>")
    if not body:
        body = [f'<tr><td colspan="{len(heads)}" class="empty">No data for the selected filters.</td></tr>']
    return f'<div class="tw{" long" if len(body) > 40 else ""}"><table class="t {cls}"><thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def alert_list(items, act=lambda a: None):
    li = []
    for a in items:
        t = act(a)
        li.append(f'<li class="{a["sev"]}"' + (f' data-act="{esc(t)}"' if t else ' style="cursor:default"') + f'><b>{esc(a["cat"])}</b> {esc(a["text"])}</li>')
    return '<ul class="alist">' + "".join(li) + "</ul>"


def photo_uri(b):
    mime = "png" if b[:4] == b"\x89PNG" else "gif" if b[:3] == b"GIF" else "webp" if b[8:12] == b"WEBP" else "bmp" if b[:2] == b"BM" else "jpeg"
    return f"data:image/{mime};base64," + base64.b64encode(b).decode()


@contextmanager
def widget_card(key, title, unit="", foot=""):
    """A white card that can hold charts and native widgets."""
    with st.container(key="card_" + key, height="stretch"):
        if title:
            static(head(title, unit))
        yield
        if foot:
            static(note(foot))


# ------------------------------------------------------------------ charts
def _short(s, n):
    return s if len(s) <= n else s[:n - 1] + ".."


def chart(key, labels, series, unit="", unit2="", target=None, target_label="Target", target_axis=1, stacked=False, max2=None, height=260, on_click=None, label_len=14):
    """series: dict(name, data, type='bar'|'line', color, axis=1|2, fmt). on_click(index) is called when a point is clicked."""
    many = len(labels) > 16
    fig = go.Figure()
    xs = list(range(len(labels)))  # positions, so that equal shortened labels stay separate
    for s in series:
        fmt = s.get("fmt", n0)
        txt = None if many else ["" if v is None else fmt(v) for v in s["data"]]
        hover = "%{customdata}: %{y:,}<extra>" + s["name"] + "</extra>"
        yaxis = "y2" if s.get("axis") == 2 else "y"
        if s.get("type") == "bar":
            fig.add_bar(x=xs, y=s["data"], name=s["name"], marker_color=s["color"], yaxis=yaxis, text=txt, textposition="inside" if stacked else "outside", textangle=0,
                        textfont=dict(size=10), customdata=labels, hovertemplate=hover, cliponaxis=False)
        else:
            fig.add_scatter(x=xs, y=s["data"], name=s["name"], mode="lines+markers" if many else "lines+markers+text", line=dict(color=s["color"], width=2), marker=dict(size=4 if many else 8),
                            yaxis=yaxis, text=txt, textposition="top center", textfont=dict(size=10), connectgaps=True, customdata=labels, hovertemplate=hover, cliponaxis=False)
    if target is not None and labels:
        fig.add_scatter(x=[-0.5, len(labels) - 0.5], y=[target, target], name=target_label, mode="lines", line=dict(color=C["red"], width=2, dash="dash"), yaxis="y2" if target_axis == 2 else "y", hoverinfo="skip")

    def top(axis):
        v = [x for s in series if s.get("axis", 1) == axis for x in s["data"] if x is not None]
        if stacked:
            v = [sum(t) for t in zip(*(s["data"] for s in series))]
        if target is not None and target_axis == axis:
            v.append(target)
        return max(v, default=0) * 1.12 or 1
    ax = lambda t: dict(title=dict(text=t, font=dict(size=11, color="#5F6C7B")), tickfont=dict(size=11, color="#5F6C7B"), zeroline=False, fixedrange=True)
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="#fff", plot_bgcolor="#fff", font=dict(family=FONT, size=11, color="#1B2733"), barmode="stack" if stacked else "group", bargap=0.35 if len(labels) > 5 else 0.6,
                      legend=dict(orientation="h", x=0.5, xanchor="center", y=0, yref="container", yanchor="bottom"), clickmode="event+select", dragmode=False,
                      xaxis=dict(tickvals=xs, ticktext=[_short(str(l), label_len) for l in labels], range=[-0.5, len(labels) - 0.5], showgrid=False, tickfont=dict(size=10, color="#5F6C7B"), fixedrange=True, automargin=True, showline=True, linecolor=C["grid"], zeroline=False, tickangle=-35, ticklabeloverflow="allow", title=dict(text=" ", standoff=4, font=dict(size=16))),
                      yaxis=dict(range=[0, top(1)], gridcolor=C["grid"], automargin=True, tickformat=",", **ax(unit)))
    if many:
        step = -(-len(labels) // 16)
        fig.update_xaxes(tickvals=xs[::step], ticktext=[str(l) for l in labels[::step]])
    if any(s.get("axis") == 2 for s in series):
        fig.update_layout(yaxis2=dict(tickmode="auto", nticks=6, overlaying="y", side="right", showgrid=False, range=[0, max2 * 1.08 if max2 else top(2)], automargin=True, **ax(unit2)))
        if max2:
            fig.update_layout(yaxis2_dtick=max2 / 5)
    kw = {}
    if on_click:
        def picked():
            pts = st.session_state[key].selection.points
            if pts:
                on_click(pts[0]["point_index"])
        kw = dict(on_select=picked, selection_mode="points")
    st.plotly_chart(fig, theme=None, key=key, config=dict(displayModeBar=False), **kw)


def hbar(key, labels, values, total, height=280):
    """Horizontal bars with the full names, largest on top."""
    fig = go.Figure(go.Bar(x=values, y=list(range(len(labels))), orientation="h", marker_color=C["navy2"], text=[f"{v} ({Q.jsround(v / total * 100)}%)" for v in values], textposition="outside", textfont=dict(size=11), customdata=labels, hovertemplate="%{customdata}: %{x:,}<extra></extra>", cliponaxis=False))
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=8, b=8), paper_bgcolor="#fff", plot_bgcolor="#fff", font=dict(family=FONT, size=11, color="#1B2733"), bargap=0.4, dragmode=False,
                      xaxis=dict(visible=False, range=[0, max(values, default=0) * 1.25 or 1], fixedrange=True),
                      yaxis=dict(tickvals=list(range(len(labels))), ticktext=[_short(str(l), 34) for l in labels], range=[len(labels) - 0.5, -0.5], automargin=True, fixedrange=True, ticks="", tickfont=dict(size=11)))
    st.plotly_chart(fig, theme=None, key=key, config=dict(displayModeBar=False))


def donut(key, labels, values, colors, height=250):
    total = sum(values)
    fig = go.Figure(go.Pie(labels=labels, values=values, hole=.55, sort=False, marker=dict(colors=colors, line=dict(color="#fff", width=2)), insidetextfont=dict(color="#fff", size=11), outsidetextfont=dict(size=10), textposition="auto", insidetextorientation="horizontal",
                           text=[f"{v} ({Q.jsround(v / total * 100)}%)" if v and total else "" for v in values], textinfo="text", hovertemplate="%{label}: %{value}<extra></extra>"))
    fig.update_layout(height=height, margin=dict(l=8, r=8, t=26, b=8), paper_bgcolor="#fff", font=dict(family=FONT, size=11, color="#1B2733"), legend=dict(orientation="h", x=0.5, xanchor="center", y=-0.05, yanchor="top"))
    st.plotly_chart(fig, theme=None, key=key, config=dict(displayModeBar=False))


def pareto_chart(key, p, on_click=None, height=280):
    rows = p["rows"][:10]
    chart(key, [r["label"] for r in rows], [dict(name="Defect qty", type="bar", color=C["navy2"], data=[r["qty"] for r in rows]),
                                            dict(name="Cumulative %", axis=2, color=C["amber"], data=[round(r["cum"], 1) for r in rows], fmt=lambda v: f"{Q.jsround(v)}%")],
          unit="Defect qty (pcs)", unit2="Cumulative %", max2=100, height=height, on_click=on_click)


def ppm_chart(key, labels, values, target, height=270):
    chart(key, labels, [dict(name="PPM", color=C["navy2"], data=values)], unit="PPM", target=target, target_label=f"Target {target}", height=height)
