"""Unit tests for sentiment.py and the sentiment cache step.

The model is replaced by a fake, so no test downloads or runs it.
"""

import pandas as pd
import pytest

from sentiment import label_sentiment, mention_context, player_sentiment, sentiment_pairs
from underrated import pipeline, settings


def test_mention_context_keeps_short_comments_and_centres_long_ones():
    assert mention_context("Maxey cooked", 0, 5, chars=100) == "Maxey cooked"
    body = "x" * 500 + "Embiid" + "y" * 500
    window = mention_context(body, 500, 506, chars=100)
    assert len(window) == 100 and "Embiid" in window
    assert mention_context(body, 0, 5, chars=100) == body[:100]    # clamps at edges


def test_sentiment_pairs_one_row_per_comment_and_player():
    sample = pd.DataFrame({"comment_id": ["a", "b"], "post_id": ["p", "p"],
                           "body": ["Maxey and Embiid", "Embiid"], "score": [5, -3],
                           "n_players": [2, 1]})
    mentions = pd.DataFrame({
        "comment_id": ["a", "a", "b", "z"], "player_id": [2, 1, 1, 1],
        "matched_text": ["Maxey", "Embiid", "Embiid", "Embiid"],
        "start": [0, 10, 0, 0], "end": [5, 16, 6, 6], "in_game": [True] * 4,
    })
    pairs = sentiment_pairs(sample, mentions)
    assert len(pairs) == 3                        # "z" isn't in the sample
    assert set(pairs["text"]) == {"Maxey and Embiid", "Embiid"}


def test_label_sentiment():
    scored = label_sentiment(pd.DataFrame({"p_neg": [0.7, 0.1], "p_neu": [0.2, 0.6],
                                           "p_pos": [0.1, 0.3]}))
    assert list(scored["label"]) == ["negative", "neutral"]
    assert scored["distribution"].round(2).tolist() == [-0.6, 0.2]


def test_player_sentiment_counts_and_score_weighting():
    sentiment = pd.DataFrame({
        "comment_id": ["a", "b", "c", "d"], "post_id": ["p", "p", "q", "p"],
        "player_id": [1, 1, 1, 2], "in_game": [True, True, False, True],
        "score": [100, -50, 0, 0],
        "distribution": [0.8, -0.9, 0.0, 0.5],
        "label": ["positive", "negative", "neutral", "positive"],
    })
    players = pd.DataFrame({"player_id": [1, 2, 3], "full_name": ["A", "B", "C"],
                            "team_id": [10, 10, 20]})
    table = player_sentiment(sentiment, players).set_index("player_id")

    assert 3 not in table.index                   # never mentioned
    a = table.loc[1]
    assert (a.mentions, a.in_game_mentions, a.games) == (3, 2, 2)
    assert (a.positive, a.neutral, a.negative, a.score) == (1, 1, 1, 50)
    assert a.mean_distribution == pytest.approx(-0.1 / 3)
    # (100*0.8 + -50*-0.9 + 0) / (100 + 50 + 0): the downvoted negative take helps
    assert a.weighted_distribution == pytest.approx(125 / 150)
    assert pd.isna(table.loc[2, "weighted_distribution"])    # only score-0 comments


def test_sentiment_step_only_scores_new_pairs(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "CACHE_DIR", str(tmp_path))
    calls = []

    def fake_model(texts, aspects):
        calls.append(list(aspects))
        return [{"p_neg": 0.1, "p_neu": 0.2, "p_pos": 0.7} for _ in texts]

    monkeypatch.setattr(pipeline.models, "score_aspects", fake_model)
    pairs = pd.DataFrame({"comment_id": ["a"], "player_id": [1],
                          "matched_text": ["Maxey"], "text": ["Maxey cooked"]})
    first = pipeline.sentiment_step("p", pairs)
    more = pd.concat([pairs, pd.DataFrame({"comment_id": ["b"], "player_id": [2],
                                           "matched_text": ["Embiid"],
                                           "text": ["Embiid sat"]})])
    second = pipeline.sentiment_step("p", more)

    assert calls == [["Maxey"], ["Embiid"]]       # "Maxey" came from the cache
    assert first["p_pos"].tolist() == [0.7]
    assert list(second["comment_id"]) == ["a", "b"]
