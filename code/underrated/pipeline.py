"""
pipeline.py — extract steps: call each source once and cache what it says.

Each step checks for its cache file first. If the file is there, it is read and
no API is called; if not, the step calls one function in apicalls.py, saves the
raw response, and returns it. Turning responses into DataFrames is the job of the
transform modules (e.g. teams_players.py), which never touch the network.

Current-season stats change daily, so their cache files carry today's date:
re-running on the same day is free, and the next day fetches a fresh snapshot.

    nba_api           ─rosters_step─────────▶ raw JSON ─▶ players.team_id
    nba_api           ─player_advanced_step─▶ raw JSON ─▶ gp, mpg, net_rating
    nba_api           ─team_records_step────▶ raw JSON ─▶ wins, losses
    Basketball-Ref    ─bbref_advanced_step──▶ raw HTML ─▶ per, ws, vorp

Still to come:
    schedule_step(season), threads_step(game_date), comments_step(post_id)
"""

import json
import os
from datetime import date

from . import apicalls
from .settings import cache_path, season_end_year

# --- Caching helpers ---------------------------------------------------------------


def cached_json(cache_file: str, fetch) -> dict:
    """Read `cache_file` if it exists; otherwise call `fetch()`, save, and return."""
    if os.path.exists(cache_file):
        with open(cache_file, encoding="utf-8") as fh:
            return json.load(fh)
    data = fetch()
    with open(cache_file, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    return data


def cached_text(cache_file: str, fetch) -> str:
    """Same as cached_json, for raw text such as an HTML page."""
    if os.path.exists(cache_file):
        with open(cache_file, encoding="utf-8") as fh:
            return fh.read()
    text = fetch()
    with open(cache_file, "w", encoding="utf-8") as fh:
        fh.write(text)
    return text


def today() -> str:
    return date.today().isoformat()


# --- Extract steps -----------------------------------------------------------------


def rosters_step(season: str) -> dict:
    """Every current player's team (nba_api commonallplayers), cached daily."""
    return cached_json(
        cache_path("nba", f"commonallplayers_{season}_{today()}.json"),
        lambda: apicalls.nba_all_players(season),
    )


def player_advanced_step(season: str) -> dict:
    """Player advanced stats incl. net rating (nba_api), cached daily."""
    return cached_json(
        cache_path("nba", f"player_advanced_{season}_{today()}.json"),
        lambda: apicalls.nba_player_advanced(season),
    )


def team_records_step(season: str) -> dict:
    """Team wins and losses (nba_api leaguedashteamstats), cached daily."""
    return cached_json(
        cache_path("nba", f"team_stats_{season}_{today()}.json"),
        lambda: apicalls.nba_team_stats(season),
    )


def bbref_advanced_step(season: str) -> str:
    """The Basketball-Reference advanced page (PER, WS, VORP), cached daily."""
    year = season_end_year(season)
    return cached_text(
        cache_path("bbref", f"advanced_{year}_{today()}.html"),
        lambda: apicalls.bbref_advanced_html(year),
    )
