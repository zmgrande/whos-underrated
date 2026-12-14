"""
analysis.py

Compares what r/nba thinks of each player with what he's worth on the court,
season to date, and writes the tables the dashboard reads:

(1) player_summary — one row per eligible player
    - player_id, full_name, abbreviation, wins, losses
    - value: minutes, per, ws, vorp, net_rating, total_value
    - sentiment: mentions, in_game_mentions, positive, neutral, negative, score,
      mean_distribution, weighted_distribution
    - value_z, sentiment_z: both on one scale (z-scores among these players)
    - sentiment_residual: sentiment_z minus what the fitted line predicts from
      value_z, in standard deviations. Negative = r/nba is colder on him than
      his value says (underrated); positive = warmer (overrated)
    - verdict: "underrated" / "fair" / "overrated" (beyond +-VERDICT_CUTOFF)
    - rank: 1 = most underrated
    - attention_residual, attention_verdict: the same comparison for how much
      he's talked about (log of mentions) instead of how warmly:
      "under-discussed" / "normal" / "over-discussed"
    - sentiment_through: last game date with sentiment; stats_as_of: the date
      of the value snapshot

(2) player_daily — one row per (player, night he was mentioned), for the
    trend chart: mentions, label counts, score, both distributions. Nights
    with no mentions have no row: that's "no data", not neutral.

Eligible = at least MIN_MINUTES played (so total_value exists) and at least
MIN_MENTIONS sampled mentions (so the sentiment isn't one or two comments).

Run after teams_players.py and sentiment.py:

    python code/analysis.py
"""

import numpy as np
import pandas as pd

from sentiment import sentiment_totals
from underrated.settings import (
    MIN_MENTIONS,
    SENTIMENT_METRIC,
    VERDICT_CUTOFF,
    output_path,
)

VALUE_COLUMNS = ["minutes", "per", "ws", "vorp", "net_rating", "total_value"]


# --- Transforms --------------------------------------------------------------------


def player_table(player_sentiment: pd.DataFrame, player_stats: pd.DataFrame,
                 teams: pd.DataFrame, min_mentions: int = MIN_MENTIONS,
                 metric: str = SENTIMENT_METRIC) -> pd.DataFrame:
    """Sentiment, value and team record in one row per eligible player.

    total_value is already NA under MIN_MINUTES, so requiring it also applies
    the minutes cutoff. `metric` is the sentiment column compared with value;
    a player with no usable value for it (e.g. every comment scored 0) is out.
    """
    table = (player_sentiment
             .merge(player_stats[["player_id"] + VALUE_COLUMNS], on="player_id")
             .merge(teams[["team_id", "abbreviation", "wins", "losses"]],
                    on="team_id", how="left"))
    eligible = ((table["mentions"] >= min_mentions)
                & table["total_value"].notna() & table[metric].notna())
    return table[eligible].reset_index(drop=True)


def zscore(values: pd.Series) -> pd.Series:
    """How many standard deviations each value is above (+) or below (-) the mean."""
    return (values - values.mean()) / values.std()


def fit_residuals(x: pd.Series, y: pd.Series) -> pd.Series:
    """y minus the straight line fitted through (x, y), in standard deviations
    of those residuals. NA if there are too few players to fit a line."""
    if len(x) < 3:
        return pd.Series(np.nan, index=y.index)
    slope, intercept = np.polyfit(x.astype(float), y.astype(float), 1)
    residuals = y - (slope * x + intercept)
    spread = residuals.std()
    if not spread > 1e-9:          # everyone on the line: nobody is off it
        return residuals * 0.0
    return residuals / spread


def verdicts(residuals: pd.Series, low: str, high: str,
             cutoff: float = VERDICT_CUTOFF) -> pd.Series:
    """`low` below -cutoff, `high` above +cutoff, otherwise the middle label."""
    middle = "fair" if low == "underrated" else "normal"
    return pd.Series(np.select([residuals <= -cutoff, residuals >= cutoff],
                               [low, high], default=middle), index=residuals.index)


