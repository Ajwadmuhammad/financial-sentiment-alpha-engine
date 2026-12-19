"""Shared look-and-feel: light report-style theme, metric cards, page headers, plain-English labels, Plotly template."""

import html
import math
from datetime import date

import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

# ------------------------------------------------------------------ palette
BG, SURFACE, BORDER, GRID = "#F6F7F9", "#FFFFFF", "#E4E7EC", "#EEF0F3"
TEXT, MUTED, FAINT = "#101828", "#5D6B82", "#98A2B3"
ACCENT = "#1F4E8C"            # the one brand colour: main strategy, selected items
POS, NEG = "#2C6FB7", "#D46B1E"   # good / bad (blue / orange: readable for colour-blind users)
WARN = "#B54708"
SERIES = [ACCENT, "#D46B1E", "#5E8C7F", "#8A6FB0", "#B8A04A", "#6C8EBF", "#B5655B", "#7F8EA3"]
FONT = "Inter, 'Segoe UI', system-ui, -apple-system, sans-serif"

pio.templates["report"] = go.layout.Template(layout=go.Layout(
    paper_bgcolor=SURFACE, plot_bgcolor=SURFACE, font=dict(color=TEXT, family=FONT, size=12),
    colorway=SERIES, margin=dict(l=16, r=20, t=56, b=12),
    title=dict(x=0.01, xanchor="left", xref="paper", yref="container", y=0.975, yanchor="top", font=dict(size=14, color=TEXT)),
    xaxis=dict(gridcolor=GRID, zeroline=False, linecolor=BORDER, ticks="outside", tickcolor=BORDER,
               tickfont=dict(color=MUTED), title=dict(font=dict(color=MUTED, size=12))),
    yaxis=dict(gridcolor=GRID, zerolinecolor=BORDER, linecolor="rgba(0,0,0,0)", tickfont=dict(color=MUTED),
               title=dict(font=dict(color=MUTED, size=12))),
    legend=dict(bgcolor="rgba(0,0,0,0)", orientation="h", y=1.0, yanchor="bottom", x=0, title_text="",
                font=dict(color=MUTED)),
    hoverlabel=dict(bgcolor=SURFACE, bordercolor=BORDER, font=dict(color=TEXT, family=FONT)),
    hovermode="x unified"))
pio.templates.default = "report"

