"""Strategy test: how a strategy would have done, vs the S&P 500, with costs, drawdowns and walk-forward selection."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui


def _metrics_row(s: pd.DataFrame, strategy: str, split: str, kind: str):
    x = s[(s.strategy == strategy) & (s.split == split) & (s.returns == kind)]
    return x.iloc[0] if len(x) else None


def render():
    ui.header("Strategy test", "How each strategy would have done in the past, after trading costs, compared with "
                               "simply holding the S&P 500.")
    r = data.readiness()
    bt = data.CFG.backtest
    if not r.backtest_final:
        ui.awaiting_gold("Strategy test results", r)
        return
    ui.how_to_read(
        f"Each strategy holds equal money long and short, so market moves mostly cancel out. It pays "
        f"{bt.commission_bps + bt.slippage_bps:g} basis points (0.01% each) per trade and {bt.borrow_bps_per_year:g} "
        "basis points a year to borrow shares it sells short. <b>Sharpe ratio</b>: return per unit of risk. "
        "<b>Max drawdown</b>: the worst fall from a previous high. <b>t-statistic</b>: |t| ≥ 2 means unlikely to be luck.")

    summ = data.table("backtest_summary.csv")
    strats = [s for s in data.strategies() if s != "primary_noborrow_for_crosscheck"]
    prim = f"{bt.primary_signal}_h{bt.primary_holding_days}"
    c1, c2 = st.columns(2)
    strat = c1.selectbox("Strategy", strats, index=strats.index(prim) if prim in strats else 0,
                         format_func=ui.strategy_label,
                         help="The main strategy uses the main signal, rebuilt every 5 days. The others are variations.")
    periods = ["in_sample", "out_of_sample", "holdout_2026", "full_2019_2025"] + (
        ["walk_forward_oos_2020_2025", "walk_forward_holdout_2026"] if strat == "walk_forward" else [])
    split = c2.selectbox("Period", periods, index=2 if strat != "walk_forward" else 4, format_func=ui.SPLIT.get)

    net, gross, spy = (_metrics_row(summ, strat, split, "net"), _metrics_row(summ, strat, split, "gross"),
                       _metrics_row(summ, "SPY_buy_and_hold", split, "benchmark"))
    if net is None:
        ui.unavailable("No result", "This strategy has no result for the chosen period.")
    else:
        c = st.columns(5)
        ui.kpi(c[0], "Return per year", ui.pct(net.annual_return),
               f"before costs {ui.pct(gross.annual_return) if gross is not None else '—'}<br>"
               f"S&amp;P 500 {ui.pct(spy.annual_return) if spy is not None else '—'}", lead=True)
        ui.kpi(c[1], "Sharpe ratio", ui.num(net.sharpe),
               f"before costs {ui.num(gross.sharpe) if gross is not None else '—'}<br>"
               f"S&amp;P 500 {ui.num(spy.sharpe) if spy is not None else '—'}")
        ui.kpi(c[2], "Max drawdown", ui.pct(net.max_drawdown),
               f"S&amp;P 500 {ui.pct(spy.max_drawdown) if spy is not None else '—'}")
        ui.kpi(c[3], "Edge after market factors", ui.pct(net.get("ff_alpha_annual")),
               f"{ui.evidence_tag(net.get('ff_t_alpha'))} <span class='small'>t = {ui.num(net.get('ff_t_alpha'))}</span>")
        ui.kpi(c[4], "Winning days · turnover", f"{net.hit_rate * 100:.0f}%",
               f"of days with a position<br>portfolio traded {ui.plain(net.annual_turnover, 0)}× a year")

    d = data.daily_strategy(strat)
    spx = data.prices(("SPY",), d.trading_date.min(), d.trading_date.max()).set_index("trading_date")["adj_close"]
    spx = spx.pct_change().fillna(0)
    nc, gc, mc = (1 + d.net_ret).cumprod() - 1, (1 + d.gross_ret).cumprod() - 1, (1 + spx).cumprod() - 1
    fig = go.Figure()
    ev = data.CFG.evaluation
    for x, lab in ((ev.out_of_sample.start_date, "Test years start"), (ev.final_holdout.start_date, "2026 final test")):
        fig.add_vline(x=x, line_dash="dot", line_color=ui.FAINT, line_width=1)
        fig.add_annotation(x=x, y=1, yref="paper", text=lab, showarrow=False, xanchor="left", xshift=4,
                           font=dict(color=ui.FAINT, size=11))
    fig.add_scatter(x=spx.index, y=mc, name="S&P 500", line=dict(color=ui.FAINT, width=1.5))
    fig.add_scatter(x=d.trading_date, y=gc, name="Before costs", line=dict(color=ui.ACCENT, width=1, dash="dot"), opacity=0.45)
    fig.add_scatter(x=d.trading_date, y=nc, name="After costs", line=dict(color=ui.ACCENT, width=2.2))
    ui.end_label(fig, spx.index[-1], mc.iloc[-1], f"S&P 500 {ui.pct(mc.iloc[-1], 0)}", ui.MUTED)
    ui.end_label(fig, d.trading_date.iloc[-1], nc.iloc[-1], f"Strategy {ui.pct(nc.iloc[-1], 0)}", ui.ACCENT)
    fig.update_layout(yaxis_tickformat=".0%", margin=dict(r=110), legend=dict(y=-0.12, yanchor="top"))
    ui.chart(fig, 420, "Total return since 2019", ui.strategy_label(strat))

    a, b = st.columns(2)
    with a:
        eq = (1 + d.net_ret).cumprod()
        dd = eq / eq.cummax() - 1
        f2 = go.Figure(go.Scatter(x=d.trading_date, y=dd, fill="tozeroy", line=dict(color=ui.NEG, width=1),
                                  fillcolor="rgba(212,107,30,.15)", name="drawdown"))
        f2.update_layout(yaxis_tickformat=".0%", showlegend=False)
        ui.chart(f2, 300, "How far below its previous high", "After costs")
    with b:
        f3 = go.Figure()
        f3.add_scatter(x=d.trading_date, y=d.cost.cumsum(), name="Trading costs", line=dict(color=ui.ACCENT))
        f3.add_scatter(x=d.trading_date, y=d.borrow.cumsum(), name="Borrowing fees", line=dict(color=ui.NEG))
        f3.update_layout(yaxis_tickformat=".0%", legend=dict(y=-0.15, yanchor="top"))
        ui.chart(f3, 300, "Costs paid so far", "Share of the portfolio's value, added up since 2019")

    st.subheader("What if trading cost more or less?")
    cost = data.table("cost_sensitivity.csv")
    if not cost.empty:
        fig = go.Figure()
        for i, sp in enumerate(["in_sample", "out_of_sample", "holdout_2026"]):
            s = cost[cost.split == sp]
            fig.add_scatter(x=s.one_way_cost_bps, y=s.sharpe, name=ui.SPLIT[sp], mode="lines+markers",
                            line=dict(color=[ui.FAINT, ui.MUTED, ui.ACCENT][i]))
        fig.add_vline(x=bt.commission_bps + bt.slippage_bps, line_dash="dot", line_color=ui.FAINT)
        fig.update_layout(xaxis_title="cost per trade (basis points; the dotted line is the assumption used)",
                          yaxis_title="Sharpe ratio after costs", hovermode="closest")
        ui.chart(fig, 320, "Main strategy's Sharpe ratio at different trading costs")

    st.subheader("Walk-forward: choosing the rule using past years only")
    wf = data.table("walk_forward_choices.csv")
    if not wf.empty:
        wf = wf.assign(chosen=wf.chosen_spec.map(ui.strategy_label))
        cols = [c for c in ("test_period", "train_window", "chosen", "train_net_sharpe", "n_eligible_specs") if c in wf]
        st.dataframe(wf[cols],
                     hide_index=True, width="stretch", column_config={
                         "test_period": st.column_config.TextColumn("Year traded"),
                         "train_window": st.column_config.TextColumn("Years used to choose"),
                         "chosen": st.column_config.TextColumn("Rule chosen", width="large"),
                         "train_net_sharpe": st.column_config.NumberColumn("Its past Sharpe", format="%+.2f"),
                         "n_eligible_specs": st.column_config.NumberColumn("Rules compared")})
        st.caption("Each year, the rule with the best after-cost Sharpe ratio in the earlier years is used. This is "
                   "how someone would have had to choose at the time, without knowing the future.")

    with st.expander("All strategies and periods (full table)"):
        t = summ.assign(strategy=summ.strategy.map(ui.strategy_label), split=summ.split.map(ui.SPLIT))
        st.dataframe(t, hide_index=True, width="stretch")
