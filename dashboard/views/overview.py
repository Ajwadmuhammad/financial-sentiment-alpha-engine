"""Research summary and source freshness for the dashboard landing page."""

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import data
import ui

PERIODS = ("in_sample", "out_of_sample", "latest_year")


def show_result(summary, primary):
    strategy = summary[(summary["strategy"] == primary) & (summary["returns"] == "net")]
    benchmark = summary[summary["strategy"] == "SPY_buy_and_hold"]
    recent = data.rolling_backtest(primary)
    periods = ["latest_year"] if recent else []
    if "out_of_sample" in strategy["split"].values:
        periods.append("out_of_sample")
    if not periods:
        st.info("The main strategy's year-to-date and historical test results are unavailable.")
        return

    labels = {**ui.SPLIT, **({"latest_year": f"{recent.year} year to date"} if recent else {})}
    period = st.radio("Study period", periods, format_func=labels.get, horizontal=True)
    if period == "latest_year":
        start, end = recent.daily["trading_date"].iloc[[0, -1]]
        result, market_result = recent.strategy, recent.benchmark
    else:
        evaluation = data.CFG.evaluation.out_of_sample
        start, end = evaluation.start_date, evaluation.end_date
        result = strategy.loc[strategy["split"] == period].iloc[0]
        market = benchmark.loc[benchmark["split"] == period]
        market_result = market.iloc[0] if not market.empty else {}

    with st.container(border=True):
        st.subheader(f"{labels[period]} results")
        window = "Simulated trading sessions" if period == "latest_year" else "Evaluation window"
        st.caption(f"{window} · {ui.display_date(start)} to {ui.display_date(end)}")
        st.write("The simulation ranked 30 US stocks by news and filing tone, bought the highest-ranked group, "
                 "and shorted the lowest-ranked group. Strategy returns include trading and borrowing costs.")
        metrics = st.columns(3)

        strategy_total = result.get("total_return")
        market_total = market_result.get("total_return")
        strategy_note = (f"{ui.pct(strategy_total)} over the study period" if pd.notna(strategy_total)
                         else "After trading and borrowing costs")
        market_note = (f"{ui.pct(market_total)} over the study period" if pd.notna(market_total)
                       else "Buy-and-hold reference (SPY)")
        ui.kpi(metrics[0], "Strategy return per year", ui.pct(result.get("annual_return")), strategy_note, lead=True)
        ui.kpi(metrics[1], "S&P 500 return per year", ui.pct(market_result.get("annual_return")), market_note)
        ui.kpi(metrics[2], "Largest strategy loss from a peak", ui.pct(result.get("max_drawdown")),
               "During the selected study period")
        ui.factor_finding(result)

        factor_days, strategy_days = result.get("ff_n_days"), result.get("n_days")
        if pd.notna(factor_days) and pd.notna(strategy_days) and factor_days < strategy_days:
            st.caption(f"The factor test covers {int(factor_days):,} of {int(strategy_days):,} sessions "
                       "because reference factor data ends before the simulation.")

    st.subheader("Results by study period")
    comparison = strategy.set_index("split")[["annual_return", "sharpe"]].reindex(PERIODS)
    comparison["benchmark"] = benchmark.set_index("split")["annual_return"].reindex(PERIODS)
    if recent:
        comparison.loc["latest_year"] = [
            recent.strategy.get("annual_return"), recent.strategy.get("sharpe"), recent.benchmark.get("annual_return")
        ]
    comparison = comparison.dropna(how="all")
    comparison.index = comparison.index.map(labels)
    fig = go.Figure()
    for col, name, color in (("annual_return", "Strategy after costs", ui.ACCENT),
                             ("benchmark", "S&P 500", ui.MUTED)):
        fig.add_bar(x=comparison.index, y=comparison[col], name=name, marker_color=color,
                    hovertemplate="%{y:+.1%}<extra>%{fullData.name}</extra>")
    fig.update_layout(barmode="group", yaxis_title="Annualized return", yaxis_tickformat=".0%",
                      margin=dict(t=35, b=35), hovermode="x unified")
    ui.chart(fig, 320)
    with st.expander("View the study-period results as a table"):
        st.dataframe(comparison, width="stretch", column_config={
            "_index": "Study period",
            "annual_return": st.column_config.NumberColumn("Strategy return per year", format="percent"),
            "sharpe": st.column_config.NumberColumn("Strategy Sharpe ratio", format="%.2f"),
            "benchmark": st.column_config.NumberColumn("S&P 500 return per year", format="percent"),
        })
        st.caption("The Sharpe ratio compares average returns with how much daily returns vary.")
    if recent:
        st.caption("Year-to-date results update when the backtest publishes another trading session. "
                   "The original 2026 evaluation is available in Reports.")