CSS = f"""
<style>
html, body, [class*="css"], .stMarkdown, .stDataFrame, button, input, select, textarea {{font-family: {FONT};}}
.block-container {{padding-top: 2.6rem; padding-bottom: 3rem; max-width: 1320px;}}
[data-testid="stVerticalBlockBorderWrapper"] > div {{border-radius: 12px;}}
[data-testid="stSidebar"] {{border-right: 1px solid {BORDER};}}
@media (max-width: 640px) {{
    .block-container {{padding-top: 2rem; padding-left: 1rem; padding-right: 1rem;}}
}}
h1 {{font-size: clamp(1.7rem, 2.45vw, 2.45rem) !important; font-weight: 720 !important;
     letter-spacing: -.035em; padding-bottom: .2rem !important;}}
h2 {{font-size: 1.35rem !important; font-weight: 650 !important; letter-spacing: -.018em;}}
h3 {{font-size: 1.14rem !important; font-weight: 650 !important; letter-spacing: -.01em;}}
[data-testid="stHeaderActionElements"] {{display: none;}}
[data-testid="stSidebarNav"] a span {{font-size: .9rem;}}
[data-testid="stSidebarNavSeparator"] {{display: none;}}
#MainMenu, footer {{visibility: hidden;}}
[data-testid="stPlotlyChart"], [data-testid="stDataFrame"] {{background:{SURFACE}; border:1px solid {BORDER};
    border-radius:8px; padding:0; overflow:hidden; box-sizing:border-box;}}
[data-testid="stDataFrame"] {{padding:0;}}

.subtitle {{color:{MUTED}; font-size:.95rem; margin:-.4rem 0 .9rem; max-width: 880px; line-height:1.45;}}
.statusline {{color:{MUTED}; font-size:.8rem; margin-bottom:1.1rem; display:flex; gap:18px; flex-wrap:wrap;}}
.statusline .dot {{display:inline-block; width:7px; height:7px; border-radius:50%; margin-right:6px; vertical-align:1px;}}
.howto {{border-left:3px solid {BORDER}; padding:2px 0 2px 12px; color:{MUTED}; font-size:.86rem; line-height:1.5;
         margin: .2rem 0 1.2rem; max-width: 980px;}}
.howto b {{color:{TEXT}; font-weight:600;}}

.kpi {{background:{SURFACE}; border:1px solid {BORDER}; border-radius:8px; padding:14px 16px 13px; height:100%;
       min-height:126px; display:flex; flex-direction:column;}}
.kpi .label {{color:{MUTED}; font-size:.82rem; font-weight:600; line-height:1.3;}}
.kpi .value {{color:{TEXT}; font-size:1.55rem; font-weight:650; line-height:1.2; margin-top:4px; letter-spacing:-.01em;
              font-variant-numeric: tabular-nums; overflow-wrap:anywhere;}}
[data-testid="stLogo"] {{height: 2.2rem;}}
.kpi .value.sm {{font-size:1.15rem;}}
.kpi .sub {{color:{MUTED}; font-size:.78rem; margin-top:auto; padding-top:6px; line-height:1.35;}}
.kpi.lead {{border-top:3px solid {ACCENT};}}
.finding {{background:#EAF1FA; border:1px solid #CCDAEC; border-left:4px solid {ACCENT}; border-radius:8px;
          padding:1rem 1.1rem; color:{TEXT}; line-height:1.52;}}
.finding strong {{display:block; font-size:.98rem; margin-bottom:.26rem;}}
.finding p {{margin:0; font-size:.89rem; color:#334765;}}

.answer {{background:{SURFACE}; border:1px solid {BORDER}; border-radius:8px; padding:18px 20px; margin-bottom:14px;}}
.answer .k {{color:{MUTED}; font-size:.75rem; font-weight:600; text-transform:uppercase; letter-spacing:.06em;}}
.answer .v {{color:{TEXT}; font-size:1.12rem; font-weight:600; margin:4px 0 6px; line-height:1.4;}}
.answer .d {{color:{MUTED}; font-size:.9rem; line-height:1.5; max-width:980px;}}

.tag {{display:inline-block; padding:1px 8px; border-radius:4px; font-size:.72rem; font-weight:600; margin-right:4px;
       border:1px solid {BORDER}; color:{MUTED}; background:{BG}; white-space:nowrap;}}
.tag.good {{color:{POS}; border-color:rgba(44,111,183,.35); background:rgba(44,111,183,.06);}}
.tag.bad {{color:{NEG}; border-color:rgba(212,107,30,.35); background:rgba(212,107,30,.06);}}
.tag.warn {{color:{WARN}; border-color:rgba(181,71,8,.3); background:rgba(181,71,8,.05);}}

.notice {{background:{SURFACE}; border:1px solid {BORDER}; border-left:3px solid {WARN}; border-radius:6px;
          padding:12px 16px; color:{TEXT}; font-size:.88rem; line-height:1.5; margin:.3rem 0 .8rem;}}
.notice .t {{font-weight:600; margin-bottom:2px;}}
.small {{color:{MUTED}; font-size:.8rem;}}
.tickers {{font-variant-numeric: tabular-nums; font-size:.88rem; line-height:1.9;}}
.tickers .t {{display:inline-block; min-width:52px; padding:0 6px; margin:0 4px 4px 0; border-radius:4px; text-align:center;
              border:1px solid {BORDER}; background:{BG}; font-weight:600;}}
.brand {{font-weight:700; font-size:1rem; color:{TEXT}; letter-spacing:-.01em;}}
.brand-sub {{color:{MUTED}; font-size:.78rem; margin-top:-2px;}}
</style>
"""


def setup():
    st.markdown(CSS, unsafe_allow_html=True)


# ------------------------------------------------------------ page elements
def header(title: str, subtitle: str = ""):
    st.title(title)
    if subtitle:
        st.markdown(f"<div class='subtitle'>{subtitle}</div>", unsafe_allow_html=True)


def how_to_read(text: str):
    """Short plain-English note on how to read the page."""
    st.markdown(f"<div class='howto'><b>How to read this page.</b> {text}</div>", unsafe_allow_html=True)


def status_line(items):
    """items: list of (text, state) with state in ok / wait / off."""
    col = {"ok": POS, "wait": WARN, "off": FAINT}
    spans = "".join(f"<span><span class='dot' style='background:{col.get(s, FAINT)}'></span>{t}</span>" for t, s in items)
    st.markdown(f"<div class='statusline'>{spans}</div>", unsafe_allow_html=True)


def kpi(col, label: str, value: str, sub: str = "", lead: bool = False, small: bool = False):
    col.markdown(f"<div class='kpi{' lead' if lead else ''}'><div class='label'>{label}</div>"
                 f"<div class='value{' sm' if small else ''}'>{value}</div><div class='sub'>{sub}</div></div>",
                 unsafe_allow_html=True)


def tag(text: str, kind: str = "") -> str:
    return f"<span class='tag {kind}'>{html.escape(text)}</span>"


def pill(text: str, state: str) -> str:
    """Kept for older call sites: a small neutral tag."""
    return tag(text, {"ok": "good", "wait": "warn", "off": ""}.get(state, ""))


def evidence_label(t) -> str:
    if t is None or not math.isfinite(t):
        return "Not enough data"
    if t >= 2:
        return "Positive evidence"
    if t <= -2:
        return "Negative evidence"
    return "No clear edge"


def evidence_tag(t) -> str:
    label = evidence_label(t)
    return tag(label, {"Positive evidence": "good", "Negative evidence": "warn"}.get(label, ""))


