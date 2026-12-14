"""
sentiment.py — how does each comment feel about each player it mentions?

Primary: a Hugging Face aspect-based model, run locally. Input is the comment
plus the player name as written in it (mentions.matched_text); output is the
distribution P(neg), P(neu), P(pos), summarized as P(pos) - P(neg) on -1..+1.
("score" always means Reddit net votes, never this.) Results are cached per
thread, keyed by (comment_id, player_id, model, revision).

`transformers` is imported inside functions, so importing this module (from
tests or the dashboard) doesn't load torch.

    score_mentions(mentions, comments) -> DataFrame
    flag_sarcasm(comments) -> DataFrame

Evaluation baselines (hand-labeled set only), via the course portal:

    azure_baseline(labeled) -> DataFrame
    llm_baseline(labeled, rosters) -> DataFrame
"""
