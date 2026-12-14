"""Unit tests for mentions.py.

The NER model's output is hand-made here (a list of person spans), so no test
downloads or runs a model.
"""

import pandas as pd

from mentions import (
    alias_variants,
    comment_mentions,
    comment_sample,
    find_mentions,
    fold,
    roster_index,
)

EMBIID, MAXEY, GEORGE, LOVE, HYLAND, WASHINGTON = 1, 2, 3, 4, 5, 6

ROSTER = pd.DataFrame({
    "player_id": [EMBIID, MAXEY, GEORGE, LOVE, HYLAND, WASHINGTON],
    "full_name": ["Joel Embiid", "Tyrese Maxey", "Paul George", "Kevin Love",
                  "Bones Hyland", "P.J. Washington"],
    "last_name": ["Embiid", "Maxey", "George", "Love", "Hyland", "Washington"],
    "team_id": [10, 10, 10, 20, 20, 20],
})


def person(body, name):
    """The (start, end) span an NER model would return for `name` in `body`."""
    start = body.index(name)
    return (start, start + len(name))


def test_fold_keeps_length_and_drops_accents_and_case():
    text = "Jokić’s Gilgeous-Alexander 🔥"
    assert fold(text) == "jokic's gilgeous alexander  "
    assert len(fold(text)) == len(text)


def test_alias_variants_handle_periods_and_suffixes():
    assert alias_variants("P.J. Washington") == {"p.j. washington", "pj washington"}
    assert "jaren jackson" in alias_variants("Jaren Jackson Jr.")


def test_roster_index_drops_names_two_players_share():
    roster = pd.DataFrame({
        "player_id": [1, 2], "full_name": ["Jalen Brunson", "Jalen Williams"],
        "last_name": ["Brunson", "Williams"], "team_id": [10, 20],
    })
    aliases = roster_index(roster, {})["aliases"]
    assert "jalen" not in aliases                 # could be either one
    assert aliases["brunson"] == 1 and aliases["jalen williams"] == 2


def test_matches_any_case_and_accent_and_returns_name_as_written():
    index = roster_index(ROSTER, {})
    body = "MAXEY cooked, embiid's defense though. Pj Washington too"
    found, _ = comment_mentions(body, index, people=[])
    as_written = {pid: body[start:end] for pid, start, end, _ in found}
    assert as_written == {MAXEY: "MAXEY", EMBIID: "embiid", WASHINGTON: "Pj Washington"}


def test_first_names_count_when_unique_in_the_game():
    found, _ = comment_mentions("Joel and Tyrese carried", roster_index(ROSTER, {}), [])
    assert {pid for pid, *_ in found} == {EMBIID, MAXEY}


def test_common_word_names_need_the_ner_model_to_agree():
    index = roster_index(ROSTER, {})
    body = "Love this team. Kevin Love hit a three"
    found, _ = comment_mentions(body, index, people=[person(body, "Kevin Love")])
    assert [(pid, body[s:e]) for pid, s, e, _ in found] == [(LOVE, "Kevin Love")]

    body = "Love was great tonight"                   # NER says: person
    found, _ = comment_mentions(body, index, people=[person(body, "Love")])
    assert [pid for pid, *_ in found] == [LOVE]
    found, _ = comment_mentions(body, index, people=[])   # NER says: not a person
    assert found == []


def test_ner_links_misspellings_and_reports_the_rest():
    body = "Embid was rough, Wemby would never"
    people = [person(body, "Embid"), person(body, "Wemby")]
    found, unlinked = comment_mentions(body, roster_index(ROSTER, {}), people)
    assert [(pid, method) for pid, _, _, method in found] == [(EMBIID, "ner")]
    assert unlinked == ["Wemby"]


def test_short_names_are_not_fuzzy_matched():
    body = "Bron and Biid"                             # LeBron, not Brown
    roster = pd.DataFrame({"player_id": [7], "full_name": ["Jaylen Brown"],
                           "last_name": ["Brown"], "team_id": [10]})
    found, unlinked = comment_mentions(body, roster_index(roster, {}),
                                       [person(body, "Bron")])
    assert found == [] and unlinked == ["Bron"]


def test_a_longer_ner_name_beats_a_first_name_match_inside_it():
    roster = pd.DataFrame({
        "player_id": [8, 9], "full_name": ["Myles Turner", "Miles McBride"],
        "last_name": ["Turner", "McBride"], "team_id": [10, 20],
    })
    body = "What not playing Miles Turner will do to a team"
    found, _ = comment_mentions(body, roster_index(roster, {}),
                                [person(body, "Miles Turner")])
    assert [(pid, body[s:e]) for pid, s, e, _ in found] == [(8, "Miles Turner")]


def test_nicknames_are_optional_and_short_caps_ones_match_exactly():
    body = "PG looked good, not a pg13 movie. Bones was cooking"
    without = comment_mentions(body, roster_index(ROSTER, {}), [])[0]
    assert {pid for pid, *_ in without} == {HYLAND}

    index = roster_index(ROSTER, {GEORGE: ["PG"], EMBIID: ["Jojo"]})
    found, _ = comment_mentions(body + " and jojo", index, [])
    assert {pid for pid, *_ in found} == {GEORGE, HYLAND, EMBIID}


