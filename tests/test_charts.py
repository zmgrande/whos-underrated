"""Chart functions build figures from tiny hand-made tables (no files read)."""

import pandas as pd

from underrated.charts import gap_leaderboard, label_breakdown, player_trend, value_scatter

SUMMARY = pd.DataFrame({
    "player_id": [1, 2, 3, 4], "full_name": ["A", "B", "C", "D"],
    "abbreviation": ["DEN", "NYK", "POR", "MIA"],
    "value_z": [1.5, 0.5, -0.5, -1.5], "sentiment_gap": [-2.5, 0.0, 0.3, 2.2],
    "verdict": ["underrated", "fair", "fair", "overrated"],
    "attention_gap": [0.1, -1.4, 0.2, 1.1],
    "attention_verdict": ["normal", "under-discussed", "normal", "over-discussed"],
    "mentions": [20, 6, 8, 10], "positive": [2, 3, 4, 8], "neutral": [3, 2, 2, 1],
    "negative": [15, 1, 2, 1],
    "headshot_url": ["https://cdn.nba.com/headshots/nba/latest/260x190/1.png"] * 4,
})


def test_value_scatter_has_a_trace_per_verdict_and_labels_outliers():
    fig = value_scatter(SUMMARY, n_labels=1, n_headshots=1)
    names = [t.name for t in fig.data if t.name]
    assert names == ["underrated", "fair", "overrated"]
    assert {a.text for a in fig.layout.annotations} == {"A", "D"}
    assert len(fig.layout.images) == 2
    attention = value_scatter(SUMMARY, measure="attention", show_trend=True)
    assert any(t.name and t.name.startswith("trend") for t in attention.data)


def test_gap_leaderboard_orders_underrated_first_from_the_top():
    fig = gap_leaderboard(SUMMARY, n=1)
    assert list(fig.layout.yaxis.categoryarray) == ["D", "A"]   # drawn bottom-up
    assert [t.name for t in fig.data] == ["underrated", "fair", "overrated"]


def test_label_breakdown_shares_sum_to_100():
    fig = label_breakdown(SUMMARY, player_ids=[1])
    assert [t.name for t in fig.data] == ["negative", "neutral", "positive"]
    assert sum(t.x[0] for t in fig.data) == 100


def test_player_trend_skips_nights_without_data():
    daily = pd.DataFrame({
        "player_id": [1, 1, 2], "full_name": ["A", "A", "B"],
        "game_date": ["2026-12-02", "2026-12-04", "2026-12-02"],
        "weighted_distribution": [-0.5, None, 0.3], "mentions": [3, 1, 2],
        "positive": [0, 0, 1], "neutral": [1, 1, 1], "negative": [2, 0, 0],
    })
    fig = player_trend(daily, 1)
    assert list(fig.data[0].x) == ["2026-12-02"]
