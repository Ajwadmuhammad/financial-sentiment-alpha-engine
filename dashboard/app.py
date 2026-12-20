"""Multi-Source Financial Sentiment & Alpha Engine — research dashboard (Streamlit).

Launch from the project root:
    C:\\Users\\PC\\anaconda3\\python.exe -m streamlit run dashboard\\app.py

Read-only: the dashboard never writes data, never runs the pipeline and never loads FinBERT.
Datasets that are not final (e.g. Gold v2 while scoring runs) are shown as "processing".
"""

import logging
import sys
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "views"))

st.set_page_config(page_title="Sentiment Alpha · Research", page_icon=":material/insights:", layout="wide",
                   initial_sidebar_state="expanded")

import data  # noqa: E402
import ui  # noqa: E402
from views import backtest, discussion, market, overview, reports, sentiment, signals, sources  # noqa: E402

ui.setup()
data.invalidate_if_changed()  # pick up a new daily update without restarting the server


def safe(fn):
    def run():
        try:
            fn()
        except FileNotFoundError:
            logging.getLogger(__name__).exception("Dashboard file unavailable: %s", fn.__module__)
            st.warning("A required research file is temporarily unavailable. Reload the dashboard after the next update.")
        except Exception:
            logging.getLogger(__name__).exception("Dashboard page failed: %s", fn.__module__)
            st.error("This page could not load. Reload the dashboard to retry.")
    return run


PAGES = {
    "Results": [
        st.Page(safe(overview.render), title="Overview", icon=":material/space_dashboard:", url_path="overview", default=True),
        st.Page(safe(backtest.render), title="Backtest", icon=":material/query_stats:", url_path="backtest"),
        st.Page(safe(signals.render), title="Stock rankings", icon=":material/swap_vert:", url_path="signals"),
    ],
    "Data": [
        st.Page(safe(sentiment.render), title="News & sentiment", icon=":material/article:", url_path="sentiment"),
        st.Page(safe(market.render), title="Prices", icon=":material/candlestick_chart:", url_path="market"),
        st.Page(safe(sources.render), title="Data coverage", icon=":material/database:", url_path="sources"),
        st.Page(safe(discussion.render), title="Reddit discussion", icon=":material/forum:", url_path="discussion"),
    ],
    "Documents": [
        st.Page(safe(reports.render), title="Reports", icon=":material/description:", url_path="reports"),
    ],
}

st.logo(str(HERE / "assets" / "logo.svg"), size="large", icon_image=str(HERE / "assets" / "icon.svg"))
nav = st.navigation(PAGES)
with st.sidebar:
    st.divider()
    st.markdown("<div class='small'>Research dashboard · 30 US large caps · 2019–2026</div>", unsafe_allow_html=True)
    lu = data.last_update()
    if lu and lu.get("finished_utc"):
        finished = lu["finished_utc"][:16].replace("T", " ")
        status = {"ok": "completed", "completed_with_errors": "completed with errors"}.get(
            lu.get("status"), "status unavailable"
        )
        st.caption(f"Last recorded update: {finished} UTC · {status}")
    st.caption("Overview lists the coverage date for each dataset.")
    if st.button("Reload dashboard", width="stretch", type="secondary"):
        st.cache_data.clear()
        st.rerun()
    st.markdown("<div class='small' style='margin-top:.6rem'>Read-only research view. Not investment advice.</div>",
                unsafe_allow_html=True)
nav.run()
