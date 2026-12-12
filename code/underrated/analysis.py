"""
analysis.py — from scored mentions to "who's underrated".

    player_sentiment(sentiment, comments) -> DataFrame
        mentions, mean score, upvote-weighted score, positive/negative split
    shrink(df, column, weight_column) -> Series
        pull small samples toward the league mean
    underrated_table(player_sentiment, values) -> DataFrame
        regress sentiment on value; residual < 0 means underrated
"""
