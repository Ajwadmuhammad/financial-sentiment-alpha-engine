"""Overview: the plain answer, the three headline numbers, strategy vs the S&P 500, current positions, latest news."""

import plotly.graph_objects as go
import streamlit as st

import data
import ui


def _row(summ, strategy, split, kind):
    x = summ[(summ.strategy == strategy) & (summ.split == split) & (summ.returns == kind)]
    return x.iloc[0] if len(x) else None


def render():
    r = data.readiness()
    bt = data.CFG.backtest
    ev = data.CFG.evaluation
    prim = f"{bt.primary_signal}_h{bt.primary_holding_days}"

    ui.header("Overview", "Does the mood of news and company filings help pick stocks? This is a historical test on "
                          "30 large US companies, 2019–2026. It is research only, not live trading or investment advice.")
    lu = data.last_update() or {}
    ui.status_line([
        (f"Prices and filings through {lu.get('data_through', data.price_bounds()['hi'])}", "ok"),
        ("Sentiment scores final" if r.gold_final else "Sentiment scores processing", "ok" if r.gold_final else "wait"),
        ("Strategy test final" if r.backtest_final else "Strategy test waiting for new scores",
         "ok" if r.backtest_final else "wait"),
        ("Reddit and call transcripts not available", "off"),
    ])

    if not r.backtest_final:
        ui.awaiting_gold("Headline results", r)
        return

    summ = data.table("backtest_summary.csv")
    splits = ["in_sample", "out_of_sample", "holdout_2026"]
    net = {s: _row(summ, prim, s, "net") for s in splits}
    spy = {s: _row(summ, "SPY_buy_and_hold", s, "benchmark") for s in splits}
    ts = [net[s].ff_t_alpha for s in splits if net[s] is not None]
    convincing = any(abs(t) >= 2 for t in ts)

    # ---- the answer in one sentence
    verdict = ("Some periods show a statistically convincing edge." if convincing else
               "Not yet: no result is strong enough to rule out luck.")
    trend = []
    for s, word in zip(splits, ["the design years", "the test years", "the 2026 final test"]):
        if net[s] is not None:
            a = net[s].annual_return
            trend.append(f"{'lost' if a < 0 else 'made'} {abs(a) * 100:.1f}% a year in {word}")
    spy_wins = sum(1 for s in splits if net[s] is not None and spy[s] is not None and spy[s].sharpe > net[s].sharpe)
    st.markdown(
        "<div class='answer'><div class='k'>The answer so far</div>"
        f"<div class='v'>Does news and filing mood beat the market? {verdict}</div>"
        f"<div class='d'>After trading costs, the main strategy {', '.join(trend[:-1])} and {trend[-1]}. "
        "A result counts as convincing only if its t-statistic is at least 2. None of these reach that, so the "
        f"pattern could be chance. Simply holding the S&amp;P 500 had a better risk-adjusted return in {spy_wins} of "
        f"the {len(trend)} periods.</div></div>",
        unsafe_allow_html=True)

    # ---- three headline numbers + current book
    c = st.columns(4)
    for col, s in zip(c, splits):
        n, b = net[s], spy[s]
        if n is None:
            ui.kpi(col, ui.SPLIT[s], "—")
            continue
        ui.kpi(col, f"{ui.SPLIT[s]} · Sharpe ratio", ui.num(n.sharpe),
               f"{ui.pct(n.annual_return)} a year · S&amp;P 500 Sharpe {ui.num(b.sharpe) if b is not None else '—'}<br>"
               f"{ui.evidence_tag(n.ff_t_alpha)} <span class='small'>t = {ui.num(n.ff_t_alpha)}</span>",
               lead=(s == "holdout_2026"))
    lat = data.panel_latest(bt.primary_signal) if r.signals_final else None
    if lat is not None and not lat.empty:
        k = max(1, int(len(lat) * bt.quantile + 1e-6))  # same rounding as the backtest engine: 30 -> 10
        ui.kpi(c[3], "Current portfolio", f"{k} buy · {k} sell",
               f"Signal date {lat.trading_date.iloc[0]}<br>rebuilt every {bt.primary_holding_days} trading days")
    else:
        ui.kpi(c[3], "Current portfolio", "—", "no current signal")

    ui.how_to_read(
        "<b>Sharpe ratio</b> is return per unit of risk: around 0 means nothing earned, above 1 is strong. "
        "<b>Design years</b> were used to build the rules, <b>test years</b> checked them on unseen data, and "
        "<b>2026</b> is a final test that was kept locked until the end. Every number is after trading costs.")

    # ---- growth of $1
    d = data.daily_strategy(prim)
    px_spy = data.prices(("SPY",), d.trading_date.min(), d.trading_date.max())
    spy_ret = px_spy.set_index("trading_date")["adj_close"].pct_change().fillna(0)
    s_cum, g_cum, m_cum = (1 + d.net_ret).cumprod(), (1 + d.gross_ret).cumprod(), (1 + spy_ret).cumprod()
    fig = go.Figure()
    phases = [(d.trading_date.min(), ev.out_of_sample.start_date, "Design years"),
              (ev.out_of_sample.start_date, ev.final_holdout.start_date, "Test years"),
              (ev.final_holdout.start_date, d.trading_date.max(), "2026")]
    for i, (x0, x1, lab) in enumerate(phases):
        fig.add_vrect(x0=x0, x1=x1, fillcolor=ui.BG if i % 2 == 0 else ui.SURFACE, line_width=0, layer="below",
                      annotation_text=lab, annotation_position="top left",
                      annotation_font=dict(color=ui.FAINT, size=11))
    fig.add_scatter(x=spy_ret.index, y=m_cum, name="S&P 500 (SPY)", line=dict(color=ui.FAINT, width=1.6))
    fig.add_scatter(x=d.trading_date, y=g_cum, name="Strategy before costs", line=dict(color=ui.ACCENT, width=1, dash="dot"),
                    opacity=0.45)
    fig.add_scatter(x=d.trading_date, y=s_cum, name="Strategy after costs", line=dict(color=ui.ACCENT, width=2.2))
    ui.end_label(fig, spy_ret.index[-1], m_cum.iloc[-1], f"S&P 500  ${m_cum.iloc[-1]:.2f}", ui.MUTED)
    ui.end_label(fig, d.trading_date.iloc[-1], s_cum.iloc[-1], f"Strategy  ${s_cum.iloc[-1]:.2f}", ui.ACCENT)
    fig.update_layout(showlegend=True, yaxis=dict(tickprefix="$", tickformat=".2f"), margin=dict(r=130),
                      legend=dict(y=-0.12, yanchor="top", orientation="h"))
    ui.chart(fig, 420, "What $1 would have become",
             "Main strategy (buy the most positive third, sell the most negative third) vs simply holding the S&P 500")

    # ---- positions and mood
    left, right = st.columns([1, 1.25])
    with left:
        st.subheader("This week's positions")
        if lat is None or lat.empty:
            ui.unavailable("No current signal", "No company has a recent news or filing event inside the signal window.")
        elif len(lat) < data.CFG.signals.min_names_cross_section:
            ui.unavailable("Too few companies", f"Only {len(lat)} companies have a signal, so the strategy holds nothing.")
        else:
            def chips(ts):
                return "".join(f"<span class='t'>{t}</span>" for t in ts)
            st.markdown(
                f"<div class='small'>Signal date {lat.trading_date.iloc[0]} · ranked by combined news and filing mood</div>"
                f"<p style='margin:.7rem 0 .2rem'><b>Buy</b> <span class='small'>(most positive {k})</span></p>"
                f"<div class='tickers'>{chips(lat.ticker.iloc[:k])}</div>"
                f"<p style='margin:.7rem 0 .2rem'><b>Sell short</b> <span class='small'>(most negative {k})</span></p>"
                f"<div class='tickers'>{chips(lat.ticker.iloc[-k:][::-1])}</div>"
                f"<p class='small' style='margin-top:.7rem'>The other {len(lat) - 2 * k} companies are not held. "
                "Full ranking on the Signals page.</p>", unsafe_allow_html=True)
    with right:
        st.subheader("How positive is the text?")
        if r.gold_final:
            g = data.gold_by_source(("finbert_net",)).dropna(subset=["finbert_net"])
            g = g[g.unit_type.isin(["headline", "earnings_press_release", "mdna"])]
            g["Text type"] = g.unit_type.map(ui.UNIT)
            fig = go.Figure()
            for i, (lab, sub) in enumerate(g.groupby("Text type")):
                fig.add_histogram(x=sub.finbert_net, name=f"{lab} ({len(sub):,})", nbinsx=40, histnorm="percent",
                                  marker_color=ui.SERIES[i], opacity=0.75)
            fig.update_layout(barmode="overlay", xaxis_title="mood score (−1 negative · +1 positive)",
                              yaxis_title="% of texts", yaxis_ticksuffix="%", hovermode="closest",
                              legend=dict(y=1.0, yanchor="bottom", font=dict(size=11)))
            ui.chart(fig, 360, "Mood scores from FinBERT", "Most news headlines are neutral; filings lean positive")
        else:
            ui.awaiting_gold("Mood scores", r)

    # ---- latest news
    st.subheader("Latest news")
    if r.gold_final:
        h = data.recent_headlines(7)
        if h.empty:
            ui.unavailable("No recent headlines", "No scored headlines in the last 7 days of available news.")
        else:
            st.markdown(f"<div class='small' style='margin-bottom:.5rem'>{len(h)} scored headlines from the 7 days up to "
                        f"{str(h.published_utc.max())[:16]} UTC (Finnhub and Yahoo Finance)</div>", unsafe_allow_html=True)
            h = h.assign(publisher=h.publisher.fillna("—"))
            st.dataframe(
                h[["published_utc", "ticker", "headline", "finbert_label", "finbert_net", "summary_net", "publisher",
                   "document_url"]],
                hide_index=True, width="stretch", height=420,
                column_config={
                    "published_utc": st.column_config.DatetimeColumn("Published (UTC)", format="D MMM, HH:mm"),
                    "ticker": st.column_config.TextColumn("Company", width="small"),
                    "headline": st.column_config.TextColumn("Headline", width="large"),
                    "finbert_label": st.column_config.TextColumn("Mood"),
                    "finbert_net": st.column_config.NumberColumn(
                        "Headline score", format="%+.2f", help="−1 very negative · +1 very positive (FinBERT)"),
                    "summary_net": st.column_config.NumberColumn(
                        "Summary score", format="%+.2f",
                        help="Score of the publisher's summary. Exploratory, not used by the strategy. Blank when "
                             "there is no summary or it repeats the headline."),
                    "publisher": st.column_config.TextColumn("Source"),
                    "document_url": st.column_config.LinkColumn("Link", display_text="Open"),
                })
    else:
        ui.awaiting_gold("Latest news", r)
