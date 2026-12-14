"""Unit tests for games_threads.py, the thread window, and total_value.

Every test uses small hand-made responses shaped like the real ones (nba_api
game log, Arctic Shift posts and comment trees), so nothing touches the network.
"""

from datetime import datetime, timezone

import pandas as pd

from games_threads import (
    find_teams,
    flatten_tree,
    games_table,
    load_team_aliases,
    match_threads,
    parse_score,
    pick_threads,
    team_pattern,
    top_comments,
)
from teams_players import add_total_value
from underrated.pipeline import is_mature, thread_window

PHI, DEN, LAL, LAC = 1610612755, 1610612743, 1610612747, 1610612746


def utc(year, month, day, hour):
    return int(datetime(year, month, day, hour, tzinfo=timezone.utc).timestamp())


# --- Thread window -----------------------------------------------------------------


def test_thread_window_spans_noon_et_to_noon_et():
    assert thread_window("2026-12-02") == (utc(2026, 12, 2, 16), utc(2026, 12, 3, 16))


def test_is_mature_waits_36_hours_after_the_window():
    _, end = thread_window("2026-12-02")
    assert not is_mature(end, now=end + 35 * 3600)
    assert is_mature(end, now=end + 36 * 3600)


# --- Games -------------------------------------------------------------------------


def test_games_table_pairs_home_and_away():
    raw = {"resultSets": [{
        "headers": ["GAME_ID", "GAME_DATE", "TEAM_ID", "MATCHUP", "PTS"],
        "rowSet": [
            ["001", "2026-12-02", DEN, "DEN @ PHI", 103],
            ["001", "2026-12-02", PHI, "PHI vs. DEN", 119],
        ],
    }]}
    game = games_table(raw).iloc[0]
    assert (game["home_team_id"], game["away_team_id"]) == (PHI, DEN)
    assert (game["home_pts"], game["away_pts"]) == (119, 103)


# --- Threads -----------------------------------------------------------------------


def test_find_teams_handles_extra_words_and_la_teams():
    aliases = load_team_aliases()
    pattern = team_pattern(aliases)
    title = ("[Post Game Thread] The Hospital Philadelphia 76ers (18-5) thoroughly "
             "outwork the Denver Nuggets (11-9), 119-103")
    assert find_teams(title, pattern, aliases) == [PHI, DEN]
    title = "The LA Clippers (5-16) fall to the Los Angeles Lakers (17-5)"
    assert find_teams(title, pattern, aliases) == [LAC, LAL]


def test_parse_score_ignores_records():
    assert parse_score("The 76ers (18-5) beat the Nuggets (11-9), 119-103.") == (103, 119)
    assert parse_score("The 76ers (18-5) beat the Nuggets (11-9)") is None


def test_match_and_pick_threads():
    day_games = pd.DataFrame({
        "game_id": ["001"], "game_date": ["2026-12-02"], "home_team_id": [PHI],
        "away_team_id": [DEN], "home_pts": [119], "away_pts": [103],
    })

    def post(post_id, title, num_comments, flair="Post Game Thread"):
        return {"id": post_id, "title": title, "link_flair_text": flair,
                "num_comments": num_comments, "score": 10, "created_utc": 1}

    posts_raw = {"data": [
        post("a", "The Philadelphia 76ers (18-5) defeat the Denver Nuggets, 119-103", 0),
        post("b", "The Philadelphia 76ers (18-5) defeat the Denver Nuggets, 119-103", 483),
        post("b", "The Philadelphia 76ers (18-5) defeat the Denver Nuggets, 119-103", 483),
        post("c", "The Philadelphia 76ers defeat the Denver Nuggets, 119-100", 900),
        post("d", "The Lakers defeat the Clippers, 110-100", 50),
        post("e", "Philadelphia 76ers vs Denver Nuggets", 999, flair="Game Thread"),
    ]}
    candidates = match_threads(posts_raw, day_games, load_team_aliases())
    assert sorted(candidates["post_id"]) == ["a", "b", "c", "d"]   # repeat + flair gone
    assert pd.isna(candidates.set_index("post_id").loc["d", "game_id"])  # didn't play

    picked = pick_threads(candidates)
    # "a" was removed (0 comments); "c" has more comments but the wrong score.
    assert list(picked["post_id"]) == ["b"]


# --- Comments ----------------------------------------------------------------------


def comment(comment_id, body, score, replies=""):
    return {"kind": "t1", "data": {
        "id": comment_id, "parent_id": "t3_p", "depth": 0, "body": body,
        "score": score, "created_utc": 1, "author": "someone", "replies": replies,
    }}


def test_flatten_tree_walks_replies_and_drops_deleted_and_authors():
    reply = comment("r1", "agreed", 5)
    tree = {"data": [
        comment("c1", "Embiid was great", 100,
                replies={"kind": "Listing", "data": {"children": [reply]}}),
        comment("c2", "[deleted]", 3,
                replies={"kind": "Listing", "data": {"children": [comment("r2", "lol", 1)]}}),
        {"kind": "more", "data": {"children": ["x", "y"]}},
    ]}
    comments = flatten_tree(tree, "p")
    assert sorted(comments["comment_id"]) == ["c1", "r1", "r2"]
    assert "author" not in comments.columns


def test_top_comments_ranks_by_abs_score_per_post():
    comments = pd.DataFrame({
        "comment_id": ["a", "b", "c", "d", "e"],
        "post_id": ["p1", "p1", "p1", "p1", "p2"],
        "score": [10, -50, 30, 999, 1],
    })
    # "d" names no player, so it's left out despite its score.
    top = top_comments(comments, mentioned_ids=["a", "b", "c", "e"], n=2)
    assert list(top[top["post_id"] == "p1"]["comment_id"]) == ["b", "c"]
    assert list(top[top["post_id"] == "p2"]["comment_id"]) == ["e"]


# --- total_value -------------------------------------------------------------------


def test_total_value_is_mean_zscore_and_skips_low_minutes():
    stats = pd.DataFrame({
        "player_id": [1, 2, 3, 4],
        "minutes": [500, 500, 500, 10],
        "per": [10.0, 15.0, 20.0, 60.0],
        "ws": [-0.5, 1.0, 2.5, 0.1],
        "vorp": [-0.4, 0.3, 1.0, 0.0],
        "net_rating": [-6.0, 0.0, 6.0, 40.0],
    })
    result = add_total_value(stats, min_minutes=200).set_index("player_id")
    # Each stat is evenly spaced, so the z-scores are -1, 0, +1 for every stat.
    # (net_rating is in the frame but not averaged; player 4's 40 is ignored.)
    assert result.loc[1, "total_value"] == -1.0      # two negatives stay negative
    assert result.loc[2, "total_value"] == 0.0
    assert result.loc[3, "total_value"] == 1.0
    assert pd.isna(result.loc[4, "total_value"])     # below the minutes cutoff


def test_net_rating_is_not_part_of_total_value():
    stats = pd.DataFrame({
        "player_id": [1, 2, 3], "minutes": [500, 500, 500],
        "per": [15.0, 15.0, 15.1], "ws": [1.0, 1.0, 1.1], "vorp": [0.5, 0.5, 0.6],
        "net_rating": [-10.0, 0.0, 10.0],
    })
    result = add_total_value(stats, min_minutes=200).set_index("player_id")
    # Players 1 and 2 differ only in net rating, which is kept as data but is
    # mostly a team stat, so it doesn't move total_value.
    assert result.loc[1, "total_value"] == result.loc[2, "total_value"]
    assert result.loc[2, "net_rating"] == 0.0
