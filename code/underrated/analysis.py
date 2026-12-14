"""
analysis.py — from scored mentions to "who's underrated".

    player_sentiment(sentiment, comments) -> DataFrame
        mentions, mean score, upvote-weighted score, positive/negative split
    shrink(df, column, weight_column) -> Series
        pull small samples toward the league mean
    underrated_table(player_sentiment, values) -> DataFrame
        regress sentiment on value; residual < 0 means underrated
"""

from settings import output_path
import pandas as pd

def load_values():
    players = pd.read_parquet(output_path("players"))
    stats = pd.read_parquet(output_path("player_stats"))
    teams = pd.read_parquet(output_path("teams"))
    return players, stats, teams

players, stats, teams = load_values()
print(players.columns)
print(stats.columns)
print(teams.columns)

cols = ['full_name', "abbreviation", "net_rating", "per", "ws", "vorp", "wins", "losses"]

master = pd.merge(players, stats, on="player_id", how="left").merge(teams, on="team_id", how="left")[cols]
print(master.head())

