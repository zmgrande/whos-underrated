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

    nba_api           ─game_log_step────────▶ raw JSON ─▶ games (date, teams, score)
    Arctic Shift      ─posts_step(date)─────▶ raw JSON ─▶ that night's r/nba posts
    Arctic Shift      ─tree_step(post_id)───▶ raw JSON ─▶ one thread's comments
    NER model (local) ─ner_step(post_id)────▶ Parquet  ─▶ people named in comments
    ABSA model (local)─sentiment_step(id)───▶ Parquet  ─▶ distribution per mention

Reddit data is only cached once it is mature: Arctic Shift shows score and
num_comments as 0/1 until it refreshes a post ~36h later, and a cached immature
response would stay wrong forever. A past night's posts and comments don't change
after that, so their cache files carry no date.
"""

import json
import os
import time
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from . import apicalls, models
from .settings import (
    ARCTIC_PAGE_SIZE,
    MATURITY_HOURS,
    NER_LABEL,
    NER_MODEL_REVISION,
    SENTIMENT_LABEL,
    SENTIMENT_MODEL_REVISION,
    THREAD_WINDOW_HOURS,
    THREAD_WINDOW_START_HOUR_UTC,
    cache_path,
    season_end_year,
)

# --- Caching helpers ---------------------------------------------------------------


def write_atomic(cache_file: str, write) -> None:
    """Call write(path) on a temporary file, then rename it to `cache_file`.

    A rename is all-or-nothing, so stopping the run (Ctrl+C, closed laptop)
    mid-write leaves either no cache file or a complete one, never a half-written
    file that would be "cached" forever. Leftover .tmp files are just overwritten.
    """
    tmp_file = cache_file + ".tmp"
    write(tmp_file)
    os.replace(tmp_file, cache_file)


def write_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh)


def write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def cached_json(cache_file: str, fetch) -> dict:
    """Read `cache_file` if it exists; otherwise call `fetch()`, save, and return.
    If fetch() raises, nothing is saved, so the next run tries again."""
    if os.path.exists(cache_file):
        with open(cache_file, encoding="utf-8") as fh:
            return json.load(fh)
    data = fetch()
    write_atomic(cache_file, lambda path: write_json(path, data))
    return data


def cached_text(cache_file: str, fetch) -> str:
    """Same as cached_json, for raw text such as an HTML page."""
    if os.path.exists(cache_file):
        with open(cache_file, encoding="utf-8") as fh:
            return fh.read()
    text = fetch()
    write_atomic(cache_file, lambda path: write_text(path, text))
    return text


def cached_parquet(cache_file: str, compute) -> pd.DataFrame:
    """Same as cached_json, for a DataFrame of model output."""
    if os.path.exists(cache_file):
        return pd.read_parquet(cache_file)
    df = compute()
    write_atomic(cache_file, lambda path: df.to_parquet(path, index=False))
    return df


def today() -> str:
    return date.today().isoformat()


def thread_window(game_date: str) -> tuple[int, int]:
    """(after, before) in epoch seconds for one ET game date's post-game threads.

    Arctic Shift works in UTC, but games are dated in US Eastern time: a 7pm ET
    tip-off is midnight UTC the next day. So '2026-12-02' -> Dec 2 16:00 UTC to
    Dec 3 16:00 UTC (noon ET to noon ET), which catches afternoon games, late West
    Coast finishes, and threads posted the next morning.
    """
    day = datetime.fromisoformat(game_date).replace(tzinfo=timezone.utc)
    start = day + timedelta(hours=THREAD_WINDOW_START_HOUR_UTC)
    end = start + timedelta(hours=THREAD_WINDOW_HOURS)
    return int(start.timestamp()), int(end.timestamp())


def is_mature(window_end: int, now: float | None = None) -> bool:
    """True once every thread in a window has had MATURITY_HOURS to settle."""
    now = time.time() if now is None else now
    return now >= window_end + MATURITY_HOURS * 3600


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


def game_log_step(season: str) -> dict:
    """Every game played so far (nba_api leaguegamelog), cached daily."""
    return cached_json(
        cache_path("nba", f"game_log_{season}_{today()}.json"),
        lambda: apicalls.nba_game_log(season),
    )


def posts_step(game_date: str) -> dict | None:
    """Every r/nba post in one game date's window, as {"data": [...]}, or None if
    the window isn't mature yet.

    A window holds a few hundred posts and a page is ARCTIC_PAGE_SIZE, so this pages through
    oldest-first, starting each page after the last post's created_utc. A post
    that lands on a page boundary can come back twice; the transform drops repeats.
    """
    after, before = thread_window(game_date)
    if not is_mature(before):
        return None

    def fetch() -> dict:
        rows, cursor = [], after
        while True:
            page = apicalls.arctic_posts_page("nba", cursor, before)["data"]
            rows += page
            if len(page) < ARCTIC_PAGE_SIZE:
                return {"data": rows}
            cursor = page[-1]["created_utc"]

    return cached_json(cache_path("arctic", f"posts_{game_date}.json"), fetch)


def tree_step(post_id: str) -> dict:
    """One thread's full comment tree (Arctic Shift). Only call this for threads
    from a mature window (posts_step returns None otherwise)."""
    return cached_json(
        cache_path("arctic", f"tree_{post_id}.json"),
        lambda: apicalls.arctic_comment_tree(post_id),
    )


NER_COLUMNS = ["comment_id", "label", "start", "end", "confidence"]


def ner_step(post_id: str, comments: pd.DataFrame) -> pd.DataFrame:
    """Named entities in one thread's comments, one row per entity, cached per
    thread as cache/ner/<post_id>_ner_<revision>.parquet.

    Running the model is the slow part, so it happens once per thread; changing
    aliases or nicknames later only re-runs the cheap matching. The file name
    carries the model revision, so a different model version never reuses it.
    `comments` must hold that thread's comment_id and body columns.
    """
    def compute() -> pd.DataFrame:
        texts = comments[comments["body"].str.strip() != ""]
        tagged = models.tag_entities(list(texts["body"])) if len(texts) else []
        rows = [
            {"comment_id": comment_id, **entity}
            for comment_id, entities in zip(texts["comment_id"], tagged)
            for entity in entities
        ]
        return pd.DataFrame(rows, columns=NER_COLUMNS)

    file_name = f"{post_id}_{NER_LABEL}_{NER_MODEL_REVISION[:7]}.parquet"
    return cached_parquet(cache_path("ner", file_name), compute)


SENTIMENT_KEY = ["comment_id", "player_id", "matched_text"]
SENTIMENT_COLUMNS = SENTIMENT_KEY + ["p_neg", "p_neu", "p_pos"]


def sentiment_step(post_id: str, pairs: pd.DataFrame) -> pd.DataFrame:
    """The sentiment model's distribution for each (comment, player) pair in one
    thread, cached as cache/sentiment/<post_id>_absa_<revision>.parquet.

    `pairs` needs comment_id, player_id, matched_text, and text (the comment,
    cut to the part around the mention). Unlike ner_step the cache grows: pairs
    already in the file are read back, only new ones are scored and appended.
    So adding nicknames later (which adds mentions) only scores the new pairs.
    """
    file_name = f"{post_id}_{SENTIMENT_LABEL}_{SENTIMENT_MODEL_REVISION[:7]}.parquet"
    cache_file = cache_path("sentiment", file_name)
    cached = (pd.read_parquet(cache_file) if os.path.exists(cache_file)
              else pd.DataFrame(columns=SENTIMENT_COLUMNS))

    known = set(cached[SENTIMENT_KEY].itertuples(index=False, name=None))
    is_new = [key not in known
              for key in pairs[SENTIMENT_KEY].itertuples(index=False, name=None)]
    new = pairs[is_new]
    if len(new):
        scored = models.score_aspects(list(new["text"]), list(new["matched_text"]))
        new_rows = pd.concat([new[SENTIMENT_KEY].reset_index(drop=True),
                              pd.DataFrame(scored)], axis=1)
        cached = pd.concat([cached, new_rows], ignore_index=True) if len(cached) \
            else new_rows
        cached = cached[SENTIMENT_COLUMNS]
        write_atomic(cache_file, lambda path: cached.to_parquet(path, index=False))

    merged = pairs[SENTIMENT_KEY].merge(cached, on=SENTIMENT_KEY, how="left")
    return merged[SENTIMENT_COLUMNS]
