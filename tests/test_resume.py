"""Stopping and restarting the backfill: nothing is fetched twice, nothing broken
is ever cached, and a failed or interrupted night doesn't lose the others.

All network calls are replaced by fakes.
"""

import os

import pandas as pd
import pytest
import requests

import games_threads
from underrated import pipeline


def test_failed_fetch_saves_nothing_so_the_next_run_retries(tmp_path):
    cache_file = str(tmp_path / "posts_2026-12-02.json")

    def broken():
        raise requests.HTTPError("Arctic Shift error: Timeout")

    with pytest.raises(requests.HTTPError):
        pipeline.cached_json(cache_file, broken)
    assert not os.path.exists(cache_file)

    calls = []
    for _ in range(2):                                 # second call: from disk
        data = pipeline.cached_json(cache_file, lambda: calls.append(1) or {"data": [1]})
    assert data == {"data": [1]} and calls == [1]


def test_write_interrupted_midway_leaves_no_cache_file(tmp_path):
    cache_file = str(tmp_path / "tree_abc.json")

    def half_write(path):
        with open(path, "w") as fh:
            fh.write('{"data": [')                     # then the laptop closes
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        pipeline.write_atomic(cache_file, half_write)
    assert not os.path.exists(cache_file)


GAMES = pd.DataFrame({
    "game_id": ["g1", "g2", "g3"],
    "game_date": ["2026-12-01", "2026-12-02", "2026-12-03"],
    "home_team_id": [1, 1, 1], "away_team_id": [2, 2, 2],
    "home_pts": [100, 100, 100], "away_pts": [90, 90, 90],
})


def fake_night(game_date, day_games, alias_to_team):
    threads = pd.DataFrame({"game_id": day_games["game_id"],
                            "post_id": ["p" + game_date[-1]]})
    comments = pd.DataFrame({"comment_id": ["c" + game_date[-1]],
                             "post_id": ["p" + game_date[-1]]})
    return threads, comments, []


@pytest.fixture
def season(monkeypatch):
    monkeypatch.setattr(games_threads, "game_log_step", lambda season: None)
    monkeypatch.setattr(games_threads, "games_table", lambda raw: GAMES)
    monkeypatch.setattr(games_threads, "load_team_aliases", dict)


def test_default_range_is_the_whole_season_and_bad_nights_are_skipped(season,
                                                                      monkeypatch):
    def night(game_date, day_games, aliases):
        if game_date == "2026-12-02":
            raise requests.HTTPError("out of retries")
        if game_date == "2026-12-03":
            return None                                # not mature yet
        return fake_night(game_date, day_games, aliases)

    monkeypatch.setattr(games_threads, "fetch_night", night)
    tables = games_threads.build()                     # no --start/--end
    assert list(tables["threads"]["game_id"]) == ["g1"]
    assert len(tables["games"]) == 3


def test_ctrl_c_keeps_the_nights_already_done(season, monkeypatch):
    def night(game_date, day_games, aliases):
        if game_date == "2026-12-03":
            raise KeyboardInterrupt
        return fake_night(game_date, day_games, aliases)

    monkeypatch.setattr(games_threads, "fetch_night", night)
    tables = games_threads.build()
    assert list(tables["threads"]["game_id"]) == ["g1", "g2"]
    assert list(tables["comments"]["comment_id"]) == ["c1", "c2"]
