"""
pipeline.py — call each source once, cache what it says, flatten it into tables.

Two kinds of step, kept apart:

- **Extract steps** call apicalls.py. Each saves the raw response under cache/
  and, the next time, reads that file instead of calling again.
- **Transform steps** turn cached JSON into DataFrames. They never touch the
  network, so they can be re-run freely while debugging.

    nba_api schedule ─schedule_step─▶ games
    Arctic Shift     ─threads_step──▶ PGT posts ─match_threads─▶ threads
    Arctic Shift     ─comments_step─▶ comment trees ─flatten_tree─▶ comments
"""

# Extract steps (cached)
#   schedule_step(season) -> list
#   threads_step(game_date) -> list
#   comments_step(post_id) -> dict
#
# Transform steps (no network)
#   parse_title(title) -> dict          regex → both team names, records, score
#   match_threads(posts, games) -> DataFrame
#   flatten_tree(tree) -> DataFrame     one row per comment, no author field
