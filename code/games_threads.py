"""
games_threads.py

Builds the game, thread and comment tables for a range of game dates:

(1) games
    - game_id, game_date (US Eastern, as nba_api dates games)
    - home_team_id, away_team_id, home_pts, away_pts

(2) threads — the one post-game thread kept per game
    - game_id, post_id, title, num_comments, post_score, created_utc
    - score_matches: the title's final score agrees with nba_api's

(3) comments — every comment in each kept thread (no usernames)
    - comment_id, post_id, parent_id, depth, body, score, created_utc

top_comments() then trims comments to the COMMENTS_PER_GAME that name a player,
ranked by abs(score). mentions.py calls it after finding who each comment names.

Like teams_players.py, every function is a transform except build(), the only
place that calls the cached extract steps in underrated/pipeline.py.

    python code/games_threads.py                 # whole season so far (backfill)
    python code/games_threads.py --start 2026-12-02 --end 2026-12-03

The whole-season run takes hours the first time (Arctic Shift allows about 2
requests a minute). Stop it whenever you like and run it again: every night
and thread already fetched is read from cache/ instead of being fetched again.
"""

import argparse
import re

import pandas as pd
import requests

from teams_players import result_set_frame
from underrated.pipeline import game_log_step, posts_step, tree_step
from underrated.settings import (
    COMMENTS_PER_GAME,
    MATURITY_HOURS,
    SEASON,
    TEAM_ALIASES_FILE,
    output_path,
)

PGT_FLAIR = "Post Game Thread"
THREAD_COLUMNS = ["game_id", "post_id", "title", "num_comments", "post_score",
                  "created_utc", "score_matches"]
COMMENT_COLUMNS = ["comment_id", "post_id", "parent_id", "depth", "body", "score",
                   "created_utc"]


# --- Games -------------------------------------------------------------------------


def games_table(game_log_raw: dict) -> pd.DataFrame:
    """One row per game from the raw nba_api game log, which has one row per team.

    MATCHUP says who was home: "PHI vs. DEN" is PHI at home, "DEN @ PHI" is DEN away.
    """
    log = result_set_frame(game_log_raw)[
        ["GAME_ID", "GAME_DATE", "TEAM_ID", "MATCHUP", "PTS"]
    ]
    home = log[log["MATCHUP"].str.contains(" vs. ", regex=False)]
    away = log[log["MATCHUP"].str.contains(" @ ", regex=False)]
    games = home.merge(away[["GAME_ID", "TEAM_ID", "PTS"]], on="GAME_ID",
                       suffixes=("_home", "_away"))
    return games.rename(columns={
        "GAME_ID": "game_id", "GAME_DATE": "game_date",
        "TEAM_ID_home": "home_team_id", "TEAM_ID_away": "away_team_id",
        "PTS_home": "home_pts", "PTS_away": "away_pts",
    })[["game_id", "game_date", "home_team_id", "away_team_id", "home_pts",
        "away_pts"]].reset_index(drop=True)


# --- Threads -----------------------------------------------------------------------


def load_team_aliases(path: str = TEAM_ALIASES_FILE) -> dict:
    """{alias: team_id}, e.g. {"Philadelphia 76ers": 1610612755, "Sixers": ...}."""
    aliases = pd.read_csv(path)
    return dict(zip(aliases["alias"], aliases["team_id"]))


def team_pattern(alias_to_team: dict) -> re.Pattern:
    """One regex matching any alias as whole words, longest first, so that
    "Los Angeles Lakers" wins over "Lakers". Case-sensitive: titles capitalize team
    names, and that keeps words like "heat" or "magic" from matching."""
    names = sorted(alias_to_team, key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(re.escape(name) for name in names) + r")\b")


def find_teams(title: str, pattern: re.Pattern, alias_to_team: dict) -> list:
    """Team IDs in the order they appear in a title, without repeats.

        "The Hospital Philadelphia 76ers (18-5) outwork the Denver Nuggets ..."
        -> [1610612755, 1610612743]
    """
    found = []
    for match in pattern.finditer(title):
        team_id = alias_to_team[match.group(1)]
        if team_id not in found:
            found.append(team_id)
    return found


def parse_score(title: str) -> tuple | None:
    """The final score in a title as (low, high), or None.

    Records in parentheses look like scores too ("(18-5)"), so they're removed
    first: "... 76ers (18-5) ... Nuggets (11-9), 119-103 ..." -> (103, 119).
    """
    no_records = re.sub(r"\([^)]*\)", "", title)
    match = re.search(r"\b(\d{2,3})\s*-\s*(\d{2,3})\b", no_records)
    if match is None:
        return None
    return tuple(sorted(int(points) for points in match.groups()))


