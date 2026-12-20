"""Read-only view of the standalone Arctic Shift stock-discussion pilot."""

from datetime import date, timedelta
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

import ui


PILOT_DIR = Path(__file__).resolve().parents[1] / "exploratory_data" / "stock_discussion"
COMMUNITIES = {
    "wallstreetbets": "r/wallstreetbets",
    "stocks": "r/stocks",
    "investing": "r/investing",
}
COLORS = dict(zip(COMMUNITIES, [ui.ACCENT, ui.NEG, "#5E8C7F"]))


def render():
    ui.header("Reddit discussion", "Explore the tone and volume of discussion about the 30 stocks in this study.")
    sentiment, volume = st.tabs(["Sentiment by date", "Volume by trading session"])
    with sentiment:
        show_tone()
    with volume:
        show_volume()


def show_volume():
    csv_path = PILOT_DIR / "stock_discussion_counts.csv"
    summary_path = PILOT_DIR / "pilot_summary.json"
    if not csv_path.is_file() or not summary_path.is_file():
        st.info("The standalone discussion pilot files are unavailable.")
        return
    rows = pd.read_csv(csv_path)
    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    if rows.empty:
        st.info("The pilot has no rows to display.")
        return

    start = ui.display_date(summary["utc_start_inclusive"])
    end = date.fromisoformat(summary["utc_end_exclusive"]) - timedelta(days=1)
    st.caption(f"Publication window · {start} to {ui.display_date(end)} (UTC) · Source: Arctic Shift")
    archive = summary["by_community"]
    scanned_posts = sum(item["posts_scanned"] for item in archive.values())
    scanned_comments = sum(item["comments_scanned"] for item in archive.values())
    threads = summary["comment_sample"]["threads"]
    metrics = st.columns(4)
    ui.kpi(metrics[0], "Posts scanned", f"{scanned_posts:,}", "Over two weeks in three subreddits", lead=True)
    ui.kpi(metrics[1], "Posts matched", f"{rows['matched_posts'].sum():,}", "Single-stock mentions")
    ui.kpi(metrics[2], "Comments scanned", f"{scanned_comments:,}", f"From {threads:,} sampled threads")
    ui.kpi(metrics[3], "Comments matched", f"{rows['matched_comments'].sum():,}", "Direct single-stock mentions")

    record_type = st.radio("Discussion type", ["Posts", "Sampled comments"], horizontal=True)
    kind = "posts" if record_type == "Posts" else "comments"
    total = f"matched_{kind}"
    source_columns = {f"{c}_{kind}": label for c, label in COMMUNITIES.items()}
    companies = rows[["ticker", "company_name"]].drop_duplicates().sort_values("ticker")
    labels = dict(zip(companies["ticker"], companies["company_name"]))
    ticker = st.selectbox("Company", [None, *labels],
                          format_func=lambda symbol: f"{symbol} · {labels[symbol]}" if symbol else "All 30 stocks")
    selected = rows if ticker is None else rows[rows["ticker"] == ticker]
    if ticker is None:
        ranked = selected.groupby("ticker")[[*source_columns, total]].sum()
        chart_rows = ranked.nlargest(10, total)
        chart_title = f"Most-mentioned stocks in {record_type.lower()}"
    else:
        chart_rows = selected.sort_values("actionable_trading_date").set_index("actionable_trading_date")
        chart_title = f"{ticker} · {record_type.lower()} by trading session"

    if selected[total].sum():
        fig = go.Figure()
        for community, label in COMMUNITIES.items():
            fig.add_bar(x=chart_rows.index, y=chart_rows[f"{community}_{kind}"], name=label,
                        marker_color=COLORS[community])
        fig.update_layout(barmode="stack", yaxis_title=f"Matched {kind}", xaxis_type="category")
        ui.chart(fig, 330, chart_title)
    else:
        st.info(f"The pilot found zero qualifying {kind} for {ticker or 'the selected universe'} in this sample.")

    st.subheader("Counts by stock and trading session")
    st.dataframe(selected.sort_values(["actionable_trading_date", "ticker"]), hide_index=True, width="stretch",
                 column_order=["actionable_trading_date", "ticker", "company_name", *source_columns, total],
                 column_config={"ticker": "Ticker", "company_name": "Company",
                                "actionable_trading_date": "Trading session",
                                total: f"Matched {kind}", **source_columns})
    if kind == "comments":
        st.caption("Comment counts cover sampled threads only. A zero means the pilot found no direct match in those threads.")
    else:
        st.caption("The boundary trading sessions have partial coverage. A zero means the pilot found no qualifying post in the sample.")

    with st.expander("Sample coverage by subreddit"):
        st.dataframe(pd.DataFrame([
            {"Subreddit": label, "Posts scanned": archive[key]["posts_scanned"],
             "Posts matched": archive[key]["posts_matched"], "Comment threads": archive[key]["comment_threads"],
             "Comments scanned": archive[key]["comments_scanned"], "Comments matched": archive[key]["comments_matched"]}
            for key, label in COMMUNITIES.items()
        ]), hide_index=True, width="stretch")

    with st.expander("Matching method and limitations"):
        quota = summary["comment_sample"]["max_threads_per_subreddit_per_week"]
        st.markdown(
            f"- The pilot samples up to {quota} threads per subreddit per week from posts that match one stock. "
            "It selects threads deterministically without using their vote or comment counts.\n"
            "- A comment must mention a single covered stock in its own text. Short symbols such as `T` need "
            "a cashtag or a company name.\n"
            "- The pilot applies the 9:30 a.m. New York cutoff to publication times. Archived text may include "
            "later edits. Match accuracy and permission for academic use remain to be verified.\n"
        )
        st.markdown("[Arctic Shift archive and collection notes](https://github.com/ArthurHeitmann/arctic_shift/blob/master/file_content_explanations.md)")



