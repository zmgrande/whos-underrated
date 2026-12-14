"""
sentiment.py

How does each sampled comment feel about each player it names, and what does
that add up to per player?

(1) sentiment — one row per (comment, player) in comment_sample
    - comment_id, post_id, game_id, game_date, player_id, matched_text, in_game
    - score: the comment's Reddit score (upvotes - downvotes)
    - n_players: how many players the comment names
    - p_neg, p_neu, p_pos: the model's distribution for that player
    - distribution: p_pos - p_neg, from -1 (all negative) to +1 (all positive)
    - label: "positive", "neutral" or "negative", whichever is most likely

(2) player_sentiment — one row per player
    - player_id, full_name, team_id
    - mentions, in_game_mentions, games (threads they were talked about in)
    - positive, neutral, negative: how many mentions got each label
    - score: total Reddit score of the comments that mention them
    - mean_distribution: plain average of distribution
    - weighted_distribution: average weighted by score,
          sum(score * distribution) / sum(abs(score))
      A comment with 300 upvotes counts 300 times as much as one with 1. A
      downvoted comment counts against its own opinion: "Embiid is washed" at
      -50 means r/nba disagreed, so it pushes Embiid's number up, not down.

The model is aspect-based (yangheng/deberta-v3-base-absa-v1.1): it gets the
comment AND the player's name as written, so "Maxey cooked, Embiid was washed"
gets a different answer for each. Scores are cached per thread in
cache/sentiment/, so re-runs only score new (comment, player) pairs.

Run after mentions.py:

    python code/sentiment.py
"""

import pandas as pd

from underrated.pipeline import sentiment_step
from underrated.settings import SENTIMENT_CONTEXT_CHARS, output_path

LABELS = {"p_neg": "negative", "p_neu": "neutral", "p_pos": "positive"}


# --- Transforms --------------------------------------------------------------------


def mention_context(body: str, start: int, end: int,
                    chars: int = SENTIMENT_CONTEXT_CHARS) -> str:
    """The comment, or for a long one the `chars` characters centred on the
    mention, so the model reads the part that is about that player."""
    if len(body) <= chars:
        return body
    left = max(0, min((start + end) // 2 - chars // 2, len(body) - chars))
    return body[left:left + chars]


def sentiment_pairs(sample: pd.DataFrame, mentions: pd.DataFrame) -> pd.DataFrame:
    """Every (comment, player) pair to score: each sampled comment joined to
    each player it names, with the text the model will read."""
    pairs = sample[["comment_id", "post_id", "body", "score", "n_players"]].merge(
        mentions[["comment_id", "player_id", "matched_text", "start", "end", "in_game"]],
        on="comment_id",
    )
    pairs["text"] = [mention_context(row.body, row.start, row.end)
                     for row in pairs.itertuples()]
    return pairs


def label_sentiment(scored: pd.DataFrame) -> pd.DataFrame:
    """Add distribution (p_pos - p_neg) and label (the most likely class)."""
    scored = scored.copy()
    scored["distribution"] = scored["p_pos"] - scored["p_neg"]
    scored["label"] = scored[list(LABELS)].idxmax(axis=1).map(LABELS)
    return scored


TOTAL_COLUMNS = ["mentions", "in_game_mentions", "games", "positive", "neutral",
                 "negative", "score", "mean_distribution", "weighted_distribution"]


def sentiment_totals(sentiment: pd.DataFrame, by: list) -> pd.DataFrame:
    """Mention counts, label counts, total score and both distributions for
    each group in `by`: ["player_id"] for the season, ["player_id",
    "game_date"] for each night. Returns a DataFrame indexed by `by`."""
    df = sentiment.assign(
        weighted=sentiment["score"] * sentiment["distribution"],
        abs_score=sentiment["score"].abs(),
    )
    totals = df.groupby(by).agg(
        mentions=("comment_id", "size"),
        in_game_mentions=("in_game", "sum"),
        games=("post_id", "nunique"),
        score=("score", "sum"),
        mean_distribution=("distribution", "mean"),
        weighted_sum=("weighted", "sum"),
        abs_score=("abs_score", "sum"),
    )
    counts = (df.groupby(by + ["label"]).size().unstack("label")
              .reindex(columns=["positive", "neutral", "negative"]).fillna(0)
              .astype(int))
    totals = totals.join(counts)
    # Every mention scored 0 -> no votes to weight by -> NA, not a divide-by-zero.
    totals["weighted_distribution"] = (
        totals["weighted_sum"] / totals["abs_score"].where(totals["abs_score"] > 0))
    totals["in_game_mentions"] = totals["in_game_mentions"].astype(int)
    return totals[TOTAL_COLUMNS]


def player_sentiment(sentiment: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """Season totals per player, with name and team."""
    totals = sentiment_totals(sentiment, ["player_id"])
    table = (players[["player_id", "full_name", "team_id"]]
             .merge(totals, left_on="player_id", right_index=True))
    return table.sort_values("mentions", ascending=False).reset_index(drop=True)


# --- Run ---------------------------------------------------------------------------


SENTIMENT_COLUMNS = ["comment_id", "post_id", "game_id", "game_date", "player_id",
                     "matched_text", "in_game", "score", "n_players", "p_neg",
                     "p_neu", "p_pos", "distribution", "label"]


def build() -> dict:
    """Score every (comment, player) pair in output/comment_sample.parquet."""
    sample = pd.read_parquet(output_path("comment_sample"))
    mentions = pd.read_parquet(output_path("mentions"))
    threads = pd.read_parquet(output_path("threads"))
    games = pd.read_parquet(output_path("games"))
    players = pd.read_parquet(output_path("players"))

    pairs = sentiment_pairs(sample, mentions)
    # The model: slow the first time per pair, then read from cache/sentiment/.
    scored = pd.concat(
        [sentiment_step(post_id, thread) for post_id, thread in pairs.groupby("post_id")],
        ignore_index=True,
    )
    sentiment = label_sentiment(
        pairs.drop(columns=["body", "text", "start", "end"])
        .merge(scored, on=["comment_id", "player_id", "matched_text"])
        .merge(threads[["post_id", "game_id"]], on="post_id")
        .merge(games[["game_id", "game_date"]], on="game_id")
    )[SENTIMENT_COLUMNS]
    return {"sentiment": sentiment,
            "player_sentiment": player_sentiment(sentiment, players)}


if __name__ == "__main__":
    tables = build()
    for name, df in tables.items():
        df.to_parquet(output_path(name), index=False)
        print(f"{name}: {len(df)} rows -> {output_path(name)}")

    sentiment, per_player = tables["sentiment"], tables["player_sentiment"]
    print("\nlabels:", sentiment["label"].value_counts().to_dict())
    print(f"mean distribution: {sentiment['distribution'].mean():+.2f}")
    show = ["full_name", "mentions", "positive", "neutral", "negative", "score",
            "mean_distribution", "weighted_distribution"]
    print("\nMost-discussed players:")
    print(per_player[show].head(15).round(2).to_string(index=False))
