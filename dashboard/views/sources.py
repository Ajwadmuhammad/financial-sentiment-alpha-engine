"""Data sources: SEC filings, news, factors, prices; coverage, known gaps and data quality."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

import data
import ui
from views import discussion

SOURCE = {"ashraq": "Ashraq archive", "fnspid": "FNSPID archive", "fnspid_nasdaq": "FNSPID NASDAQ file",
          "finnhub": "Finnhub", "yahoo_rss": "Yahoo Finance RSS"}
LINK = {"validated": "Matched to the company", "ambiguous": "Unclear match", "unrelated": "Not about the company"}


def reddit_coverage():
    snapshots = []
    for table in sorted(discussion.PILOT_DIR.glob("*_tone.csv")):
        if not table.with_name(f"{table.stem}_summary.json").is_file():
            continue
        try:
            rows = pd.read_csv(table, usecols=["publication_date", "record_type", "scored"])
        except (OSError, ValueError):
            continue
        scored = rows[rows["scored"] > 0]
        if scored.empty:
            continue
        totals = scored.groupby("record_type")["scored"].sum()
        snapshots.append({
            "First scored date": scored["publication_date"].min(),
            "Latest scored date": scored["publication_date"].max(),
            "Posts scored": int(totals.get("posts", 0)),
            "Sampled comments scored": int(totals.get("comments", 0)),
        })
    return sorted(snapshots, key=lambda row: row["Latest scored date"], reverse=True)


def render():
    ui.header("Data coverage", "Where the data comes from, how much of it there is, and where it is missing.")
    r = data.readiness()
    fs = data.filings_summary()
    nc = data.news_coverage()
    ff = data.factors_summary()
    reddit = reddit_coverage()
    dates = data.overview_dates(r.gold_final, r.backtest_final)
    matched = int(nc.loc[nc["link_status"] == "validated", "n"].sum())
    c = st.columns(3)
    ui.kpi(c[0], "Headlines matched to a company", f"{matched:,}", "Eligible for headline scoring", lead=True)
    ui.kpi(c[1], "SEC filings", f"{int(fs.n.sum()):,}", "Annual, quarterly and event filings")
    ui.kpi(c[2], "Text records scored", f"{r.gold_rows:,}" if r.gold_final and r.gold_rows is not None else "—",
           "Includes headlines, summaries and sections of filings")

    st.subheader("Sources and coverage dates")
    rows = [
        ("Daily prices", "Yahoo Finance", ui.display_date(dates["prices"]), "Historical comparison and simulations"),
        ("Company filings", "SEC EDGAR", ui.display_date(dates["filings"]), "Financial disclosures and earnings releases"),
        ("Matched headlines", "Finnhub, Yahoo Finance, FNSPID and Ashraq", ui.display_date(dates["headlines"]),
         "News tone and publisher summaries where available"),
        ("Reference factor returns", "Kenneth French Data Library", ui.display_date(ff["last_date"].iloc[0]),
         "Adjusting returns for common drivers of stock performance"),
        ("Reddit posts and sampled comments", "Arctic Shift",
         ui.display_date(reddit[0]["Latest scored date"]) + " (UTC)" if reddit else "Unavailable",
         "Exploratory sentiment by company and date"),
        ("Earnings-call transcripts", "Licensed provider required", "Unavailable", "Earnings releases are used as a proxy"),
    ]
    st.dataframe(pd.DataFrame(rows, columns=["Dataset", "Source", "Latest date", "Used for"]),
                 hide_index=True, width="stretch")
    st.caption("The headline count includes records matched to one of the 30 companies. Coverage varies by company and year.")

    if reddit:
        with st.expander("Reddit sample coverage"):
            coverage = pd.DataFrame(reddit)
            for column in ("First scored date", "Latest scored date"):
                coverage[column] = coverage[column].map(ui.display_date)
            st.dataframe(coverage, hide_index=True, width="stretch")
            st.caption("Dates are UTC and reflect scored publications in each snapshot. "
                       "FinBERT scores posts and sampled comments from r/wallstreetbets, r/stocks, and r/investing. "
                       "The main backtest uses market, news, and filing data.")
            st.markdown("[View Reddit discussion and daily scores](/discussion)")

    st.subheader("SEC filings")
    a, b = st.columns(2)
    with a:
        piv = fs.groupby(["yr", "form"]).n.sum().reset_index()
        fig = px.bar(piv, x="yr", y="n", color="form", color_discrete_sequence=ui.SERIES)
        fig.update_layout(xaxis_title="", yaxis_title="filings", hovermode="x unified", legend_title_text="")
        ui.chart(fig, 340, "Filings per year", "10-K annual · 10-Q quarterly · 8-K event reports")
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
        years = [str(y) for y in range(int(data.CFG.universe.research_period.start_date[:4]),
                                        int(data.CFG.universe.extended_period.end_date[:4]) + 1)]
        heat = nt.pivot(index="ticker", columns="yr", values="n").reindex(
            index=data.universe().ticker, columns=years
        ).fillna(0)
        fig = px.imshow(heat, color_continuous_scale=[[0, "#F6F7F9"], [0.05, "#DCE5F1"], [1, ui.ACCENT]],
                        aspect="auto", text_auto=True)
        fig.update_layout(coloraxis_showscale=False, hovermode="closest")
        fig.update_traces(textfont=dict(size=10))
        fig.update_yaxes(dtick=1, title="")
        fig.update_xaxes(title="")
        ui.chart(fig, 640, "Matched headlines per company and year", "0 = no news available for that company and year")
    ui.unavailable("Known news gap",
                   "News for 2019–2023 comes from free archives (Ashraq, FNSPID), and 11 of the 30 companies have none "
                    "after 2020 in the archive. Coverage is sparse in January 2024 and absent from February 2024 "
                   "through November 2025 in the stored data. From December 2025, Finnhub and Yahoo Finance "
                   "provide recent news when updates succeed.")

    st.caption("Reference factors can lag prices and news. The backtest’s factor test uses the trading "
               "sessions for which both strategy returns and factor data are available.")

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
