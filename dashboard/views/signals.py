"""Signals: today's ranking (buy / sell / not held), predictive power by horizon, one company's signal history."""

import plotly.graph_objects as go
import streamlit as st

import data
import ui

FAMILIES = ["combined", "news", "sec", "finbert", "lm", "uncertainty", "tone_change", "news_summary"]


def render():
    ui.header("Signals", "Each company gets a daily score from the mood of its recent news and filings. The strategy buys "
                         "the highest-scoring third and sells short the lowest-scoring third.")
    r = data.readiness()
    if not r.signals_final:
        ui.awaiting_gold("Signals", r)
        return
    ui.how_to_read(
        f"A score above 0 means a company's recent text was <b>more positive than usual for that company</b>, and "
        f"below 0 more negative. Each text counts for less as it ages: its weight halves every "
        f"{data.CFG.signals.half_life_trading_days:g} trading days, and it is dropped after "
        f"{data.CFG.signals.max_age_trading_days}. A company with no recent text has no score (blank, not zero).")

    bt = data.CFG.backtest
    fams = [f for f in FAMILIES if f in ui.FAMILY]
    fam = st.selectbox("Signal", fams, index=fams.index(bt.primary_signal), format_func=ui.FAMILY.get,
                       help="The main signal is the one the strategy uses. The others are variations, tested for comparison.")

    # ---- current ranking
    lat = data.panel_latest(fam)
    if lat.empty:
        ui.unavailable("No current signal", "No company has a recent event for this signal.")
    else:
        k = max(1, int(len(lat) * bt.quantile + 1e-6))  # same rounding as the backtest engine: 30 -> 10
        lat["position"] = "Not held"
        lat.loc[lat.index[:k], "position"] = "Buy"
        lat.loc[lat.index[-k:], "position"] = "Sell short"
        colours = {"Buy": ui.POS, "Sell short": ui.NEG, "Not held": ui.FAINT}
        fig = go.Figure()
        for pos in ["Buy", "Not held", "Sell short"]:
            s = lat[lat.position == pos]
            fig.add_bar(x=s.ticker, y=s.signal, name=pos, marker_color=colours[pos],
                        customdata=s.n_events, hovertemplate="%{x}: score %{y:+.2f} · %{customdata:.0f} recent texts<extra></extra>")
        fig.update_layout(yaxis_title="score (z)", xaxis=dict(categoryorder="array", categoryarray=list(lat.ticker)),
                          hovermode="closest", bargap=0.25)
        ui.chart(fig, 360, f"Ranking on {lat.trading_date.iloc[0]}",
                 f"{len(lat)} companies have a score · buy the top {k}, sell short the bottom {k}")

    # ---- predictive power
    st.subheader("Does the score predict the next days' returns?")
    ic = data.table("panel_ic.csv")
    if not ic.empty:
        sub = ic[ic.family == fam].copy()
        sub["period"] = sub.split.map(ui.SPLIT_SHORT)
        fig = go.Figure()
        for i, sp in enumerate(["in_sample", "out_of_sample", "holdout_2026"]):
            s = sub[sub.split == sp]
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
            "t-statistic": st.column_config.NumberColumn(format="%+.2f", help="|t| ≥ 2 is the usual bar for 'not just luck'"),
            "Days with positive link": st.column_config.NumberColumn(format="percent")})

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
    m = p.merge(fwd[["trading_date", f"car_ff_tr_{h}"]], on="trading_date", how="left")
    fig = go.Figure()
    fig.add_scatter(x=m.trading_date, y=m[f"car_ff_tr_{h}"], name=f"Return over next {h} days (vs. market factors)",
                    yaxis="y2", line=dict(color=ui.FAINT, width=1))
    fig.add_scatter(x=m.trading_date, y=m[f"sig_{fam}"], name="Signal score", line=dict(color=ui.ACCENT, width=1.8))
    fig.update_layout(yaxis=dict(title="signal score (z)"),
                      yaxis2=dict(title="later return", overlaying="y", side="right", tickformat=".0%", showgrid=False))
    ui.chart(fig, 380, f"{t}: signal score and what happened next",
             "Gaps in the blue line are periods with no recent news or filings")
