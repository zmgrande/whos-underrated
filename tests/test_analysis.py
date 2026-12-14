"""Unit tests for analysis.py, on small hand-checkable tables."""

import pandas as pd
import pytest

from analysis import (
    attention_scores,
    fit_residuals,
    player_daily,
    player_table,
    underrated_scores,
    verdicts,
    zscore,
)


def test_player_table_applies_mention_and_minutes_cutoffs():
    sentiment = pd.DataFrame({
        "player_id": [1, 2, 3], "full_name": ["A", "B", "C"], "team_id": [10, 10, 20],
        "mentions": [12, 3, 9], "weighted_distribution": [0.2, 0.5, -0.1],
    })
    stats = pd.DataFrame({
        "player_id": [1, 2, 3], "minutes": [800, 900, 50], "per": [20, 15, 30],
        "ws": [3, 2, 0.1], "vorp": [1, 0.5, 0], "net_rating": [5, 1, -2],
        "total_value": [1.2, 0.3, None],       # C is under MIN_MINUTES
    })
    teams = pd.DataFrame({"team_id": [10, 20], "abbreviation": ["PHI", "DEN"],
                          "wins": [15, 12], "losses": [8, 11]})
    table = player_table(sentiment, stats, teams, min_mentions=5)
    assert list(table["full_name"]) == ["A"]           # B: 3 mentions, C: no value
    assert table.loc[0, "abbreviation"] == "PHI"


def test_zscore_and_fit_residuals():
    assert zscore(pd.Series([1.0, 2.0, 3.0])).tolist() == [-1.0, 0.0, 1.0]
    x = pd.Series([0.0, 1.0, 2.0, 3.0])
    assert fit_residuals(x, 2 * x + 1).tolist() == [0.0] * 4    # all on the line
    off = fit_residuals(x, pd.Series([0.0, 1.0, 2.0, 0.0]))       # last one is low
    assert off.idxmin() == 3 and off.std() == pytest.approx(1.0)
    assert fit_residuals(x[:2], x[:2]).isna().all()      # too few to fit a line


def test_verdicts():
    labels = verdicts(pd.Series([-1.5, 0.2, 1.1]), "underrated", "overrated", cutoff=1)
    assert labels.tolist() == ["underrated", "fair", "overrated"]


def test_underrated_is_low_sentiment_for_the_value():
    # Sentiment tracks value for everyone except D: high value, cold reception.
    table = pd.DataFrame({
        "full_name": ["A", "B", "C", "D", "E", "F"],
        "total_value": [-1.0, -0.5, 0.0, 1.5, 0.5, 1.0],
        "weighted_distribution": [-0.5, -0.25, 0.0, -0.6, 0.25, 0.5],
        "mentions": [5, 6, 8, 40, 10, 20],
    })
    scored = attention_scores(underrated_scores(table))
    most = scored.sort_values("rank").iloc[0]
    assert most["full_name"] == "D" and most["verdict"] == "underrated"
    assert scored["rank"].tolist().count(1) == 1
    assert set(scored["attention_verdict"]) <= {"under-discussed", "normal",
                                                "over-discussed"}


def test_gap_ranks_the_player_against_his_own_value():
    # High value, cold reception: underrated even though nobody tracks value.
    table = pd.DataFrame({"total_value": [2.0, 0.0, -2.0, 1.0, -1.0],
                          "weighted_distribution": [-0.8, 0.0, 0.0, 0.2, -0.1],
                          "mentions": [30, 8, 6, 10, 5]})
    scored = underrated_scores(table)
    assert scored.loc[scored["rank"] == 1].index[0] == 0
    assert scored["sentiment_gap"].tolist() == pytest.approx(
        (scored["sentiment_z"] - scored["value_z"]).tolist())
    assert scored["sentiment_gap"].idxmax() == 2       # worst player, neutral talk


def test_image_urls_use_nba_ids():
    from analysis import add_image_urls
    urls = add_image_urls(pd.DataFrame({"player_id": [203999], "team_id": [1610612743]}))
    assert urls.loc[0, "headshot_url"].endswith("/203999.png")
    assert "/1610612743/" in urls.loc[0, "logo_url"]


def test_player_daily_one_row_per_player_and_night():
    sentiment = pd.DataFrame({
        "comment_id": ["a", "b", "c"], "post_id": ["p", "p", "q"],
        "player_id": [1, 1, 1], "game_date": ["2026-12-02", "2026-12-02", "2026-12-04"],
        "in_game": [True, True, False], "score": [100, 300, 10],
        "distribution": [-1.0, 0.0, 0.5],
        "label": ["negative", "neutral", "positive"],
    })
    players = pd.DataFrame({"player_id": [1], "full_name": ["Nikola Jokić"]})
    daily = player_daily(sentiment, players)
    assert daily["game_date"].tolist() == ["2026-12-02", "2026-12-04"]
    first = daily.iloc[0]
    assert (first.mentions, first.negative, first.neutral, first.positive) == (2, 1, 1, 0)
    assert first.weighted_distribution == pytest.approx(-100 / 400)
