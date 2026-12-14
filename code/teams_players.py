"""
teams_players.py

Builds the player and team tables:

(1) players
    - player_id (nba_api): int
    - full_name (nba_api): str
    - aliases: list[str] — full name, last name, and nicknames from data/nicknames.csv
    - team_id (nba_api): int, missing if the player is not on a roster

(2) player stats
    - player_id, gp, mpg, minutes (season total), net_rating (nba_api advanced)
    - per, ws, vorp (Basketball-Reference advanced page): float
    - total_value: average z-score of per, ws, vorp (players with MIN_MINUTES+);
      net_rating is kept as data but not averaged in
    - stats_as_of: the date of this season-to-date snapshot

(3) teams
    - team_id, team_name, abbreviation, nickname, city (nba_api static data)
    - wins, losses (nba_api)

Every function here is a transform: it takes data in and hands DataFrames back,
and never touches the network. The raw API responses come from the cached
extract steps in underrated/pipeline.py; only build() calls those.

    python code/teams_players.py
"""

import re
import unicodedata
from io import StringIO

import pandas as pd
from nba_api.stats.static import players, teams   # bundled data, no network call

from underrated.pipeline import (
    bbref_advanced_step,
    player_advanced_step,
    rosters_step,
    team_records_step,
    today,
)
from underrated.settings import MIN_MINUTES, NICKNAMES_FILE, SEASON, output_path, write_tables

NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}
# Averaged (as z-scores) into total_value. net_rating is still extracted and shown,
# but left out: it tracks team record (r = 0.70 with win %), not the player alone.
VALUE_STATS = ["per", "ws", "vorp"]


def result_set_frame(raw: dict, index: int = 0) -> pd.DataFrame:
    """One result set of a raw nba_api response as a DataFrame.

    nba_api JSON keeps column names and rows apart:
        {"resultSets": [{"headers": ["PLAYER_ID", ...], "rowSet": [[...], ...]}]}
    """
    result = raw["resultSets"][index]
    return pd.DataFrame(result["rowSet"], columns=result["headers"])


# --- Players -----------------------------------------------------------------------


def load_nicknames(path: str = NICKNAMES_FILE) -> pd.DataFrame:
    """player_id plus a list of nicknames.

    The CSV's `nicknames` column holds semicolon-separated names, e.g.
        1628983,Shai Gilgeous-Alexander,SGA;Shai
    """
    df = pd.read_csv(path, dtype={"player_id": "Int64", "nicknames": "string"})
    df["nicknames"] = df["nicknames"].fillna("").apply(
        lambda s: [name.strip() for name in s.split(";") if name.strip()]
    )
    return df[["player_id", "nicknames"]]


def strip_suffix(name: str) -> str:
    """'Jackson Jr.' -> 'Jackson'; 'Holland II' -> 'Holland'."""
    words = name.split()
    while len(words) > 1 and words[-1].lower().strip(".") in NAME_SUFFIXES:
        words.pop()
    return " ".join(words)


def build_aliases(row: pd.Series) -> list:
    """Full name, last name (without Jr./II), then any nicknames, without repeats."""
    names = [row["full_name"], strip_suffix(row["last_name"])]
    if isinstance(row["nicknames"], list):
        names += row["nicknames"]
    return list(dict.fromkeys(names))   # dict keys drop repeats and keep order


def load_players(nicknames: pd.DataFrame | None = None) -> pd.DataFrame:
    """
    Load all active NBA players from nba_api. If a nicknames dataframe is provided,
    merge it with the players dataframe on player_id. Adds an `aliases` list.
    """
    active = pd.DataFrame(players.get_active_players()).rename(columns={
        "id": "player_id",
    })[["player_id", "full_name", "last_name"]]
    if nicknames is not None:
        active = active.merge(nicknames, how="left", on="player_id")
    else:
        active["nicknames"] = None
    active["aliases"] = active.apply(build_aliases, axis=1)
    return active.drop(columns=["nicknames"])


def map_teams_players(players_df: pd.DataFrame, rosters_raw: dict) -> pd.DataFrame:
    """
    Adds each player's team_id from the raw nba_api commonallplayers response and
    returns the updated dataframe. If a player is not found in the response (or has
    no team), their team_id is missing.
    """
    rosters = result_set_frame(rosters_raw)[["PERSON_ID", "TEAM_ID"]].rename(
        columns={"PERSON_ID": "player_id", "TEAM_ID": "team_id"}
    )
    # nba_api uses team_id 0 for "no team".
    rosters["team_id"] = rosters["team_id"].replace(0, pd.NA).astype("Int64")
    players_df = players_df.drop(columns=["team_id"], errors="ignore")
    return players_df.merge(rosters, how="left", on="player_id")


# --- Player stats ------------------------------------------------------------------


def name_key(name: str) -> str:
    """A name reduced to plain lowercase words, for matching across sources.

        "Nikola Jokić"      -> "nikola jokic"
        "Jaren Jackson Jr." -> "jaren jackson"
        "P.J. Washington"   -> "pj washington"
    """
    ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    cleaned = re.sub(r"[^a-z ]", "", ascii_name.lower().replace("-", " "))
    return " ".join(word for word in cleaned.split() if word not in NAME_SUFFIXES)


def net_rating_table(advanced_raw: dict) -> pd.DataFrame:
    """gp, mpg, minutes and net_rating per player from the raw nba_api response."""
    net = result_set_frame(advanced_raw)[["PLAYER_ID", "GP", "MIN", "NET_RATING"]]
    net = net.rename(columns={
        "PLAYER_ID": "player_id", "GP": "gp", "MIN": "mpg",
        "NET_RATING": "net_rating",
    })
    # The Advanced table reports minutes per game even with per_mode "Totals",
    # so season minutes are rebuilt from games x minutes per game.
    net["minutes"] = (net["gp"] * net["mpg"]).round()
    return net