def net_sentiment(counts):
    return 100 * (counts["positive"] - counts["negative"]) / counts["scored"].where(counts["scored"] > 0)


def show_tone():
    paths = {
        key: (PILOT_DIR / f"{key}_tone.csv", PILOT_DIR / f"{key}_tone_summary.json")
        for key in ("latest", "november")
    }
    periods = [key for key, files in paths.items() if all(path.is_file() for path in files)]
    if not periods:
        st.info("Dated Reddit sentiment is unavailable.")
        return
    period = st.radio("Publication window", periods, horizontal=True, key="tone_period",
                      format_func={"latest": "Latest archived week", "november": "November two-week sample"}.get)
    table_path, info_path = paths[period]
    rows = pd.read_csv(table_path)
    info = json.loads(info_path.read_text(encoding="utf-8"))
    cutoff = pd.Timestamp(info["cutoff_utc_exclusive"])
    final_date = (cutoff - pd.Timedelta(seconds=1)).date()
    st.caption(f"Archive search window · {ui.display_date(info['utc_start_inclusive'])} to "
               f"{ui.display_date(final_date)} (UTC) · Arctic Shift")
    if not info["complete_for_requested_window"]:
        st.caption(f"Last date is partial. The extraction stops at {cutoff:%H:%M} UTC.")
    unobserved = info.get("post_dates_without_archive_records_utc", [])
    if unobserved:
        dates = ", ".join(ui.display_date(day) for day in unobserved)
        st.info(f"Arctic Shift returned no posts from the three sampled subreddits on {dates} (UTC). "
                "The date table shows zero scored posts for these days.")
    company_keys = ["ticker", "company_name"]
    choices = rows[company_keys].drop_duplicates().sort_values("ticker")
    names = dict(zip(choices["ticker"], choices["company_name"]))
    ticker = st.selectbox("Company", [None, *names], key="tone_ticker",
                          format_func=lambda value: f"{value} · {names[value]}" if value else "All 30 stocks")
    company_rows = rows[rows["ticker"] == ticker] if ticker else rows
    labels = ["positive", "neutral", "negative"]
    count_columns = ["scored", *labels]
    combined_companies = company_rows.groupby(company_keys)[count_columns].sum()
    combined_totals = company_rows.groupby("record_type")[count_columns].sum()
    final_score = net_sentiment(combined_totals.sum().to_frame().T).iat[0]
    by_type = combined_totals["scored"]
    posts, comments = by_type.get("posts", 0), by_type.get("comments", 0)
    combined_card, _ = st.columns([2, 3])
    ui.kpi(combined_card, "Final Reddit score", f"{final_score:+.1f}" if pd.notna(final_score) else "—",
           f"{posts:,} posts and {comments:,} sampled comments", lead=True)
    st.caption("The final score pools both discussion types. Each scored text contributes equally.")

    date_keys = ["publication_date", *company_keys]
    counts_by_type = company_rows.groupby([*date_keys, "record_type"])[count_columns].sum()
    daily_combined = counts_by_type.groupby(level=date_keys).sum()
    daily_combined["final_reddit_score"] = net_sentiment(daily_combined)
    type_totals = counts_by_type["scored"].unstack(fill_value=0).reindex(columns=["posts", "comments"], fill_value=0)
    daily_combined = daily_combined.join(type_totals).reset_index()

    st.subheader("Final Reddit score by company and date")
    st.caption("Posts and sampled comments are combined for each UTC publication date. "
               "A blank score means no texts were scored for that company on that date.")
    st.dataframe(
        daily_combined.sort_values(["publication_date", "scored", "ticker"], ascending=[False, False, True]),
        hide_index=True, width="stretch",
        column_order=["publication_date", "ticker", "company_name", "final_reddit_score", "posts", "comments", "scored"],
        column_config={
            "publication_date": "Published (UTC)", "ticker": "Ticker", "company_name": "Company",
            "final_reddit_score": st.column_config.NumberColumn("Final Reddit score", format="%.1f"),
            "posts": "Posts scored", "comments": "Sampled comments scored", "scored": "Total scored",
        },
    )

    kind = st.radio("Discussion type", ["posts", "comments"], horizontal=True, key="tone_kind",
                    format_func={"posts": "Posts", "comments": "Sampled comments"}.get)
    selected = company_rows[company_rows["record_type"] == kind]
    daily = selected.groupby("publication_date")[count_columns].sum()
    totals = daily.sum()
    daily["net_sentiment"] = net_sentiment(daily)
    overall = net_sentiment(pd.DataFrame([totals])).iat[0]
    score_column = st.column_config.NumberColumn("Net score", format="%.1f")
    observed = daily.index[daily["scored"] > 0]
    if len(observed):
        st.caption(f"Most recent scored publication in this selection · {ui.display_date(observed[-1])} (UTC)")
    if kind == "comments":
        threads = sum(item["comment_threads"] for item in info["by_community"].values())
        st.caption(f"Comments came from {threads:,} sampled threads. Only replies with a direct single-stock mention are scored.")

    cards = st.columns(5)
    score_display = f"{overall:+.1f}" if pd.notna(overall) else "—"
    ui.kpi(cards[0], "Net sentiment score", score_display, "Selected stocks and dates" if pd.notna(overall) else "No scored texts", lead=True)
    ui.kpi(cards[1], "Texts scored", f"{totals['scored']:,}", "For this selection")
    for card, label in zip(cards[2:], labels):
        subtitle = f"{totals[label] / totals['scored']:.0%} of scored texts" if totals["scored"] else "No scored texts"
        ui.kpi(card, label.title(), f"{totals[label]:,}", subtitle)
    st.caption("Net score = 100 × (positive − negative) ÷ texts scored. The scale runs from −100 to +100. "
               "All scored texts, including neutral ones, count in the denominator. Blank cells have no scored texts.")

    companies = selected.groupby(company_keys)[count_columns].sum()
    companies["net_sentiment"] = net_sentiment(companies)
    companies["final_reddit_score"] = net_sentiment(combined_companies)
    companies["combined_scored"] = combined_companies["scored"]
    companies = companies.reset_index()
    counts = companies[labels]
    tied = counts.eq(counts.max(axis=1), axis=0).sum(axis=1) > 1
    companies["tone"] = (counts.idxmax(axis=1).str.title()
                         .mask(tied, "Mixed")
                         .mask(companies["scored"].eq(0), "No scored texts"))

    st.subheader("Sentiment by company")
    st.dataframe(companies.sort_values(["scored", "ticker"], ascending=[False, True]),
                 hide_index=True, width="stretch",
                 column_order=["ticker", "company_name", "final_reddit_score", "combined_scored",
                               "net_sentiment", "tone", "scored", *labels],
                 column_config={"ticker": "Ticker", "company_name": "Company",
                                "final_reddit_score": st.column_config.NumberColumn("Final Reddit score", format="%.1f"),
                                "combined_scored": "Texts in final score",
                                "net_sentiment": st.column_config.NumberColumn("Selected type score", format="%.1f"),
                                "tone": "Most common tone", "scored": "Texts scored (selected type)",
                                "positive": "Positive", "neutral": "Neutral", "negative": "Negative"})
    st.caption("Most common tone is the FinBERT label assigned most often to texts mentioning that company. "
               "Mixed means the top labels tied. Use the text count to gauge how much discussion each label summarizes.")

    if totals["scored"]:
        fig = go.Figure()
        for label, color in zip(labels, [ui.POS, "#8A9BB0", ui.NEG]):
            fig.add_bar(x=daily.index, y=daily[label], name=label.title(), marker_color=color)
        fig.update_layout(barmode="stack", xaxis_type="category", xaxis_title="Publication date (UTC)",
                          yaxis_title="Texts scored")
        ui.chart(fig, 330, f"{ticker} sentiment by publication date" if ticker else "Sentiment by publication date across all stocks")
    else:
        st.info("The filters returned zero scored texts for this selection.")
    st.dataframe(daily.sort_index(ascending=False).reset_index(), hide_index=True, width="stretch",
                 column_order=["publication_date", "net_sentiment", "scored", *labels],
                 column_config={"publication_date": "Published (UTC)", "net_sentiment": score_column,
                                "scored": "Texts scored",
                                "positive": "Positive", "neutral": "Neutral", "negative": "Negative"})
    st.caption("FinBERT classifies the tone of the text. It can misread sarcasm and may not identify the author’s view "
               "on the stock.")
