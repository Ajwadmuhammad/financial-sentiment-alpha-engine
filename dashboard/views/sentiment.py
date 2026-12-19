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
    ui.header("News & sentiment", "Browse recent headlines and see how the model interpreted their tone.")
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
    headlines = data.gold_headlines(ticker, limit=60)
    st.subheader("Latest scored headlines")
    if headlines.empty:
        st.info(f"No scored headlines are available for {ticker}.")
    else:
        newest = ui.display_date(headlines["published_date"].iloc[0])
        st.caption(f"Latest scored headline for {ticker} · {newest}. The score runs from −1 (negative) "
                   "to +1 (positive). The trading day is the first date the model could use the headline.")
        st.dataframe(headlines, hide_index=True, width="stretch", height=360,
                     column_order=["published_date", "headline", "finbert_label", "finbert_net", "publisher",
                                   "document_url", "actionable_trading_date"],
                     column_config={
                         "published_date": "Published (UTC)",
                         "headline": st.column_config.TextColumn("Headline", width="large"),
                         "finbert_label": "Tone",
                         "finbert_net": st.column_config.NumberColumn("Score", format="%+.2f"),
                         "publisher": "Publisher",
                         "document_url": st.column_config.LinkColumn("Article", display_text="Open"),
                         "actionable_trading_date": "Trading day used",
                     })

    with st.expander("How scores were calculated and how they changed over time"):
        st.caption("FinBERT estimates positive, neutral and negative tone. Its score subtracts the negative estimate "
                   "from the positive estimate. The Loughran–McDonald word list measures tone using finance terms.")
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
            ui.chart(fig, 340, "Average tone estimates by month",
                     "Monthly averages of model estimates. Blank months have no scored text.")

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
