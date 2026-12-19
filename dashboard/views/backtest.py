"""Compare a historical strategy with the market over the selected study period."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui


def render():
    ui.header("Backtest", "Compare the simulated strategy after trading costs with holding the S&P 500.")
    if not data.readiness().backtest_final:
        st.info("Backtest results are unavailable for the current build.")
        return

    summary = data.table("backtest_summary.csv")
    if summary.empty:
        st.info("The backtest summary is unavailable.")
        return
    bt = data.CFG.backtest
    primary = f"{bt.primary_signal}_h{bt.primary_holding_days}"
    choices = summary.loc[summary["returns"] == "net", "strategy"].drop_duplicates().tolist()
    choices = [choice for choice in choices if choice != "primary_noborrow_for_crosscheck"]
    if not choices:
        st.info("No strategies have results available.")
        return
    fields = st.columns(2)
    strategy = fields[0].selectbox("Strategy", choices, index=choices.index(primary) if primary in choices else 0,
                                   format_func=ui.strategy_label)
    results = summary[(summary["strategy"] == strategy) & (summary["returns"] == "net")]
    recent = data.rolling_backtest(strategy) if strategy != "walk_forward" else None
    periods = results["split"].drop_duplicates().tolist()
    labels = dict(ui.SPLIT)
    if recent:
        periods = ["latest_year", *(key for key in periods if key != "holdout_2026")]
        labels["latest_year"] = f"{recent.year} year to date"
    preferred = next((key for key in ("latest_year", "out_of_sample", "walk_forward_holdout_2026")
                      if key in periods), periods[0])
    period = fields[1].selectbox("Study period", periods, index=periods.index(preferred),
                                 format_func=lambda key: labels.get(key, key))
    if period == "latest_year":
        result, market_result = recent.strategy, recent.benchmark
        start, end = recent.daily["trading_date"].iloc[[0, -1]]
        st.caption(f"Simulated trading sessions · {ui.display_date(start)} to {ui.display_date(end)}")
    else:
        result = results[results["split"] == period].iloc[0]
        market = summary[(summary["strategy"] == "SPY_buy_and_hold") & (summary["split"] == period)]
        market_result = market.iloc[0] if not market.empty else {}

    m = st.columns(3)
    ui.kpi(m[0], "Strategy return per year", ui.pct(result["annual_return"]),
           f"{ui.pct(result.get('total_return'))} over the study period" if pd.notna(result.get("total_return"))
           else "After trading and borrowing costs", lead=True)
    ui.kpi(m[1], "S&P 500 return per year", ui.pct(market_result.get("annual_return")), "Buy-and-hold reference (SPY)")
    ui.kpi(m[2], "Largest loss from a peak", ui.pct(result["max_drawdown"]),
           "Largest percentage drop from an earlier high")
    ui.factor_finding(result)
    t = result.get("ff_t_alpha")

    ev = data.CFG.evaluation
    spans = {
        "in_sample": (ev.in_sample.start_date, ev.in_sample.end_date),
        "out_of_sample": (ev.out_of_sample.start_date, ev.out_of_sample.end_date),
        "holdout_2026": (ev.final_holdout.start_date, ev.final_holdout.end_date),
        "full_2019_2025": (ev.in_sample.start_date, ev.out_of_sample.end_date),
        "walk_forward_oos_2020_2025": ("2020-01-01", ev.out_of_sample.end_date),
        "walk_forward_holdout_2026": (ev.final_holdout.start_date, ev.final_holdout.end_date),
    }
    daily = recent.daily if period == "latest_year" else data.daily_strategy(strategy)
    if period in spans:
        start, end = spans[period]
        daily = daily[daily["trading_date"].between(start, end)]
    if daily.empty:
        st.info("Daily returns are unavailable for this strategy and study period.")
    else:
        show_chart(daily)

    with st.expander("Risk, costs and statistical details"):
        st.write(
            f"The simulation charges {(bt.commission_bps + bt.slippage_bps) / 100:.2f}% of every trade "
            f"and {bt.borrow_bps_per_year / 100:.2f}% per year on borrowed shares."
        )
        st.write(f"**Sharpe ratio:** {ui.num(result.get('sharpe'))}. "
                 "It measures average return relative to how much daily returns vary.")
        st.write("The factor test adjusts for the broad market, stock size, value, and momentum. "
                 "A t-statistic measures the estimate relative to its uncertainty.")
        if pd.notna(t):
            st.write(f"For this period the t-statistic is **{ui.num(t)}**. This study uses an approximate "
                     "threshold of ±2 for evidence in either direction.")
        if pd.notna(result.get("ff_n_days")) and pd.notna(result.get("n_days")):
            st.caption(f"The factor test covers {int(result['ff_n_days']):,} of {int(result['n_days']):,} "
                       "simulated trading sessions. Factor data can end before prices do.")
        costs = data.table("cost_sensitivity.csv")
        if not costs.empty and strategy == primary:
            selected = costs[costs["split"] == period]
            if not selected.empty:
                columns = [name for name in ("one_way_cost_bps", "annual_return", "sharpe") if name in selected]
                st.dataframe(selected[columns].rename(
                    columns={"one_way_cost_bps": "Cost per trade (basis points)",
                             "annual_return": "Annualized return", "sharpe": "Sharpe ratio"}),
                    column_config={"Annualized return": st.column_config.NumberColumn(format="percent")},
                    hide_index=True, width="stretch")

    if strategy == "walk_forward":
        with st.expander("How the rule was selected each year"):
            selections = data.table("walk_forward_choices.csv")
            if not selections.empty:
                selections["chosen_spec"] = selections["chosen_spec"].map(ui.strategy_label)
                st.dataframe(selections, hide_index=True, width="stretch", column_config={
                    "test_period": "Year traded", "train_window": "Years used to choose",
                    "chosen_spec": "Rule selected", "train_net_sharpe": "Earlier Sharpe ratio",
                    "n_eligible_specs": "Rules compared",
                })

    with st.expander("All strategies and study periods"):
        display = summary[summary["strategy"] != "primary_noborrow_for_crosscheck"].copy()
        display["strategy"] = display["strategy"].map(ui.strategy_label)
        display["split"] = display["split"].map(ui.SPLIT).fillna(display["split"])
        display["returns"] = display["returns"].map(
            {"gross": "Before costs", "net": "After costs", "benchmark": "Benchmark"}
        )
        st.dataframe(display, hide_index=True, width="stretch",
                     column_order=["strategy", "split", "returns", "annual_return", "sharpe",
                                   "max_drawdown", "ff_alpha_annual", "ff_t_alpha"],
                     column_config={
                         "strategy": "Strategy", "split": "Study period", "returns": "Return basis",
                         "annual_return": st.column_config.NumberColumn("Return per year", format="percent"),
                         "sharpe": st.column_config.NumberColumn("Sharpe ratio", format="%.2f"),
                         "max_drawdown": st.column_config.NumberColumn("Largest loss from a peak", format="percent"),
                         "ff_alpha_annual": st.column_config.NumberColumn("Factor-adjusted return", format="percent"),
                         "ff_t_alpha": st.column_config.NumberColumn("t-statistic", format="%+.2f"),
                     })
        st.caption("Blank factor statistics indicate that an estimate was unavailable or does not apply.")


def show_chart(daily):
    first, last = daily["trading_date"].iloc[[0, -1]]
    market_returns = data.benchmark_returns(daily["trading_date"]).dropna()
    start = (pd.Timestamp(first) - pd.Timedelta(days=1)).date().isoformat()
    fig = go.Figure()
    for dates, returns, name, color in (
        (daily["trading_date"], daily["net_ret"], "Strategy after costs", ui.ACCENT),
        (market_returns.index, market_returns, "S&P 500", ui.MUTED),
    ):
        if not returns.empty:
            fig.add_scatter(x=[start, *dates], y=[1.0, *(1 + returns).cumprod()], name=name,
                            line=dict(color=color, width=2), hovertemplate="$%{y:.2f}<extra>%{fullData.name}</extra>")
    fig.update_layout(yaxis_tickprefix="$", yaxis_tickformat=".2f", legend=dict(y=1.02, yanchor="bottom"))
    ui.chart(fig, 380, "How $1 would have grown", f"{first} to {last}")
