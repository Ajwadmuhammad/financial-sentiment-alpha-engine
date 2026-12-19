"""Signals: today's ranking (buy / sell / not held), predictive power by horizon, one company's signal history."""

import plotly.graph_objects as go
import pandas as pd
import streamlit as st

import data
import ui

FAMILIES = ["combined", "news", "sec", "finbert", "lm", "uncertainty", "tone_change", "news_summary"]


def render():
    ui.header("Stock rankings", "See how recent news and filings rank each stock in the research model.")
    r = data.readiness()
    if not r.signals_final:
        ui.awaiting_gold("Signals", r)
        return
    st.caption("A positive score indicates more positive tone relative to earlier texts of the same type. "
               "Recent texts receive more weight, and stocks with no recent score are left out.")

    bt = data.CFG.backtest
    fams = [f for f in FAMILIES if f in ui.FAMILY]
    fam = st.selectbox("Ranking method", fams, index=fams.index(bt.primary_signal), format_func=ui.FAMILY.get)
    if fam != bt.primary_signal:
        st.caption("This method is included for comparison. The main strategy uses combined news and filings.")

    # ---- current ranking
    lat = data.panel_latest(fam)
    if lat.empty:
        ui.unavailable("No current signal", "No company has a recent event for this signal.")
    else:
        k = max(1, int(len(lat) * bt.quantile + 1e-6))  # same rounding as the backtest engine: 30 -> 10
        groupable = len(lat) >= data.CFG.signals.min_names_cross_section
        lat["group"] = "Middle group" if groupable else "Rank only"
        if groupable:
            lat.loc[lat.index[:k], "group"] = "Top group"
            lat.loc[lat.index[-k:], "group"] = "Bottom group"
        colours = {"Top group": ui.POS, "Bottom group": ui.NEG, "Middle group": ui.FAINT, "Rank only": ui.MUTED}
        fig = go.Figure()
        for group, colour in colours.items():
            s = lat[lat.group == group]
            if s.empty:
                continue
            fig.add_bar(x=s.ticker, y=s.signal, name=group, marker_color=colour,
                        customdata=s.n_events, hovertemplate="%{x}: score %{y:+.2f} · %{customdata:.0f} recent texts<extra></extra>")
        fig.update_layout(yaxis_title="Sentiment score", xaxis=dict(categoryorder="array", categoryarray=list(lat.ticker)),
                          hovermode="closest", bargap=0.25)
        ui.chart(fig, 360, f"Ranking on {lat.trading_date.iloc[0]}",
                 f"{len(lat)} companies have a score")
        with st.expander("View the full stock ranking"):
            st.dataframe(lat.assign(rank=range(1, len(lat) + 1)), hide_index=True, width="stretch",
                         column_order=["rank", "ticker", "signal", "n_events", "group"],
                         column_config={
                             "rank": "Rank", "ticker": "Ticker", "group": "Group",
                             "signal": st.column_config.NumberColumn("Sentiment score", format="%+.2f"),
                             "n_events": st.column_config.NumberColumn("Recent texts", format="%d"),
                         })
        if groupable:
            st.caption("These are research rankings for the displayed session. The strategy simulation selects "
                       "the top and bottom groups on scheduled rebalance dates.")
        else:
            st.caption("Too few companies have a score to form simulated groups.")

    # ---- predictive power
    st.subheader("Does the score predict the next days' returns?")
    ic = data.table("panel_ic.csv")
    sub = ic[ic.family == fam].dropna(subset=["mean_ic"]).copy() if not ic.empty else pd.DataFrame()
    if sub.empty:
        st.info("Predictive results are unavailable for this method. Choose another ranking method to compare.")
    else:
        sub["period"] = sub.split.map(ui.SPLIT_SHORT)
        fig = go.Figure()
        for i, sp in enumerate(["in_sample", "out_of_sample", "holdout_2026"]):
            s = sub[sub.split == sp]
            if s.empty:
                continue
            fig.add_bar(x=s.horizon.astype(str) + " day" + (s.horizon > 1).map({True: "s", False: ""}), y=s.mean_ic,
                        name=ui.SPLIT[sp], marker_color=[ui.FAINT, ui.MUTED, ui.ACCENT][i],
                        customdata=s.t_nw, hovertemplate="%{x}: %{y:+.3f} (t = %{customdata:+.2f})<extra>%{fullData.name}</extra>")
        fig.update_layout(barmode="group", yaxis_title="average rank correlation", hovermode="closest",
                          xaxis_title="how many trading days ahead")
        ui.chart(fig, 340, "Correlation between today's ranking and later returns",
                 "0 = no link. Values are small in finance; what matters is whether the sign holds across periods")
        tbl = sub[["period", "horizon", "mean_ic", "t_nw", "ic_positive_share", "n_dates"]].rename(columns={
            "period": "Period", "horizon": "Days ahead", "mean_ic": "Avg correlation", "t_nw": "t-statistic",
            "ic_positive_share": "Days with positive link", "n_dates": "Days measured"})
        st.dataframe(tbl, hide_index=True, width="stretch", column_config={
            "Avg correlation": st.column_config.NumberColumn(format="%+.3f"),
            "t-statistic": st.column_config.NumberColumn(format="%+.2f"),
            "Days with positive link": st.column_config.NumberColumn(format="percent")})
        st.caption("A positive correlation means higher-ranked stocks tended to have higher later returns. "
                   "The t-statistic shows how large that estimate is relative to its uncertainty.")

    # ---- one company
    st.subheader("One company over time")
    uni = data.universe()
    labels = {x.ticker: f"{x.ticker} · {x.company_name}" for x in uni.itertuples()}
    c1, c2 = st.columns([2, 2])
    t = c1.selectbox("Company", list(labels), format_func=labels.get)
    h = c2.segmented_control("Compare with the return over the next", [1, 3, 5, 10], default=5,
                             format_func=lambda d: f"{d} day" + ("s" if d > 1 else ""))
    p = data.panel_ticker(t)
    fwd = data.forward_ticker(t)
    if p.empty:
        ui.unavailable("No history", f"No signal history for {t}.")
        return
    h = h or 5
    return_col = f"car_ff_tr_{h}"
    score_col = f"sig_{fam}"
    if score_col not in p or p[score_col].dropna().empty:
        st.info(f"No ranking scores are available for {t} with this method.")
        return
    m = p[["trading_date", score_col]]
    if return_col in fwd:
        m = m.merge(fwd[["trading_date", return_col]], on="trading_date", how="left")
    fig = go.Figure()
    if return_col in m and m[return_col].notna().any():
        fig.add_scatter(x=m.trading_date, y=m[return_col], name=f"Next {h} days, after market adjustment",
                        yaxis="y2", line=dict(color=ui.FAINT, width=1))
        fig.update_layout(yaxis2=dict(title="Later return", overlaying="y", side="right", tickformat=".0%",
                                     showgrid=False))
    else:
        st.caption("Later factor-adjusted returns are unavailable for this selection.")
    fig.add_scatter(x=m.trading_date, y=m[score_col], name="Ranking score", line=dict(color=ui.ACCENT, width=1.8))
    fig.update_layout(yaxis=dict(title="Ranking score"))
    ui.chart(fig, 380, f"{t}: signal score and what happened next",
             "Gaps in the blue line are periods with no recent news or filings")
