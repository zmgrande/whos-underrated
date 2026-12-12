"""
dashboard.py — Who's Underrated?

    streamlit run code/dashboard.py

Reads output/player_summary.parquet (written by run_pipeline.py). The page only
assembles: tables come from the underrated package, figures from charts.py.
"""

import os

import streamlit as st

from underrated import output_path

st.set_page_config(page_title="Who's Underrated?", layout="wide")
st.title("Who's Underrated?")
st.caption("r/nba post-game sentiment vs. on-court value")

summary_file = output_path("player_summary")
if not os.path.exists(summary_file):
    st.info("No pipeline output yet. Run `python code/run_pipeline.py` first.")
    st.stop()
