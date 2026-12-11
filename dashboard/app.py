"""Multi-Source Financial Sentiment & Alpha Engine — research dashboard (Streamlit).

Launch from the project root:
    C:\\Users\\PC\\anaconda3\\python.exe -m streamlit run dashboard\\app.py

Read-only: the dashboard never writes data, never runs the pipeline and never loads FinBERT.
Datasets that are not final (e.g. Gold v2 while scoring runs) are shown as "processing".
"""

import sys
import traceback
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "views"))

st.set_page_config(page_title="Sentiment Alpha · Research", page_icon=":material/insights:", layout="wide",
                   initial_sidebar_state="expanded")

import data  # noqa: E402
import ui  # noqa: E402
from views import backtest, market, overview, reports, sentiment, signals, sources  # noqa: E402

ui.setup()
data.invalidate_if_changed()  # pick up a new daily update without restarting the server


def safe(fn):
    def run():
        try:
            fn()
        except FileNotFoundError as e:
            ui.unavailable("Data not available", f"A required dataset is missing: <code>{e.filename or e}</code>.")
        except Exception as e:  # noqa: BLE001 - show a clear error state instead of a crash
            ui.unavailable("Something went wrong on this page", f"{type(e).__name__}: {e}")
            with st.expander("Technical details"):
                st.code(traceback.format_exc())
    return run


PAGES = {
    "Results": [
        st.Page(safe(overview.render), title="Overview", icon=":material/space_dashboard:", url_path="overview", default=True),
        st.Page(safe(backtest.render), title="Strategy test", icon=":material/query_stats:", url_path="backtest"),
        st.Page(safe(signals.render), title="Signals", icon=":material/swap_vert:", url_path="signals"),
    ],
    "Data": [
        st.Page(safe(sentiment.render), title="News mood", icon=":material/article:", url_path="sentiment"),
        st.Page(safe(market.render), title="Prices", icon=":material/candlestick_chart:", url_path="market"),
        st.Page(safe(sources.render), title="Data sources", icon=":material/database:", url_path="sources"),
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
    r = data.readiness()
    lu = data.last_update()
    lines = []
    if lu:
        lines.append(f"Data through <b>{lu.get('data_through')}</b>")
        lines.append(f"Updated {str(lu.get('finished_utc', ''))[:16].replace('T', ' ')} UTC · {lu.get('status')}")
    lines.append("Sentiment scores: final" if r.gold_final else
                 f"Sentiment scores: processing ({(r.scored_so_far or 0):,} done)")
    st.markdown("<div class='small' style='line-height:1.7'>" + "<br>".join(lines) + "</div>", unsafe_allow_html=True)
    st.write("")
    if st.button("Refresh data", icon=":material/refresh:", width="stretch", type="secondary"):
        st.cache_data.clear()
        st.rerun()
    st.markdown("<div class='small' style='margin-top:.6rem'>Read-only research view. Not investment advice.</div>",
                unsafe_allow_html=True)
nav.run()