def display_date(value) -> str:
    if not value:
        return "Unavailable"
    return date.fromisoformat(str(value)[:10]).strftime("%d %b %Y").lstrip("0")


def factor_finding(result):
    t = result.get("ff_t_alpha")
    alpha = result.get("ff_alpha_annual")
    sessions = result.get("ff_n_days")
    label = evidence_label(t)
    if label == "Not enough data":
        detail = "The study period has too few usable observations to estimate a factor-adjusted return."
    else:
        sample = f" across {int(sessions):,} trading sessions" if sessions is not None and math.isfinite(sessions) else ""
        stats = f"{pct(alpha)} per year after adjusting for market factors (t-statistic {num(t)}{sample})."
        explanation = {
            "No clear edge": "The estimate is too uncertain to establish whether the strategy added value.",
            "Positive evidence": "The estimate is positive and clears this study’s approximate statistical threshold.",
            "Negative evidence": "The estimate is negative and clears this study’s approximate statistical threshold.",
        }[label]
        detail = stats + " " + explanation
    st.markdown(f"<div class='finding'><strong>{html.escape(label)}</strong><p>{html.escape(detail)}</p></div>",
                unsafe_allow_html=True)


def unavailable(title: str, detail: str):
    st.markdown(f"<div class='notice'><div class='t'>{title}</div>{detail}</div>", unsafe_allow_html=True)


def awaiting_gold(what: str, r) -> None:
    prog = f" {r.scored_so_far:,} texts scored so far." if r.scored_so_far else ""
    detail = ("This section will be available when its research files finish rebuilding." if r.gold_final else
              "A complete scoring dataset is required before these results can be shown." + prog)
    unavailable(f"{what} is awaiting a completed build", detail)


def chart(fig, height: int = 340, title: str = "", subtitle: str = ""):
    """Consistent chart frame: left-aligned title with an optional grey explanatory line."""
    if title:
        t = f"<b>{title}</b>" + (f"<br><span style='font-size:12px;color:{MUTED}'>{subtitle}</span>" if subtitle else "")
        fig.update_layout(title=dict(text=t, y=1 - 16 / height), margin=dict(t=80 if subtitle else 54))
    fig.update_layout(height=height)
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False, "modeBarButtonsToRemove":
                                                             ["lasso2d", "select2d", "autoScale2d", "toggleSpikelines"]})


def end_label(fig, x, y, text: str, color: str):
    """Writes a series' name and last value at the right end of its line (instead of relying on a legend)."""
    fig.add_annotation(x=x, y=y, text=text, showarrow=False, xanchor="left", xshift=6,
                       font=dict(color=color, size=12))


# ------------------------------------------------------ plain-English names
SPLIT = {
    "in_sample": "Design years (2019–2022)",
    "out_of_sample": "Test years (2023–2025)",
    "latest_year": "Latest year to date",
    "holdout_2026": "Archived 2026 evaluation",
    "full_2019_2025": "All years 2019–2025",
    "walk_forward_oos_2020_2025": "Walk-forward 2020–2025",
    "walk_forward_holdout_2026": "Archived walk-forward 2026",
}
SPLIT_SHORT = {"in_sample": "Design years", "out_of_sample": "Test years", "holdout_2026": "2026 follow-up",
               "full_2019_2025": "All years", "walk_forward_oos_2020_2025": "Walk-forward 2020–25",
               "walk_forward_holdout_2026": "Walk-forward 2026"}
FAMILY = {
    "combined": "Main signal (news + SEC)",
    "news": "News headlines only",
    "sec": "SEC filings only",
    "finbert": "FinBERT scorer only",
    "lm": "Word-list (LM) scorer only",
    "uncertainty": "Uncertainty words",
    "tone_change": "Change in filing tone",
    "news_summary": "News summaries (exploratory)",
}
UNIT = {
    "headline": "News headline", "news_summary": "News summary", "earnings_press_release": "Earnings press release",
    "mdna": "Management discussion (MD&A)", "risk_factors": "Risk factors", "full_text": "Full filing text",
    "full_text_8k": "Full 8-K text",
}


def strategy_label(s: str) -> str:
    if s == "walk_forward":
        return "Walk-forward (picks the best rule using past years only)"
    if s == "SPY_buy_and_hold":
        return "S&P 500 (SPY), buy and hold"
    if "_h" in s:
        fam, h = s.rsplit("_h", 1)
        days = "day" if h == "1" else f"{h} days"
        return f"{FAMILY.get(fam, fam)} · rebuilt every {days}"
    return s


# ---------------------------------------------------------------- numbers
def pct(x, d=1) -> str:
    return "—" if x is None or x != x else f"{x * 100:+.{d}f}%".replace("-", "−")


def num(x, d=2) -> str:
    return "—" if x is None or x != x else f"{x:+.{d}f}".replace("-", "−") if d >= 0 else str(x)


def plain(x, d=2) -> str:
    return "—" if x is None or x != x else f"{x:.{d}f}".replace("-", "−")
