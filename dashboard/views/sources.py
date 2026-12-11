"""Data sources: SEC filings, news, factors, prices; coverage, known gaps and data quality."""

import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import data
import ui

SOURCE = {"ashraq": "Ashraq archive", "fnspid": "FNSPID archive", "fnspid_nasdaq": "FNSPID NASDAQ file",
          "finnhub": "Finnhub", "yahoo_rss": "Yahoo Finance RSS"}
LINK = {"validated": "Matched to the company", "ambiguous": "Unclear match", "unrelated": "Not about the company"}


def render():
    ui.header("Data sources", "Where the data comes from, how much of it there is, and where it is missing.")
    ui.how_to_read(
        "Every news item is checked to see whether it is really about the company it was filed under. Only "
        "<b>matched</b> items are scored. Missing data is reported here and is never filled in with made-up values.")
    r = data.readiness()
    fs = data.filings_summary()
    nc = data.news_coverage()
    ff = data.factors_summary()
    reddit = data.reddit_files()
    c = st.columns(5)
    ui.kpi(c[0], "SEC filings", f"{int(fs.n.sum()):,}", f"incl. {int(fs.earnings_8k.sum()):,} earnings announcements (8-K)",
           lead=True)
    ui.kpi(c[1], "News items", f"{int(nc.n.sum()):,}", f"{int(nc[nc.link_status == 'validated'].n.sum()):,} matched to their company")
    ui.kpi(c[2], "Texts with mood scores", f"{r.gold_rows:,}" if r.gold_final else "processing",
           "final" if r.gold_final else f"{(r.scored_so_far or 0):,} so far")
    ui.kpi(c[3], "Market factor data", f"{int(ff.n_days[0]):,} days", f"{ff['first_date'][0]} to {ff['last_date'][0]}")
    ui.kpi(c[4], "Not available", "Reddit · transcripts",
           ("Reddit access pending" if reddit == 0 else f"{reddit} Reddit files") + "<br>transcripts: no licensed source",
           small=True)

    st.subheader("SEC filings")
    a, b = st.columns(2)
    with a:
        piv = fs.groupby(["yr", "form"]).n.sum().reset_index()
        fig = px.bar(piv, x="yr", y="n", color="form", color_discrete_sequence=ui.SERIES)
        fig.update_layout(xaxis_title="", yaxis_title="filings", hovermode="x unified", legend_title_text="")
        ui.chart(fig, 340, "Filings per year, by form", "10-K annual · 10-Q quarterly · 8-K event reports")
    with b:
        sc = data.section_coverage()
        rate = (sc.assign(found=(sc.status == "found") * sc.n).groupby(["ticker", "form", "section"])
                .agg(found=("found", "sum"), total=("n", "sum")).reset_index())
        rate["rate"] = rate.found / rate.total
        rate["col"] = rate.form + " · " + rate.section.map({"mdna": "MD&A", "risk_factors": "Risk factors"})
        heat = rate.pivot(index="ticker", columns="col", values="rate")
        fig = px.imshow(heat, color_continuous_scale=[[0, "#FBEFE5"], [0.5, "#C9D7EA"], [1, ui.ACCENT]],
                        zmin=0, zmax=1, aspect="auto")
        fig.update_layout(coloraxis_colorbar=dict(title="", tickformat=".0%", thickness=10), hovermode="closest")
        fig.update_yaxes(dtick=1, title="")
        fig.update_xaxes(title="")
        ui.chart(fig, 640, "How often each section was found", "Share of annual and quarterly reports")
    st.caption("Known gaps: Wells Fargo puts its MD&A in an annual-report exhibit (now extracted); Citigroup, Intel and GE "
               "use cross-reference layouts for Risk Factors; many quarterly reports say only 'no material changes'.")

    st.subheader("News")
    a, b = st.columns(2)
    with a:
        n2 = nc.assign(source=nc.source.map(lambda s: SOURCE.get(s, s)), match=nc.link_status.map(lambda s: LINK.get(s, s)))
        n2 = n2.groupby(["yr", "match"]).n.sum().reset_index()
        fig = go.Figure()
        for lab, col in zip(LINK.values(), [ui.ACCENT, "#C9D7EA", "#E4E7EC"]):
            s = n2[n2.match == lab]
            fig.add_bar(x=s.yr, y=s.n, name=lab, marker_color=col)
        fig.update_layout(barmode="stack", yaxis_title="news items", legend=dict(y=-0.12, yanchor="top"))
        ui.chart(fig, 420, "News items per year", "All sources combined, by whether they matched the company")
    with b:
        nt = data.news_by_ticker_year()
        heat = nt.pivot(index="ticker", columns="yr", values="n").reindex(data.universe().ticker).fillna(0)
        fig = px.imshow(heat, color_continuous_scale=[[0, "#F6F7F9"], [0.05, "#DCE5F1"], [1, ui.ACCENT]],
                        aspect="auto", text_auto=True)
        fig.update_layout(coloraxis_showscale=False, hovermode="closest")
        fig.update_traces(textfont=dict(size=10))
        fig.update_yaxes(dtick=1, title="")
        fig.update_xaxes(title="")
        ui.chart(fig, 640, "Matched headlines per company and year", "0 = no news available for that company and year")
    ui.unavailable("Known news gap",
                   "News for 2019–2023 comes from free archives (Ashraq, FNSPID), and 11 of the 30 companies have none "
                   "after 2020. No free news source covers January 2024 to November 2025. From 3 December 2025, news "
                   "comes from Finnhub and Yahoo Finance and is added every day.")

    st.subheader("Other sources")
    st.markdown(
        f"- **Reddit:** {'not available yet. The access request to Reddit was sent on 28 November 2026 and is waiting for approval.' if reddit == 0 else f'{reddit} snapshot files.'}\n"
        "- **Earnings-call transcripts:** not used, because no source with clear licence terms was found. The earnings "
        "press release (8-K, Item 2.02) is used instead and is labelled as such.\n"
        f"- **Market factors (Fama–French):** {int(ff.n_days[0]):,} days, {ff['first_date'][0]} to {ff['last_date'][0]}, "
        f"{int(ff.null_rows[0])} incomplete rows. Source: Kenneth R. French Data Library, which is published about two "
        "months behind.")

    st.subheader("Price data quality")
    pqual = data.price_quality()
    st.dataframe(pqual, hide_index=True, width="stretch", column_config={
        "ticker": "Company", "sessions": st.column_config.NumberColumn("Trading days"),
        "first_date": "First day", "last_date": "Last day",
        "null_rows": st.column_config.NumberColumn("Days with missing prices")})

    with st.expander("Which 30 companies, and why"):
        st.dataframe(data.universe()[["ticker", "ticker_2019", "company_name", "sector", "dev_subset",
                                      "sp500_member_2019_01_01", "dollar_volume_2018"]], hide_index=True, width="stretch",
                     column_config={"ticker": "Ticker", "ticker_2019": "Ticker in 2019", "company_name": "Company",
                                    "sector": "Sector", "dev_subset": "Used in development",
                                    "sp500_member_2019_01_01": "In S&P 500 on 1 Jan 2019",
                                    "dollar_volume_2018": st.column_config.NumberColumn("2018 trading value ($)",
                                                                                        format="compact")})
        txt = data.read_text(data.DOCS / "UNIVERSE_SELECTION.md")
        if txt:
            st.markdown(txt.split("## Deviations and survivorship disclosure", 1)[-1])