def team_pair_key(team_ids) -> str | None:
    """Both teams as one order-free key ("1610612743_1610612755"), for joining."""
    if len(team_ids) < 2:
        return None
    return "_".join(str(team_id) for team_id in sorted(team_ids[:2]))


def match_threads(posts_raw: dict, day_games: pd.DataFrame,
                  alias_to_team: dict) -> pd.DataFrame:
    """Every post-game thread in one night's posts, with the game it's about.

    A team plays at most once a day, so the two teams named in a title identify
    the game. game_id is missing when a title names fewer than two teams or a
    pairing that didn't play that night (e.g. a mistaken or joke thread).
    """
    posts = pd.DataFrame(posts_raw["data"])
    if posts.empty:
        return pd.DataFrame(columns=THREAD_COLUMNS)
    posts = posts.drop_duplicates(subset="id")
    posts = posts[posts["link_flair_text"] == PGT_FLAIR].copy()

    pattern = team_pattern(alias_to_team)
    posts["pair"] = posts["title"].apply(
        lambda title: team_pair_key(find_teams(title, pattern, alias_to_team))
    )
    posts["title_score"] = posts["title"].apply(parse_score)

    games = day_games.copy()
    games["pair"] = games.apply(
        lambda g: team_pair_key([g["home_team_id"], g["away_team_id"]]), axis=1
    )
    games["final_score"] = games.apply(
        lambda g: tuple(sorted([g["home_pts"], g["away_pts"]])), axis=1
    )
    threads = posts.merge(games[["pair", "game_id", "final_score"]], how="left",
                          on="pair")
    threads["score_matches"] = threads["title_score"] == threads["final_score"]
    threads = threads.rename(columns={"id": "post_id", "score": "post_score"})
    return threads[THREAD_COLUMNS]


def pick_threads(threads: pd.DataFrame) -> pd.DataFrame:
    """Keep one thread per game.

    Users race to post, so a game often has several threads: the losers are
    removed and keep num_comments == 0. Of the rest, prefer a title whose score
    agrees with nba_api, then the thread with the most comments.
    """
    kept = threads[threads["game_id"].notna() & (threads["num_comments"] > 0)]
    kept = kept.sort_values(["score_matches", "num_comments"], ascending=False)
    return kept.drop_duplicates(subset="game_id").reset_index(drop=True)


# --- Comments ----------------------------------------------------------------------


def flatten_tree(tree_raw: dict, post_id: str) -> pd.DataFrame:
    """Every comment in a nested comment tree as one flat row each.

    Each node is {"kind": "t1", "data": {...}}, and its replies sit in
    data["replies"]["data"]["children"] (replies is "" when there are none).
    Deleted/removed comments are skipped but their replies are kept. The author
    field is deliberately left out.
    """
    rows = []

    def walk(nodes: list) -> None:
        for node in nodes:
            if node.get("kind") != "t1":        # e.g. a "more" stub
                continue
            comment = node["data"]
            if comment.get("body") not in ("[deleted]", "[removed]"):
                rows.append({
                    "comment_id": comment["id"],
                    "post_id": post_id,
                    "parent_id": comment["parent_id"],
                    "depth": comment.get("depth"),
                    "body": comment["body"],
                    "score": comment["score"],
                    "created_utc": comment["created_utc"],
                })
            replies = comment.get("replies")
            if isinstance(replies, dict):
                walk(replies["data"]["children"])

    walk(tree_raw["data"])
    return pd.DataFrame(rows, columns=COMMENT_COLUMNS)


def top_comments(comments: pd.DataFrame, mentioned_ids,
                 n: int = COMMENTS_PER_GAME) -> pd.DataFrame:
    """The n comments per thread that name a player, ranked by abs(score).

    Ranking by abs(score) keeps strongly downvoted takes as well as upvoted ones,
    so the sample isn't tilted toward whatever the thread agreed with.
    `mentioned_ids` is any collection of comment_ids that mention a player.
    """
    named = comments[comments["comment_id"].isin(set(mentioned_ids))].copy()
    named["abs_score"] = named["score"].abs()
    named = named.sort_values("abs_score", ascending=False)
    return named.groupby("post_id").head(n).drop(columns="abs_score")


# --- Run ---------------------------------------------------------------------------


FETCH_ERRORS = (requests.RequestException, ValueError)   # network, bad JSON