def bbref_advanced_table(html: str) -> pd.DataFrame:
    """PER, WS and VORP per player from the advanced page, keyed by name_key.

    Traded players have one row per team plus a combined row (2TM / TOT), and the
    combined row comes first, so keeping the first row per player keeps it.
    """
    tables = pd.read_html(StringIO(html))
    table = next(t for t in tables if "VORP" in t.columns)
    table = table[~table["Player"].isin(["Player", "League Average"])]
    table = table.drop_duplicates(subset="Player", keep="first").copy()
    for column in ["PER", "WS", "VORP"]:
        table[column] = pd.to_numeric(table[column], errors="coerce")
    table["name_key"] = table["Player"].astype(str).str.replace("*", "").apply(name_key)
    return table.rename(columns={"PER": "per", "WS": "ws", "VORP": "vorp"})[
        ["name_key", "per", "ws", "vorp"]
    ]


def map_stats_players(players_df: pd.DataFrame, advanced_raw: dict,
                      bbref_html: str) -> pd.DataFrame:
    """
    Builds a stats dataframe: net rating, games and minutes from the raw nba_api
    advanced response, and PER, WS and VORP from the Basketball-Reference page.
    Returns player_id, gp, mpg, minutes, net_rating, per, ws, and vorp. If a player
    is not found in a source, their stats from it are missing.
    """
    stats = players_df[["player_id", "full_name"]].copy()
    stats["name_key"] = stats["full_name"].apply(name_key)
    stats = stats.merge(net_rating_table(advanced_raw), how="left", on="player_id")
    stats = stats.merge(bbref_advanced_table(bbref_html), how="left", on="name_key")
    return stats[
        ["player_id", "gp", "mpg", "minutes", "net_rating", "per", "ws", "vorp"]
    ]


def add_total_value(stats: pd.DataFrame,
                    min_minutes: int = MIN_MINUTES) -> pd.DataFrame:
    """Add `total_value`: the average z-score of PER, WS and VORP.

    A z-score is (x - mean) / std, i.e. how many standard deviations a player is
    above (+) or below (-) average, which puts the three stats on one scale.
    Multiplying them instead breaks on negatives: WS -0.5 x VORP -0.4 is positive.

    Net rating is not averaged in: it mostly measures the team (r = 0.70 with team
    win %), and adding it pushed total_value's team correlation from 0.36 to 0.50.

    Only players with at least `min_minutes` count: rate stats like PER are wild
    in tiny samples (60 PER in 3 minutes), so they'd distort the mean and std.
    Players below the cutoff, or missing any of the three stats, get a missing
    total_value.
    """
    stats = stats.copy()
    qualified = stats["minutes"] >= min_minutes
    zscores = []
    for column in VALUE_STATS:
        pool = stats.loc[qualified, column]
        zscores.append((stats[column] - pool.mean()) / pool.std())
    stats["total_value"] = pd.concat(zscores, axis=1).mean(axis=1, skipna=False)
    stats.loc[~qualified, "total_value"] = pd.NA
    return stats


# --- Teams -------------------------------------------------------------------------


def load_teams() -> pd.DataFrame:
    """
    Load all NBA teams from nba_api and return a dataframe with team_id, team_name,
    abbreviation, nickname, and city.
    """
    teams_df = pd.DataFrame(teams.get_teams())
    return teams_df.rename(columns={
        "id": "team_id",
        "full_name": "team_name"
    })[["team_id", "team_name", "abbreviation", "nickname", "city"]]


def add_team_records(teams_df: pd.DataFrame, records_raw: dict) -> pd.DataFrame:
    """Add `wins` and `losses` columns from the raw nba_api team stats response."""
    records = result_set_frame(records_raw)[["TEAM_ID", "W", "L"]].rename(
        columns={"TEAM_ID": "team_id", "W": "wins", "L": "losses"}
    )
    return teams_df.merge(records, how="left", on="team_id")


# --- Run ---------------------------------------------------------------------------


def build(season: str = SEASON) -> dict:
    """Extract (cached) first, then transform. Every table, in a dict."""
    # Extract: the only lines that can reach the network.
    rosters_raw = rosters_step(season)
    advanced_raw = player_advanced_step(season)
    bbref_html = bbref_advanced_step(season)
    records_raw = team_records_step(season)

    # Transform: no network from here on.
    players_df = map_teams_players(load_players(load_nicknames()), rosters_raw)
    stats_df = add_total_value(map_stats_players(players_df, advanced_raw, bbref_html))
    # The stats are a season-to-date snapshot from today's cache files; record the
    # date so analysis can show which day the value numbers are as of.
    stats_df["stats_as_of"] = today()
    teams_df = add_team_records(load_teams(), records_raw)
    return {"players": players_df, "player_stats": stats_df, "teams": teams_df}


if __name__ == "__main__":
    tables = build()
    write_tables(tables)

    # Players who have played but didn't match a Basketball-Reference name: these
    # need a manual fix (accents, nicknames, suffixes).
    stats = tables["player_stats"]
    unmatched = stats[(stats["minutes"] > 0) & stats["per"].isna()]
    players_df = tables["players"]
    print(f"\n{len(unmatched)} players with minutes but no Basketball-Reference match:")
    print(players_df[players_df["player_id"].isin(unmatched["player_id"])]["full_name"]
          .head(25).to_string(index=False))
