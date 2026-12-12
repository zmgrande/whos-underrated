"""
sentiment.py — how does each comment feel about each player it mentions?

Primary: a Hugging Face aspect-based model, run locally. Input is the comment
plus the player name as written in it; output is P(neg), P(neu), P(pos), and
score = P(pos) - P(neg) on -1..+1. Results are cached by
(comment_id, player_id, model, revision).

`transformers` is imported inside functions, so importing this module (from
tests or the dashboard) doesn't load torch.

    score_mentions(mentions, comments) -> DataFrame
    flag_sarcasm(comments) -> DataFrame

Evaluation baselines (hand-labeled set only), via the course portal:

    azure_baseline(labeled) -> DataFrame
    llm_baseline(labeled, rosters) -> DataFrame
"""