def show_freshness(dates):
    st.subheader("How current is the data?")
    prices = data.price_quality() if data.P["prices"].is_file() else pd.DataFrame()
    price_note = "Latest available trading day"
    if not prices.empty:
        latest_count = int((prices["last_date"] == dates["prices"]).sum())
        price_note = f"{latest_count} of {len(prices)} symbols reached this date, including SPY in the total"
    rows = [
        ("Stock prices", dates["prices"], price_note),
        ("SEC filings", dates["filings"], "Most recent filing date"),
        ("Headlines collected", dates["headlines"], "Matched to a company"),
        ("Headlines scored", dates["scored_headlines"], "Publication date in the scoring dataset"),
        ("Strategy simulation", dates["backtest"], "Most recent simulated trading day"),
    ]
    freshness = pd.DataFrame(rows, columns=["Dataset", "Latest date", "What this date means"])
    st.dataframe(freshness.fillna("Unavailable"), hide_index=True, width="stretch",
                 column_config={"What this date means": st.column_config.TextColumn(width="large")})

    collected, scored = dates["headlines"], dates["scored_headlines"]
    if collected and (not scored or collected > scored):
        if scored:
            st.warning(f"Headlines were collected through {collected}. Scores cover headlines through {scored}.")
        else:
            st.warning("Collected headlines are available while the scoring dataset is unavailable.")
        preview = data.headlines_after_score_date(scored or "", limit=10)
        if not preview.empty:
            with st.expander("Latest headlines awaiting scores"):
                st.dataframe(preview, hide_index=True, width="stretch", column_config={
                    "date": "Published (UTC)", "ticker": "Ticker", "headline": "Headline", "publisher": "Publisher"
                })
    elif collected and scored:
        st.caption("Collected and scored headlines reach the same publication date. Individual articles may differ.")


def render():
    ui.header("Research overview", "Can the tone of financial news and SEC filings help predict stock returns?")
    ready = data.readiness()
    dates = data.overview_dates(ready.gold_final, ready.backtest_final)
    latest = ui.display_date(dates["headlines"])
    scored = ui.display_date(dates["scored_headlines"])
    st.caption(f"**Headlines collected through** {latest}  ·  **Headlines scored through** {scored}")
    if ready.backtest_final:
        summary = data.table("backtest_summary.csv")
        if not summary.empty:
            config = data.CFG.backtest
            show_result(summary, f"{config.primary_signal}_h{config.primary_holding_days}")
        else:
            st.info("The strategy summary is unavailable.")
    else:
        st.info("Strategy results are unavailable for the current build. Source dates are shown below.")

    show_freshness(dates)
    with st.expander("Study design and limitations"):
        st.markdown(
            "- **Universe:** A fixed 30-stock research cohort. The selection excludes some companies "
            "whose historical prices were unavailable, including acquired or delisted names.\n"
            "- **Timing:** News and filings must meet a 9:30 a.m. New York cutoff. The simulation "
            "uses the close of the first eligible session and earns returns starting the following session.\n"
            "- **Coverage:** Historical news is uneven. Earnings press releases serve as a separate "
            "source, and the study includes no earnings-call transcripts or Reddit posts.\n"
            "- **Reading the results:** The S&P 500 is a reference with a different risk profile. "
            "The factor test estimates the return after accounting for common drivers of stock returns."
        )
