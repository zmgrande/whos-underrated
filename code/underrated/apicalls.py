"""
apicalls.py — one function per external endpoint.

Every function does the same four things:

    1. build the request from a base URL / endpoint class and settings.py
    2. send it (with headers / params / a polite delay)
    3. fail right here on an HTTP error, not three steps later
    4. return the raw response (JSON as a dict, or HTML text for scraping)

No loops, no DataFrames, no caching: those belong to pipeline.py.
"""

import time

import requests
from nba_api.stats.endpoints import (
    commonallplayers,
    leaguedashplayerstats,
    leaguedashteamstats,
)

from .settings import (  # noqa: F401  (portal names are used once those are written)
    BBREF_ADVANCED_URL,
    LLM_MODEL,
    LLM_REASONING_EFFORT,
    NBA_API_DELAY_SECONDS,
    NBA_API_TIMEOUT,
    PORTAL_BASE_URL,
    USER_AGENT,
    get_api_key,
)

# --- nba_api (stats.nba.com) -------------------------------------------------------
# nba_api builds the request and raises on HTTP errors itself; get_dict() returns
# the raw JSON: {"resultSets": [{"name", "headers", "rowSet"}, ...]}.


def nba_all_players(season: str) -> dict:
    """commonallplayers: every player this season, with their current TEAM_ID."""
    time.sleep(NBA_API_DELAY_SECONDS)
    endpoint = commonallplayers.CommonAllPlayers(
        is_only_current_season=1, season=season, timeout=NBA_API_TIMEOUT
    )
    return endpoint.get_dict()


def nba_player_advanced(season: str) -> dict:
    """leaguedashplayerstats, Advanced: GP, MIN (per game), NET_RATING per player."""
    time.sleep(NBA_API_DELAY_SECONDS)
    endpoint = leaguedashplayerstats.LeagueDashPlayerStats(
        season=season,
        measure_type_detailed_defense="Advanced",
        per_mode_detailed="Totals",
        timeout=NBA_API_TIMEOUT,
    )
    return endpoint.get_dict()


def nba_team_stats(season: str) -> dict:
    """leaguedashteamstats: W and L per team."""
    time.sleep(NBA_API_DELAY_SECONDS)
    endpoint = leaguedashteamstats.LeagueDashTeamStats(
        season=season, timeout=NBA_API_TIMEOUT
    )
    return endpoint.get_dict()


# --- Basketball-Reference ----------------------------------------------------------


def bbref_advanced_html(year: int) -> str:
    """The season Advanced page as HTML text, for pandas.read_html."""
    url = BBREF_ADVANCED_URL.format(year=year)
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=30)
    response.raise_for_status()
    # The page is UTF-8, but requests can guess otherwise, which garbles accented
    # names ("Jokić") so they never match nba_api's spelling.
    response.encoding = "utf-8"
    return response.text


# --- Arctic Shift (Reddit archive) -------------------------------------------------


def search_posts(subreddit: str, title: str, after: str, before: str) -> dict:
    """GET /api/posts/search — posts in a subreddit whose title matches, in a
    UTC date window. Verify parameter names against the Arctic Shift docs."""
    raise NotImplementedError


def comment_tree(post_id: str) -> dict:
    """GET /api/comments/tree?link_id=<post_id> — every comment in one thread."""
    raise NotImplementedError


# --- Course portal (evaluation baseline) -------------------------------------------


def azure_sentiment(text: str) -> dict:
    """POST /api/azure/sentiment with form data; X-API-KEY header."""
    raise NotImplementedError


def ask_llm(messages: list) -> str:
    """POST /api/azure/foundry/chat/completions; returns the reply text."""
    raise NotImplementedError
