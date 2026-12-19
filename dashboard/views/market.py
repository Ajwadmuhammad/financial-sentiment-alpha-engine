"""Prices: daily price chart, returns and a company comparison (Silver prices; final data)."""

from datetime import date, timedelta

import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import data
import ui


def render():
    ui.header("Prices", "Daily stock prices for the 30 companies and the S&P 500 (SPY), from Yahoo Finance.")
    uni = data.universe()
    b = data.price_bounds()
    labels = {r.ticker: f"{r.ticker} · {r.company_name}" for r in uni.itertuples()}
    c1, c2 = st.columns([2, 3])
    ticker = c1.selectbox("Company", list(labels), format_func=labels.get)
    lo, hi = date.fromisoformat(b["lo"]), date.fromisoformat(b["hi"])
    rng = c2.slider("Period", min_value=lo, max_value=hi, value=(max(lo, hi - timedelta(days=365)), hi), format="D MMM YYYY")
    start, end = rng[0].isoformat(), rng[1].isoformat()

    df = data.prices((ticker,), start, end)
    if df.empty:
        ui.unavailable("No prices", "No price records for this selection.")
        return
    df["ret"] = df["adj_close"].pct_change(fill_method=None)
    full = data.prices((ticker,), b["lo"], b["hi"])
    full["ret"] = full["adj_close"].pct_change(fill_method=None)
    last = df.iloc[-1]
    st.caption(f"Latest session in this selection for {ticker}: {last.trading_date}")

    def period_ret(days):
        cut = (date.fromisoformat(last.trading_date) - timedelta(days=days)).isoformat()
        base = full[full.trading_date <= cut]
        return last.adj_close / base.adj_close.iloc[-1] - 1 if len(base) else np.nan

    c = st.columns(5)
    ui.kpi(c[0], f"Close · {last.trading_date}", f"${last.close:,.2f}",
           f"open ${last.open:,.2f} · high ${last.high:,.2f} · low ${last.low:,.2f}", lead=True)
    ui.kpi(c[1], "Last trading day", ui.pct(full.set_index("trading_date").at[last.trading_date, "ret"], 2))
    ui.kpi(c[2], "Last month", ui.pct(period_ret(30)))
    ui.kpi(c[3], "Last year", ui.pct(period_ret(365)))
    ui.kpi(c[4], "Volatility (yearly)", f"{df.ret.std() * np.sqrt(252) * 100:.0f}%", "how much the price swings, over the chosen period")

    show_candles = st.toggle("Show candlesticks")
    if show_candles:
        st.caption("Each candle shows the opening and closing price and the day’s high and low.")
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.78, 0.22], vertical_spacing=0.04)
    if show_candles:
        fig.add_trace(go.Candlestick(x=df.trading_date, open=df.open, high=df.high, low=df.low, close=df.close,
                                     name=ticker, increasing=dict(line=dict(color=ui.POS), fillcolor=ui.POS),
                                     decreasing=dict(line=dict(color=ui.NEG), fillcolor=ui.NEG)), row=1, col=1)
    else:
        fig.add_trace(go.Scatter(x=df.trading_date, y=df.close, name="Closing price",
                                 line=dict(color=ui.ACCENT, width=2)), row=1, col=1)
    fig.add_bar(x=df.trading_date, y=df.volume, name="Shares traded", marker_color=ui.FAINT, row=2, col=1)
    fig.update_layout(xaxis_rangeslider_visible=False, showlegend=False, hovermode="x")
    fig.update_yaxes(tickprefix="$", row=1, col=1)
    fig.update_yaxes(title_text="volume", row=2, col=1)
    ui.chart(fig, 520, f"{labels[ticker]}", "Daily price and shares traded. Return charts below include dividends.")

    a, bcol = st.columns(2)
    with a:
        f2 = go.Figure(go.Bar(x=df.trading_date, y=df.ret, marker_color=np.where(df.ret >= 0, ui.POS, ui.NEG)))
        f2.update_layout(yaxis_tickformat=".1%", hovermode="x")
        ui.chart(f2, 300, "Daily return", "Gain or loss each day, dividends included")
    with bcol:
        cum = (1 + full.ret.fillna(0)).cumprod() - 1
        f3 = go.Figure(go.Scatter(x=full.trading_date, y=cum, line=dict(color=ui.ACCENT, width=1.8),
                                  fill="tozeroy", fillcolor="rgba(31,78,140,.06)"))
        f3.update_layout(yaxis_tickformat=".0%")
        ui.chart(f3, 300, f"Total return since {b['lo'][:4]}", "Including dividends")

    st.subheader("Compare companies")
    picks = st.multiselect("Companies to compare (up to 8; SPY is always included)", list(labels),
                           default=[ticker, "SPY"] if "SPY" in labels else [ticker], format_func=labels.get,
                           max_selections=8)
    if "SPY" not in picks:
        picks = picks + ["SPY"]
    cmp = data.prices(tuple(picks), start, end)
    if not cmp.empty:
        w = cmp.pivot(index="trading_date", columns="ticker", values="adj_close")
        rets = w.pct_change(fill_method=None)
        norm = w / w.iloc[0] - 1
        fig4 = go.Figure()
        others = [t for t in norm.columns if t != "SPY"]
        for i, t in enumerate(others):
            fig4.add_scatter(x=norm.index, y=norm[t], name=t, line=dict(color=ui.SERIES[i % len(ui.SERIES)], width=1.6))
            ui.end_label(fig4, norm.index[-1], norm[t].iloc[-1], t, ui.SERIES[i % len(ui.SERIES)])
        fig4.add_scatter(x=norm.index, y=norm["SPY"], name="SPY", line=dict(color=ui.FAINT, width=1.6, dash="dot"))
        ui.end_label(fig4, norm.index[-1], norm["SPY"].iloc[-1], "SPY", ui.MUTED)
        fig4.update_layout(yaxis_tickformat=".0%", showlegend=False, margin=dict(r=60))
        ui.chart(fig4, 380, "Return since the start of the chosen period", f"{start} to {end}")
        stats = pd.DataFrame({"Total return": norm.iloc[-1], "Volatility (yearly)": rets.std() * np.sqrt(252),
                              "Sharpe ratio": rets.mean() / rets.std() * np.sqrt(252),
                              "Moves with SPY (correlation)": rets.corrwith(rets["SPY"])})
        st.dataframe(stats, width="stretch", column_config={
            "Total return": st.column_config.NumberColumn(format="percent"),
            "Volatility (yearly)": st.column_config.NumberColumn(format="percent"),
            "Sharpe ratio": st.column_config.NumberColumn(format="%.2f"),
            "Moves with SPY (correlation)": st.column_config.NumberColumn(format="%.2f")})
        st.caption("Sharpe uses a 0% risk-free rate. A correlation near 1 means the stock tended to move with SPY.")
    st.caption("Source: Yahoo Finance via yfinance. Returns use prices adjusted for splits and dividends; the candles "
               "show unadjusted prices.")
