"""
mentions.py — which players does each comment talk about?

Matches comments only against the players in that game's roster (last name,
full name, and nicknames from data/nicknames.csv), and returns NBA player IDs.

    find_mentions(comments, rosters, nicknames) -> DataFrame
        one row per (comment_id, player_id, matched_text)
"""