def fetch_night(game_date: str, day_games: pd.DataFrame,
                alias_to_team: dict) -> tuple | None:
    """One night's kept threads and their comments, or None if not mature yet.

    Returns (threads, comments, failed_post_ids). A thread whose comments fail
    to download is left out of `threads` and listed in failed_post_ids; the
    posts request failing raises, since then nothing about the night is known.
    """
    posts_raw = posts_step(game_date)
    if posts_raw is None:
        return None

    candidates = match_threads(posts_raw, day_games, alias_to_team)
    picked = pick_threads(candidates)
    print(f"{game_date}: {len(day_games)} games, {len(candidates)} post-game "
          f"threads, {len(picked)} kept")
    unmatched = candidates[candidates["game_id"].isna()
                           & (candidates["num_comments"] > 0)]
    for title in unmatched["title"]:
        print(f"    unmatched thread: {title[:90]}")
    for game_id in set(day_games["game_id"]) - set(picked["game_id"]):
        print(f"    no thread for game {game_id}")

    comment_frames, failed = [], []
    for post_id in picked["post_id"]:
        try:
            comment_frames.append(flatten_tree(tree_step(post_id), post_id))
        except FETCH_ERRORS as error:
            print(f"    thread {post_id} FAILED ({error})")
            failed.append(post_id)
    comments = (pd.concat(comment_frames, ignore_index=True) if comment_frames
                else pd.DataFrame(columns=COMMENT_COLUMNS))
    return picked[~picked["post_id"].isin(failed)], comments, failed


def build(start: str | None = None, end: str | None = None,
          season: str = SEASON) -> dict:
    """Games for the season, plus threads and comments for start..end (ET dates).

    By default start..end is opening night through the last night with games,
    so the tables always hold every night fetched so far. That costs nothing
    extra: a night already in cache/arctic/ is read from disk, not re-fetched.

    Safe to stop and restart at any point:
      - a night's posts and each thread's comments are saved the moment they
        arrive, so a restart skips straight past them;
      - a night or thread that fails (Arctic Shift down, out of retries) is
        reported and skipped; nothing is saved for it, so the next run retries;
      - nights under MATURITY_HOURS old are skipped until their scores settle;
      - Ctrl+C stops the fetching but still returns the nights finished so far.
    """
    games = games_table(game_log_step(season))
    alias_to_team = load_team_aliases()
    start = start or games["game_date"].min()
    end = end or games["game_date"].max()
    game_dates = set(games["game_date"])
    dates = [d for d in pd.date_range(start, end).strftime("%Y-%m-%d")
             if d in game_dates]
    print(f"{len(dates)} nights with games from {start} to {end}")

    thread_tables, comment_tables, retry_later, not_mature = [], [], [], []
    try:
        for number, game_date in enumerate(dates, start=1):
            print(f"[{number}/{len(dates)}] ", end="")
            try:
                night = fetch_night(game_date, games[games["game_date"] == game_date],
                                    alias_to_team)
            except FETCH_ERRORS as error:
                print(f"{game_date}: FAILED ({error})")
                retry_later.append(game_date)
                continue
            if night is None:
                print(f"{game_date}: not mature yet")
                not_mature.append(game_date)
                continue
            threads, comments, failed = night
            thread_tables.append(threads)
            comment_tables.append(comments)
            if failed:
                retry_later.append(game_date)
    except KeyboardInterrupt:
        # Everything fetched so far is already cached; keep it in the tables too.
        print("\nStopped. Keeping the nights finished so far; run again to "
              "continue where this left off.")

    if not_mature:
        print(f"Not mature yet (under {MATURITY_HOURS}h old): {', '.join(not_mature)}")
    if retry_later:
        print(f"FAILED, run again to retry: {', '.join(retry_later)}")
    threads = (pd.concat(thread_tables, ignore_index=True) if thread_tables
               else pd.DataFrame(columns=THREAD_COLUMNS))
    comments = (pd.concat(comment_tables, ignore_index=True) if comment_tables
                else pd.DataFrame(columns=COMMENT_COLUMNS))
    return {"games": games, "threads": threads, "comments": comments}

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Fetch games, threads, comments")
    parser.add_argument("--start", help="first game date (ET); default: opening night")
    parser.add_argument("--end", help="last game date (ET); default: latest night")
    args = parser.parse_args()

    tables = build(args.start, args.end)
    for name, df in tables.items():
        df.to_parquet(output_path(name), index=False)
        print(f"{name}: {len(df)} rows -> {output_path(name)}")

    threads = tables["threads"]
    counts = tables["comments"].groupby("post_id").size()
    threads = threads.assign(comments_in_tree=threads["post_id"].map(counts))
    print("\nComments fetched vs. the post's num_comments:")
    print(threads[["title", "num_comments", "comments_in_tree"]]
          .assign(title=threads["title"].str[18:70]).to_string(index=False))
