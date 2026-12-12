"""Unit tests for the transforms in teams_players.py.

Each test hands a transform a tiny, hand-made "raw API response", so no test
touches the network.
"""

import pandas as pd

from underrated.settings import season_end_year
from teams_players import (
    add_team_records,
    map_teams_players,
    name_key,
    net_rating_table,
    strip_suffix,
)


def raw_response(headers, rows):
    """The shape nba_api's get_dict() returns."""
    return {"resultSets": [{"name": "Test", "headers": headers, "rowSet": rows}]}


def test_name_key():
    assert name_key("Nikola Jokić") == "nikola jokic"
    assert name_key("Jaren Jackson Jr.") == "jaren jackson"
    assert name_key("P.J. Washington") == name_key("PJ Washington")
    assert name_key("Shai Gilgeous-Alexander") == "shai gilgeous alexander"


def test_strip_suffix():
    assert strip_suffix("Jackson Jr.") == "Jackson"
    assert strip_suffix("Holland II") == "Holland"
    assert strip_suffix("Brunson") == "Brunson"


def test_season_end_year():
    assert season_end_year("2026-27") == 2027


def test_map_teams_players_treats_team_0_as_missing():
    players_df = pd.DataFrame({"player_id": [1, 2, 3], "full_name": ["A", "B", "C"]})
    rosters = raw_response(["PERSON_ID", "TEAM_ID"], [[1, 1610612752], [2, 0]])
    result = map_teams_players(players_df, rosters).set_index("player_id")
    assert result.loc[1, "team_id"] == 1610612752
    assert pd.isna(result.loc[2, "team_id"])     # team 0 = no team
    assert pd.isna(result.loc[3, "team_id"])     # not in the response at all


def test_net_rating_table_rebuilds_season_minutes():
    raw = raw_response(["PLAYER_ID", "GP", "MIN", "NET_RATING"], [[1, 20, 30.5, 4.2]])
    row = net_rating_table(raw).iloc[0]
    assert row["mpg"] == 30.5
    assert row["minutes"] == 610


def test_add_team_records():
    teams_df = pd.DataFrame({"team_id": [10, 20], "team_name": ["X", "Y"]})
    raw = raw_response(["TEAM_ID", "W", "L"], [[10, 20, 5], [20, 5, 20]])
    result = add_team_records(teams_df, raw)
    assert list(result["wins"]) == [20, 5]
    assert list(result["losses"]) == [5, 20]
