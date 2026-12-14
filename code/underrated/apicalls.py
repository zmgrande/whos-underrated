"""
apicalls.py — one function per external endpoint.

Every function does the same four things:

    1. build the request from a base URL / endpoint class and settings.py
    2. send it (with headers / params / a polite delay)
    3. fail right here on an HTTP error, not three steps later
    4. return the raw response (JSON as a dict, or HTML text for scraping)

No loops, no DataFrames, no caching: those belong to pipeline.py. The one
exception is arctic_get's retry loop: Arctic Shift answers "slow down" instead of
data and says how long to wait, so retrying is part of making that one request.
"""

import time

import requests
from nba_api.stats.endpoints import (
    commonallplayers,
    leaguedashplayerstats,
    leaguedashteamstats,
    leaguegamelog,
)

from .settings import (  # noqa: F401  (portal names are used once those are written)
    ARCTIC_BASE_URL,
    ARCTIC_DELAY_SECONDS,
    ARCTIC_MAX_RETRIES,
    ARCTIC_PAGE_SIZE,
    ARCTIC_POST_FIELDS,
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


def nba_game_log(season: str) -> dict:
    """leaguegamelog: every game played so far, one row per team per game, with
    GAME_ID, GAME_DATE (US Eastern), TEAM_ID, MATCHUP ("PHI vs. DEN" / "DEN @ PHI")
    and PTS."""
    time.sleep(NBA_API_DELAY_SECONDS)
    endpoint = leaguegamelog.LeagueGameLog(season=season, timeout=NBA_API_TIMEOUT)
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


# Every response is {"data": [...]}. When over its rate budget the API returns
# HTTP 422 {"error": "Timeout. Maybe slow down a bit"} (sometimes 429), with an
# X-RateLimit-Reset header giving the seconds until the budget resets.


def arctic_get(path: str, params: dict) -> dict:
    """GET an Arctic Shift endpoint, waiting out rate limits, and return the JSON."""
    url = ARCTIC_BASE_URL + path
    for _ in range(ARCTIC_MAX_RETRIES):
        time.sleep(ARCTIC_DELAY_SECONDS)
        response = requests.get(
            url, params=params, headers={"User-Agent": USER_AGENT}, timeout=120
        )
        rate_limited = response.status_code == 429 or (
            response.status_code == 422 and "Timeout" in response.text
        )
        if not rate_limited:
            break
        wait = float(response.headers.get("X-RateLimit-Reset", 60)) + 1
        print(f"    Arctic Shift says slow down; waiting {wait:.0f}s")
        time.sleep(wait)
    response.raise_for_status()
    data = response.json()
    # An {"error": ...} body must raise, never return: pipeline.py would cache it
    # as if it were that night's data, and it would never be fetched again.
    if "error" in data or "data" not in data:
        raise requests.HTTPError(f"Arctic Shift error: {data.get('error', data)}")
    return data


def arctic_posts_page(subreddit: str, after: int, before: int) -> dict:
    """GET /api/posts/search — up to 100 posts in a subreddit, oldest first, created
    after/before two epoch-second times. Only the fields we need (no author)."""
    return arctic_get("/api/posts/search", {
        "subreddit": subreddit,
        "after": after,
        "before": before,
        "sort": "asc",
        "limit": ARCTIC_PAGE_SIZE,
        "fields": ARCTIC_POST_FIELDS,
    })


def arctic_comment_tree(post_id: str) -> dict:
    """GET /api/comments/tree — every comment in one thread, nested like Reddit's
    own JSON. limit=9999 returns the whole tree with no "more" stubs."""
    return arctic_get("/api/comments/tree", {"link_id": f"t3_{post_id}", "limit": 9999})


# --- Course portal (evaluation baseline) -------------------------------------------


def azure_sentiment(text: str) -> dict:
    """POST /api/azure/sentiment with form data; X-API-KEY header."""
    raise NotImplementedError


def ask_llm(messages: list) -> str:
    """POST /api/azure/foundry/chat/completions; returns the reply text."""
    raise NotImplementedError