def underrated_scores(table: pd.DataFrame,
                      metric: str = SENTIMENT_METRIC) -> pd.DataFrame:
    """Add value_z, sentiment_z, sentiment_residual, verdict and rank.

    Fitting a line (numpy.polyfit) instead of subtracting value_z directly
    allows for fans not rewarding value one-for-one: the residual is how far
    a player sits from the typical sentiment for his level of value.
    """
    table = table.copy()
    table["value_z"] = zscore(table["total_value"])
    table["sentiment_z"] = zscore(table[metric])
    table["sentiment_residual"] = fit_residuals(table["value_z"], table["sentiment_z"])
    table["verdict"] = verdicts(table["sentiment_residual"], "underrated", "overrated")
    table["rank"] = table["sentiment_residual"].rank(method="first").astype("Int64")
    return table


def attention_scores(table: pd.DataFrame) -> pd.DataFrame:
    """Add attention_residual and attention_verdict: talked about less or more
    than his value predicts. Uses log(mentions), because a handful of stars
    get most of the mentions and would otherwise dominate the line."""
    table = table.copy()
    attention_z = zscore(np.log(table["mentions"]))
    table["attention_residual"] = fit_residuals(table["value_z"], attention_z)
    table["attention_verdict"] = verdicts(table["attention_residual"],
                                          "under-discussed", "over-discussed")
    return table


def player_daily(sentiment: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """One row per (player, game_date) with at least one mention: the same
    totals as player_sentiment, split by night."""
    daily = sentiment_totals(sentiment, ["player_id", "game_date"]).reset_index()
    daily = players[["player_id", "full_name"]].merge(daily, on="player_id")
    return daily.sort_values(["player_id", "game_date"]).reset_index(drop=True)


# --- Run ---------------------------------------------------------------------------


SUMMARY_COLUMNS = (
    ["player_id", "full_name", "abbreviation", "wins", "losses"] + VALUE_COLUMNS
    + ["mentions", "in_game_mentions", "positive", "neutral", "negative", "score",
       "mean_distribution", "weighted_distribution", "value_z", "sentiment_z",
       "sentiment_residual", "verdict", "rank", "attention_residual",
       "attention_verdict", "sentiment_through", "stats_as_of"]
)


def build() -> dict:
    """player_summary and player_daily from the pipeline's output tables."""
    sentiment = pd.read_parquet(output_path("sentiment"))
    player_sentiment = pd.read_parquet(output_path("player_sentiment"))
    player_stats = pd.read_parquet(output_path("player_stats"))
    players = pd.read_parquet(output_path("players"))
    teams = pd.read_parquet(output_path("teams"))

    summary = attention_scores(underrated_scores(
        player_table(player_sentiment, player_stats, teams)))
    summary["sentiment_through"] = sentiment["game_date"].max()
    summary["stats_as_of"] = (player_stats["stats_as_of"].iloc[0]
                              if "stats_as_of" in player_stats else pd.NA)
    summary = summary[SUMMARY_COLUMNS].sort_values("rank").reset_index(drop=True)
    return {"player_summary": summary,
            "player_daily": player_daily(sentiment, players)}


if __name__ == "__main__":
    tables = build()
    for name, df in tables.items():
        df.to_parquet(output_path(name), index=False)
        print(f"{name}: {len(df)} rows -> {output_path(name)}")

    summary = tables["player_summary"]
    print(f"\n{len(summary)} eligible players (>= {MIN_MENTIONS} mentions); "
          f"sentiment through {summary['sentiment_through'].iloc[0]}, "
          f"stats as of {summary['stats_as_of'].iloc[0]}")
    print("verdicts:", summary["verdict"].value_counts().to_dict())
    show = ["rank", "full_name", "abbreviation", "total_value", "mentions",
            SENTIMENT_METRIC, "sentiment_residual", "verdict", "attention_verdict"]
    print("\nMost underrated:")
    print(summary[show].head(8).round(2).to_string(index=False))
    print("\nMost overrated:")
    print(summary[show].tail(8).round(2).to_string(index=False))