LEAGUE = pd.DataFrame({
    "player_id": [11, 12, 13, 14, 15, 16, 17],
    "full_name": ["Cade Cunningham", "Jalen Brunson", "Jayson Tatum",
                  "Jaylen Brown", "Bruce Brown", "DeAndre Jordan", "Jordan Poole"],
    "last_name": ["Cunningham", "Brunson", "Tatum", "Brown", "Brown", "Jordan",
                  "Poole"],
    "team_id": [1, 2, 3, 3, 4, 5, 6],
})  # game: Pistons (1) vs Knicks (2)


def test_off_game_players_match_by_full_or_unique_last_name():
    index = roster_index(LEAGUE, {}, teams=(1, 2))
    body = "Cade is better than tatum and it isn't close. Jalen too"
    found, _ = comment_mentions(body, index, [])
    assert {pid for pid, *_ in found} == {11, 12, 13}     # "Jalen": in-game first name
    assert index["game_players"] == {11, 12}


def test_off_game_shared_and_first_names_need_the_full_name():
    index = roster_index(LEAGUE, {}, teams=(1, 2))
    body = "Brown, Jordan, Jayson and Poole. Jaylen Brown though"
    found, _ = comment_mentions(body, index, [])
    # "Brown": two players; "Jordan": also Poole's first name; "Jayson": first
    # names never match off-game. Full names and unique last names do.
    assert sorted(body[s:e] for _, s, e, _ in found) == ["Jaylen Brown", "Poole"]


def test_in_game_player_wins_a_name_both_tiers_want():
    index = roster_index(LEAGUE, {}, teams=(3, 1))   # Celtics game: Jaylen Brown
    body = "Brown was everywhere"               # "brown" is a word: NER must agree
    found, _ = comment_mentions(body, index, [person(body, "Brown")])
    assert [pid for pid, *_ in found] == [14]


def test_off_game_nicknames_match_even_if_they_are_first_names():
    roster = pd.concat([LEAGUE, pd.DataFrame({
        "player_id": [18], "full_name": ["Giannis Antetokounmpo"],
        "last_name": ["Antetokounmpo"], "team_id": [7]})], ignore_index=True)
    index = roster_index(roster, {18: ["Giannis"]}, teams=(1, 2))
    found, _ = comment_mentions("giannis would cook them", index, [])
    assert [pid for pid, *_ in found] == [18]


def test_someone_else_with_an_off_game_last_name_is_dropped():
    index = roster_index(LEAGUE, {}, teams=(1, 2))
    body = "Like Bill Tatum said, Jason Tatum is washed"
    people = [person(body, "Bill Tatum"), person(body, "Jason Tatum")]
    found, unlinked = comment_mentions(body, index, people)
    assert [body[s:e] for _, s, e, _ in found] == ["Tatum"]   # Jason (Jayson) Tatum
    assert found[0][1] == body.index("Jason Tatum") + 6
    assert unlinked == ["Bill Tatum"]


def test_misspellings_only_link_to_in_game_players():
    index = roster_index(LEAGUE, {}, teams=(1, 2))
    body = "Jalen Brunsen and Jaysen Tatumm"
    people = [person(body, "Jalen Brunsen"), person(body, "Jaysen Tatumm")]
    found, unlinked = comment_mentions(body, index, people)
    assert [pid for pid, *_ in found] == [12]         # Brunson; Tatum is off-game
    assert unlinked == ["Jaysen Tatumm"]


def test_word_like_surnames_need_ner_only_off_game():
    roster = pd.DataFrame({"player_id": [21], "full_name": ["Kel'el Ware"],
                           "last_name": ["Ware"], "team_id": [9]})
    body = "Ware dominated the last few minutes"
    in_game = comment_mentions(body, roster_index(roster, {}, teams=(9, 1)), [])[0]
    off_game = comment_mentions(body, roster_index(roster, {}, teams=(1, 2)), [])[0]
    assert [pid for pid, *_ in in_game] == [21] and off_game == []


def test_find_mentions_flags_in_game():
    comments = pd.DataFrame({
        "comment_id": ["a"], "post_id": ["p"], "body": ["Cade > Tatum"],
        "score": [5], "home_team_id": [1], "away_team_id": [2],
    })
    no_entities = pd.DataFrame(columns=["comment_id", "label", "start", "end"])
    mentions, _ = find_mentions(comments, LEAGUE, {}, no_entities)
    assert dict(zip(mentions["player_id"], mentions["in_game"])) == {11: True,
                                                                     13: False}


def test_find_mentions_and_comment_sample():
    comments = pd.DataFrame({
        "comment_id": ["a", "b", "c"], "post_id": ["p", "p", "p"],
        "body": ["Maxey and Embiid, Maxey again", "great game", "embiid -50 lol"],
        "score": [10, 999, -50],
        "home_team_id": [10, 10, 10], "away_team_id": [20, 20, 20],
    })
    no_entities = pd.DataFrame(columns=["comment_id", "label", "start", "end"])
    mentions, unlinked = find_mentions(comments, ROSTER, {}, no_entities)
    assert len(mentions) == 3                      # Maxey once per comment, not twice
    assert unlinked.empty

    sample = comment_sample(comments[["comment_id", "post_id", "body", "score"]],
                            mentions, n=5)
    assert list(sample["comment_id"]) == ["c", "a"]   # "b" names nobody; abs(score)
    assert dict(zip(sample["comment_id"], sample["n_players"])) == {"c": 1, "a": 2}
