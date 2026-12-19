"""G. Research Reports: final research report (when built from final results), downloads, run metadata."""

import io
import json
import re
from zipfile import ZIP_DEFLATED, ZipFile

import streamlit as st

import data
import ui

FIGURE = re.compile(r"!\[[^\]]*\]\((figures/[^)]+)\)")

STATIC_DOCS = [("Data coverage report", "DATA_COVERAGE.md"), ("Universe selection", "UNIVERSE_SELECTION.md"),
               ("Source decision log", "SOURCE_DECISION_LOG.md"), ("Technical documentation", "TECHNICAL_DOCUMENTATION.md"),
               ("Requirements reconciliation", "REQUIREMENTS_RECONCILIATION.md"), ("Handover audit", "CLAUDE_HANDOVER_AUDIT.md")]


def _render_markdown_with_images(md: str):
    """st.markdown cannot load local images; split on image tags and render them with st.image."""
    parts = FIGURE.split(md)
    for i, part in enumerate(parts):
        if i % 2 == 1:
            p = data.REPORTS / part
            if p.exists():
                st.image(str(p), width="stretch")
        elif part.strip():
            st.markdown(part)


def report_archive(markdown, manifest):
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("FINAL_RESEARCH_REPORT.md", markdown)
        if manifest is not None:
            archive.writestr("run_manifest.json", json.dumps(manifest, indent=2))
        figures_dir = (data.REPORTS / "figures").resolve()
        for relative in dict.fromkeys(FIGURE.findall(markdown)):
            figure = (data.REPORTS / relative).resolve()
            if figure.is_file() and figure.is_relative_to(figures_dir):
                archive.write(figure, relative)
    return buffer.getvalue()


def render():
    ui.header("Reports", "The final research report and the project documents, with downloads.")
    r = data.readiness()
    ev = data.CFG.evaluation
    c = st.columns(3)
    man = None
    if r.report_final:
        try:
            man = json.loads(data.P["run_manifest"].read_text(encoding="utf-8"))
        except (OSError, ValueError):
            man = None
    generated = man.get("generated_utc") if man else None
    ui.kpi(c[0], "Report generated", ui.display_date(generated) if generated and generated[:4].isdigit() else "—",
           "Latest completed analysis" if r.report_final else "Awaiting a completed report", lead=True, small=True)
    ui.kpi(c[1], "Period studied", f"{ev.in_sample.start_date[:4]}–{ev.out_of_sample.end_date[:4]}", f"plus the {ev.final_holdout.start_date[:4]} final test", small=True)
    ui.kpi(c[2], "Data files recorded", f"{len(man['data_files'])}" if man else "—", "each with a SHA-256 checksum" if man else "", small=True)
    st.write("")

    tab1, tab2 = st.tabs(["Research report", "Project documents"])
    with tab1:
        md = data.read_text(data.P["report"]) if r.report_final else None
        if md:
            st.write("The report covers the data, methodology, results, and limitations. The ZIP includes the "
                     "figures and run record alongside the report.")
            st.download_button("Download research package", report_archive(md, man),
                               file_name="financial-sentiment-research.zip", mime="application/zip", type="primary")
            with st.expander("Read the research report"):
                _render_markdown_with_images(md)
        else:
            st.info("The research report will appear here after the latest build finishes.")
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
