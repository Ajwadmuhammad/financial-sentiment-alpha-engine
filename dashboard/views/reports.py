"""G. Research Reports: final research report (when built from final results), downloads, run metadata."""

import json
import re

import streamlit as st

import data
import ui

STATIC_DOCS = [("Data coverage report", "DATA_COVERAGE.md"), ("Universe selection", "UNIVERSE_SELECTION.md"),
               ("Source decision log", "SOURCE_DECISION_LOG.md"), ("Technical documentation", "TECHNICAL_DOCUMENTATION.md"),
               ("Requirements reconciliation", "REQUIREMENTS_RECONCILIATION.md"), ("Handover audit", "CLAUDE_HANDOVER_AUDIT.md")]


def _render_markdown_with_images(md: str):
    """st.markdown cannot load local images; split on image tags and render them with st.image."""
    parts = re.split(r"!\[[^\]]*\]\((figures/[^)]+)\)", md)
    for i, part in enumerate(parts):
        if i % 2 == 1:
            p = data.REPORTS / part
            if p.exists():
                st.image(str(p), width="stretch")
        elif part.strip():
            st.markdown(part)


def render():
    ui.header("Reports", "The final research report and the project documents, with downloads.")
    ui.how_to_read("The <b>research report</b> is the full write-up of the method and results, including the limits and "
                   "corrections. The <b>run manifest</b> lists every data file used, with a checksum so anyone can confirm "
                   "the files have not changed.")
    r = data.readiness()
    ev = data.CFG.evaluation
    c = st.columns(3)
    man = None
    if r.report_final:
        try:
            man = json.loads(data.P["run_manifest"].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            man = None
    ui.kpi(c[0], "Report generated", str(man["generated_utc"])[:16].replace("T", " ") + " UTC" if man else "—",
           "final" if r.report_final else "not final yet", lead=True, small=True)
    ui.kpi(c[1], "Period studied", f"{ev.in_sample.start_date[:4]}–{ev.out_of_sample.end_date[:4]}", f"plus the {ev.final_holdout.start_date[:4]} final test", small=True)
    ui.kpi(c[2], "Data files recorded", f"{len(man['data_files'])}" if man else "—", "each with a SHA-256 checksum" if man else "", small=True)
    st.write("")

    tab1, tab2 = st.tabs(["Research report", "Project documents"])
    with tab1:
        if r.report_final:
            md = data.read_text(data.P["report"])
            st.download_button("Download report (Markdown)", md, file_name="FINAL_RESEARCH_REPORT.md", mime="text/markdown")
            if man:
                st.download_button("Download run manifest (JSON)", json.dumps(man, indent=2), file_name="run_manifest.json",
                                   mime="application/json")
            _render_markdown_with_images(md)
        else:
            ui.awaiting_gold("Final research report", r)
            st.caption("A report generated during development from the incomplete Gold v2 dataset exists on disk but is "
                       "deliberately not displayed.")
    with tab2:
        names = [n for n, f in STATIC_DOCS if (data.DOCS / f).exists()]
        if not names:
            ui.unavailable("No documents", "Project documents not found.")
            return
        pick = st.selectbox("Document", names)
        fname = dict(STATIC_DOCS)[pick]
        text = data.read_text(data.DOCS / fname) or ""
        st.download_button(f"Download {fname}", text, file_name=fname, mime="text/markdown")
        st.markdown(text)
