"""News mood: FinBERT and word-list (Loughran–McDonald) scores per company, trends, SEC vs news, scored headlines."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui

SEC_TYPES = {"earnings_press_release", "mdna", "risk_factors", "full_text", "full_text_8k"}


def _all_months(months):
    """Every calendar month from the first to the last, so gaps in the data show as gaps instead of straight lines."""
    return pd.period_range(months.min(), months.max(), freq="M").astype(str).tolist()


def render():
    ui.header("News mood", "How positive or negative each company's news headlines and SEC filings were, measured "
                           "two ways.")
    ui.how_to_read(
        "<b>FinBERT</b> is a language model trained on financial text. For each text it gives the chance that the text "
        "is positive, neutral or negative; the <b>score</b> is positive minus negative, from −1 to +1. The "
        "<b>word-list</b> method (Loughran–McDonald) counts finance-specific positive and negative words. Two methods "
        "that agree are more trustworthy than one.")
    r = data.readiness()
    uni = data.universe()
    labels = {x.ticker: f"{x.ticker} · {x.company_name}" for x in uni.itertuples()}
    ticker = st.selectbox("Company", list(labels), format_func=labels.get)

    if not r.gold_final:
        ui.awaiting_gold("Mood scores", r)
        st.subheader("Headlines (mood not yet scored)")
        h = data.headlines(ticker)
        if h.empty:
            ui.unavailable("No headlines", f"No news records for {ticker} in the available free sources.")
        else:
            st.dataframe(h, hide_index=True, width="stretch",
                         column_config={"document_url": st.column_config.LinkColumn("Link", display_text="Open")})
        return

    g = data.gold_ticker(ticker)
    if g.empty:
        ui.unavailable("No scored text", f"No scored text for {ticker}.")
        return
    g["month"] = g["actionable_trading_date"].str[:7]
    g["group"] = g["unit_type"].map(lambda u: "SEC filings" if u in SEC_TYPES else "News")
    fb = g.dropna(subset=["finbert_net"])
    c = st.columns(4)
    ui.kpi(c[0], "Texts scored", f"{len(g):,}",
           f"{(g.group == 'News').sum():,} news · {(g.group == 'SEC filings').sum():,} from SEC filings", lead=True)
    ui.kpi(c[1], "Average FinBERT score", ui.num(fb.finbert_net.mean()), "−1 negative · +1 positive")
    ui.kpi(c[2], "Average word-list tone", ui.num(g.lm_tone.mean()),
           f"from {g.lm_tone.notna().sum():,} texts that contain mood words")
    ui.kpi(c[3], "Uncertainty words", f"{g.lm_uncertainty_pct.mean():.2f}%", "share of all words, e.g. 'may', 'unclear'")

    present = sorted(fb.unit_type.unique())
    types = st.multiselect("Text types", sorted(g.unit_type.unique()), default=present,
                           format_func=lambda u: ui.UNIT.get(u, u))
    sub = fb[fb.unit_type.isin(types)]
    if not sub.empty:
        m = sub.groupby("month")[["finbert_positive", "finbert_negative", "finbert_neutral"]].mean()
        m = m.reindex(_all_months(g.month)).rename_axis("month").reset_index()  # months without text stay empty
        fig = go.Figure()
        for col, colr, lab in (("finbert_positive", ui.POS, "Positive"), ("finbert_neutral", "#D0D5DD", "Neutral"),
                               ("finbert_negative", ui.NEG, "Negative")):
            fig.add_bar(x=m.month, y=m[col], name=lab, marker_color=colr, marker_line_width=0)
        fig.update_layout(barmode="stack", bargap=0.08, yaxis_tickformat=".0%", yaxis_range=[0, 1])
        ui.chart(fig, 340, "Share of positive, neutral and negative text each month",
                 "Average of FinBERT's probabilities · blank months have no scored text")

    a, b = st.columns(2)
    with a:
        t = g[g.unit_type.isin(types)].groupby(["month", "group"])["lm_tone"].mean().reset_index()
        fig2 = go.Figure()
        months = _all_months(g.month)
        for grp, s in t.groupby("group"):
            s = s.set_index("month").reindex(months)
            fig2.add_scatter(x=months, y=s.lm_tone, name=grp, mode="lines+markers", marker=dict(size=4),
                             line=dict(color=ui.ACCENT if grp == "SEC filings" else ui.FAINT, width=1.4))
        fig2.add_hline(y=0, line_color=ui.BORDER)
        fig2.update_layout(yaxis_title="tone (−1 to +1)", legend=dict(y=-0.15, yanchor="top"))
        ui.chart(fig2, 320, "Word-list tone by month", "News vs SEC filings")
    with b:
        bx = g.dropna(subset=["finbert_net"])
        fig3 = go.Figure()
        for u, s in bx.groupby("unit_type"):
            fig3.add_box(y=s.finbert_net, name=ui.UNIT.get(u, u), boxpoints=False,
                         marker_color=ui.ACCENT if u in SEC_TYPES else ui.MUTED, line=dict(width=1.2))
        fig3.update_layout(showlegend=False, yaxis_title="FinBERT score", hovermode="closest")
        ui.chart(fig3, 320, "FinBERT score by type of text", "Box = middle half of texts; line = median")

    st.subheader("Headlines and their scores")
    hd = data.gold_headlines(ticker)
    if hd.empty:
        ui.unavailable("No headlines", f"{ticker} has no matched news headlines in the free sources.")
    else:
        st.dataframe(hd.assign(publisher=hd.publisher.fillna("—"), source=hd.source.str.replace("_", " ")), hide_index=True, width="stretch", height=460,
                     column_config={
                         "actionable_trading_date": st.column_config.TextColumn("Trading day used",
                                                                                help="The first trading day the headline could have been acted on"),
                         "source": st.column_config.TextColumn("Feed"),
                         "publisher": st.column_config.TextColumn("Publisher"),
                         "headline": st.column_config.TextColumn("Headline", width="large"),
                         "finbert_positive": st.column_config.ProgressColumn("Positive", min_value=0, max_value=1, format="percent"),
                         "finbert_negative": st.column_config.ProgressColumn("Negative", min_value=0, max_value=1, format="percent"),
                         "finbert_neutral": st.column_config.ProgressColumn("Neutral", min_value=0, max_value=1, format="percent"),
                         "lm_tone": st.column_config.NumberColumn("Word-list tone", format="%+.2f"),
                         "document_url": st.column_config.LinkColumn("Link", display_text="Open")})
    st.caption("FinBERT scores headlines, earnings press releases and the management discussion section of filings "
               "(long texts are sampled in up to 6 windows). The word list covers all text. Word-list tone is blank, not "
               "zero, when a text has no mood words.")
