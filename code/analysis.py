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
    - sentiment_gap: sentiment_z - value_z. Negative = r/nba is colder on him
      than his value (underrated); positive = warmer (overrated). The verdict
      is about these outliers, not about how well sentiment tracks value.
    - verdict: "underrated" / "fair" / "overrated", for a gap more than
      VERDICT_CUTOFF of the gap's own standard deviations from 0
    - rank: 1 = most underrated (most negative gap)
    - sentiment_residual: distance from the line fitted through sentiment vs.
      value (numpy.polyfit); kept for the scatter chart's trend line
    - attention_gap, attention_verdict: the same gap for how much he's talked
      about (z of log mentions) instead of how warmly:
      "under-discussed" / "normal" / "over-discussed"
    - sentiment_through: last game date with sentiment; stats_as_of: the date
      of the value snapshot
    - headshot_url, logo_url: NBA.com images (linked, never downloaded)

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
    HEADSHOT_URL,
    LOGO_URL,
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


def in_spreads(gap: pd.Series) -> pd.Series:
    """A gap in units of its own standard deviation, for the verdict cutoff.
    (Two unrelated z-scores differ by ~1.4 sd on average, so a raw +-1 cutoff
    would call far too many players under- or overrated.)"""
    spread = gap.std()
    return gap / spread if spread > 1e-9 else gap * 0.0


def underrated_scores(table: pd.DataFrame,
                      metric: str = SENTIMENT_METRIC) -> pd.DataFrame:
    """Add value_z, sentiment_z, sentiment_gap, verdict, rank, and
    sentiment_residual.

    The gap compares each player with himself: how far his sentiment sits
    above or below his own value, both in standard deviations. Jokić at value
    +2.7 and sentiment -1.5 is a -4.2 gap: an extreme underrated outlier.
    """
    table = table.copy()
    table["value_z"] = zscore(table["total_value"])
    table["sentiment_z"] = zscore(table[metric])
    table["sentiment_gap"] = table["sentiment_z"] - table["value_z"]
    table["verdict"] = verdicts(in_spreads(table["sentiment_gap"]),
                                "underrated", "overrated")
    table["rank"] = table["sentiment_gap"].rank(method="first").astype("Int64")
    table["sentiment_residual"] = fit_residuals(table["value_z"], table["sentiment_z"])
    return table


def attention_scores(table: pd.DataFrame) -> pd.DataFrame:
    """Add attention_gap and attention_verdict: talked about less or more than
    his value. Uses log(mentions), because a handful of stars get most of the
    mentions and would otherwise be the only outliers."""
    table = table.copy()
    table["attention_gap"] = zscore(np.log(table["mentions"])) - table["value_z"]
    table["attention_verdict"] = verdicts(in_spreads(table["attention_gap"]),
                                          "under-discussed", "over-discussed")
    return table


def add_image_urls(table: pd.DataFrame) -> pd.DataFrame:
    """Add headshot_url and logo_url: NBA.com's images, keyed by the same IDs
    nba_api uses. Linked, not downloaded (they're the NBA's photos). Players
    without a photo get NBA.com's gray silhouette, never a broken image."""
    table = table.copy()
    table["headshot_url"] = [HEADSHOT_URL.format(player_id=p) for p in table["player_id"]]
    table["logo_url"] = [LOGO_URL.format(team_id=t) if pd.notna(t) else pd.NA
                         for t in table["team_id"]]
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
       "sentiment_gap", "verdict", "rank", "sentiment_residual", "attention_gap",
       "attention_verdict", "sentiment_through", "stats_as_of", "headshot_url",
       "logo_url"]
)


def build() -> dict:
    """player_summary and player_daily from the pipeline's output tables."""
    sentiment = pd.read_parquet(output_path("sentiment"))
    player_sentiment = pd.read_parquet(output_path("player_sentiment"))
    player_stats = pd.read_parquet(output_path("player_stats"))
    players = pd.read_parquet(output_path("players"))
    teams = pd.read_parquet(output_path("teams"))

    summary = add_image_urls(attention_scores(underrated_scores(
        player_table(player_sentiment, player_stats, teams))))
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
            SENTIMENT_METRIC, "sentiment_gap", "verdict", "attention_verdict"]
    print("\nMost underrated:")
    print(summary[show].head(8).round(2).to_string(index=False))
    print("\nMost overrated:")
    print(summary[show].tail(8).round(2).to_string(index=False))
