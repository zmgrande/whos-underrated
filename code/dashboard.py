"""
dashboard.py — Who's Underrated?

    streamlit run code/dashboard.py

Reads output/player_summary.parquet and output/player_daily.parquet (written
by analysis.py). The page only assembles: the numbers come from analysis.py,
the figures from underrated/charts.py.

Filters narrow what's shown; they don't recompute anything. A player's gap
and verdict are always relative to every eligible player.
"""

import os

import pandas as pd
import streamlit as st

from underrated import output_path
from underrated.charts import gap_leaderboard, label_breakdown, player_trend, value_scatter
from underrated.settings import MIN_MENTIONS, SENTIMENT_METRIC

st.set_page_config(page_title="Who's Underrated?", layout="wide")
st.title("Who's Underrated?")
st.caption("r/nba post-game thread sentiment vs. on-court value, season to date")


@st.cache_data
def load(table: str) -> pd.DataFrame:
    """One pipeline table, read once and reused across reruns of the page."""
    return pd.read_parquet(output_path(table))


missing = [t for t in ("player_summary", "player_daily")
           if not os.path.exists(output_path(t))]
if missing:
    st.info("No pipeline output yet. Run the pipeline first:\n\n"
            "```\npython code/teams_players.py\npython code/games_threads.py\n"
            "python code/mentions.py\npython code/sentiment.py\n"
            "python code/analysis.py\n```")
    st.stop()

summary, daily = load("player_summary"), load("player_daily")
st.caption(f"Sentiment through **{summary['sentiment_through'].iloc[0]}** · "
           f"stats as of **{summary['stats_as_of'].iloc[0]}** · "
           f"{len(summary)} players with {MIN_MENTIONS}+ sampled mentions")

# --- Filters: one row above the charts -----------------------------------------------
left, middle, right = st.columns([2, 3, 2])
measure = left.radio("Compare value with", ["sentiment", "attention"], horizontal=True,
                     help="sentiment: how warmly r/nba talks about him. "
                          "attention: how much it talks about him.")
teams = middle.multiselect("Teams", sorted(summary["abbreviation"].dropna().unique()))
min_mentions = right.slider("Minimum mentions", MIN_MENTIONS,
                            max(MIN_MENTIONS, int(summary["mentions"].max())),
                            MIN_MENTIONS)

shown = summary[summary["mentions"] >= min_mentions]
if teams:
    shown = shown[shown["abbreviation"].isin(teams)]
if shown.empty:
    st.warning("No players match these filters.")
    st.stop()

overview, player = st.tabs(["Overview", "Player"])

# --- Overview --------------------------------------------------------------------------
with overview:
    st.plotly_chart(value_scatter(shown, measure=measure, show_trend=True),
                    width="stretch")
    chart_col, mix_col = st.columns(2)
    chart_col.plotly_chart(gap_leaderboard(shown, n=8, measure=measure), width="stretch")
    mix_col.plotly_chart(label_breakdown(shown, n=12), width="stretch")

    st.subheader("All players")
    gap_col = "sentiment_gap" if measure == "sentiment" else "attention_gap"
    verdict_col = "verdict" if measure == "sentiment" else "attention_verdict"
    table = shown.sort_values(gap_col)[
        ["headshot_url", "full_name", "abbreviation", verdict_col, gap_col,
         "total_value", SENTIMENT_METRIC, "mentions", "positive", "neutral",
         "negative", "per", "ws", "vorp", "net_rating"]]
    st.dataframe(
        table, hide_index=True, width="stretch",
        column_config={
            "headshot_url": st.column_config.ImageColumn("", width="small"),
            "full_name": "Player", "abbreviation": "Team",
            verdict_col: "Verdict",
            gap_col: st.column_config.NumberColumn("Gap", format="%+.2f"),
            "total_value": st.column_config.NumberColumn("Value (z)", format="%.2f"),
            SENTIMENT_METRIC: st.column_config.NumberColumn("Sentiment", format="%+.2f"),
            "per": st.column_config.NumberColumn("PER", format="%.1f"),
            "ws": st.column_config.NumberColumn("WS", format="%.1f"),
            "vorp": st.column_config.NumberColumn("VORP", format="%.1f"),
            "net_rating": st.column_config.NumberColumn("Net rtg", format="%+.1f"),
        },
    )

# --- One player ------------------------------------------------------------------------
with player:
    choices = shown.sort_values("rank")
    name = st.selectbox("Player", choices["full_name"],
                        help="Ordered from most underrated to most overrated")
    row = choices[choices["full_name"] == name].iloc[0]

    photo, facts = st.columns([1, 4])
    photo.image(row["headshot_url"], width=180)
    if isinstance(row["logo_url"], str):
        photo.image(row["logo_url"], width=70)
    facts.markdown(f"### {row['full_name']} · {row['abbreviation']}  \n"
                   f"**{row['verdict']}** (gap {row['sentiment_gap']:+.2f}) · "
                   f"attention: **{row['attention_verdict']}**")
    stats = facts.columns(6)
    stats[0].metric("Value (z)", f"{row['total_value']:.2f}")
    stats[1].metric("PER", f"{row['per']:.1f}")
    stats[2].metric("WS", f"{row['ws']:.1f}")
    stats[3].metric("VORP", f"{row['vorp']:.1f}")
    stats[4].metric("Net rating", f"{row['net_rating']:+.1f}")
    stats[5].metric("Sentiment", f"{row[SENTIMENT_METRIC]:+.2f}",
                    help=f"{row['mentions']} sampled mentions, weighted by Reddit score")

    trend_col, mix_col = st.columns([3, 2])
    trend_col.plotly_chart(player_trend(daily, int(row["player_id"])), width="stretch")
    mix_col.plotly_chart(label_breakdown(summary, [row["player_id"]]), width="stretch")
