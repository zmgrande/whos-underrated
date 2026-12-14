"""
02_unmatched_names.py — how often do comments name a player in a way our alias
list misses, and what are those names?

Question: before writing mentions.py, which nicknames, first names and spellings
should go into data/nicknames.csv, and how much does each matter?

Method, per comment:
  1. Scope: the players on the two teams in that comment's game (current rosters
     from output/players.parquet). Match their aliases (full name, last name, and
     any nicknames) as whole words, ignoring case and accents.
  2. Sort every other name-like word (capitalized or ALL-CAPS) into a bucket:
       - first name of a roster player    ("Joel", "Shai")      -> alias candidate
       - name of a player on another team ("LeBron" in PHI-DEN)  -> out of scope
       - team / city word                 ("Sixers", "Denver")   -> ignored
       - unknown                          ("Wemby", "SGA")       -> nickname candidate
     A word only counts as name-like if it is capitalized most of the time it
     appears in the whole corpus, which filters out sentence-start words ("The").
  3. Report coverage numbers, risky aliases (last names that are also common
     words, like "White"), and the most frequent unknown words with a sample.

Needs: python code/teams_players.py and python code/games_threads.py ... first.
Writes the full candidate list to cache/experiments/unmatched_names.csv
(git-ignored: it contains comment snippets).

    python experiments/02_unmatched_names.py
"""

import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "code"))
from nba_api.stats.static import teams as nba_teams  # noqa: E402

from underrated.settings import TEAM_ALIASES_FILE, cache_path, output_path  # noqa: E402

# Words that are often capitalized but are never player names.
STOPWORDS = {
    "i", "im", "ive", "id", "ill", "god", "jesus", "christmas", "thanksgiving",
    "nba", "mvp", "dpoy", "roy", "mip", "smoy", "coy", "ot", "ft", "fg", "ppg", "rpg",
    "apg", "ts", "pts", "reb", "ast", "stl", "blk", "tov", "ist", "cup", "nba cup",
    "lol", "lmao", "lmfao", "omg", "wtf", "imo", "tbh", "idk", "smh", "fr", "gg",
    "rip", "hof", "goat", "espn", "tnt", "nbc", "abc", "amazon", "prime", "peacock",
    "usa", "am", "pm", "et", "pt", "vs", "ok", "okay", "yes", "no", "edit", "tv",
    "reddit", "nba tv", "league", "pass", "ai", "dm", "op", "aka", "btw",
}


def fold(text: str) -> str:
    """Accents to plain letters, curly apostrophes to straight, hyphens to spaces.

        "Jokić’s" -> "Jokic's";  "Gilgeous-Alexander" -> "Gilgeous Alexander"
    """
    text = text.replace("’", "'").replace("-", " ")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def words_of(text: str) -> list:
    """Words in folded text, keeping case, without a trailing 's ("Wemby's" -> Wemby)."""
    return [re.sub(r"'s$", "", w) for w in re.findall(r"[A-Za-z][A-Za-z'.]*[A-Za-z]",
                                                      text)]


def alias_regex(aliases) -> re.Pattern:
    names = sorted({a.lower() for a in aliases}, key=len, reverse=True)
    return re.compile(r"\b(" + "|".join(re.escape(n) for n in names) + r")\b")


# --- Load ----------------------------------------------------------------------------

players = pd.read_parquet(output_path("players"))
comments = pd.read_parquet(output_path("comments"))
threads = pd.read_parquet(output_path("threads"))
games = pd.read_parquet(output_path("games"))

players["aliases"] = players["aliases"].apply(lambda a: [fold(x) for x in a])
players["first_name"] = players["full_name"].apply(lambda n: fold(n).split()[0])

comments = comments.merge(threads[["post_id", "game_id"]], on="post_id").merge(
    games[["game_id", "home_team_id", "away_team_id"]], on="game_id")
comments["text"] = comments["body"].apply(fold)
print(f"{len(comments)} comments from {comments['game_id'].nunique()} games\n")

# Team and city words are never players.
team_words = set()
for alias in pd.read_csv(TEAM_ALIASES_FILE)["alias"]:
    team_words |= {w.lower() for w in words_of(fold(alias))}
for team in nba_teams.get_teams():
    team_words |= {w.lower() for w in words_of(team["city"] + " " + team["nickname"])}

# Every active player's names (aliases and first names), league-wide, to spot
# out-of-scope mentions.
league_name_to_players = defaultdict(set)
for row in players.itertuples():
    for alias in row.aliases + [row.first_name]:
        league_name_to_players[alias.lower()].add(row.player_id)

# How often each word is capitalized across the corpus (sentence starts get diluted).
seen, capitalized = Counter(), Counter()
for text in comments["text"]:
    for w in words_of(text):
        seen[w.lower()] += 1
        capitalized[w.lower()] += w[0].isupper()

# --- Match each comment ----------------------------------------------------------------

roster_cache = {}
matched_alias_counts, matched_alias_lower = Counter(), Counter()
first_name_hits, out_of_scope_hits, unknown_hits = Counter(), Counter(), Counter()
samples = {}
players_per_comment = []
comments_with_match = comments_with_first_name_only = 0

for row in comments.itertuples():
    pair = (row.home_team_id, row.away_team_id)
    if pair not in roster_cache:
        roster = players[players["team_id"].isin(pair)]
        alias_to_ids = defaultdict(set)
        for p in roster.itertuples():
            for alias in p.aliases:
                alias_to_ids[alias.lower()].add(p.player_id)
        first_to_ids = defaultdict(set)
        for p in roster.itertuples():
            first_to_ids[p.first_name.lower()].add(p.player_id)
        roster_cache[pair] = (alias_regex(alias_to_ids), alias_to_ids, first_to_ids)
    pattern, alias_to_ids, first_to_ids = roster_cache[pair]

    lowered = row.text.lower()
    found_players, matched_words = set(), set()
    for m in pattern.finditer(lowered):
        alias = m.group(1)
        found_players |= alias_to_ids[alias]
        matched_words |= set(alias.split())
        matched_alias_counts[alias] += 1
        # Was it written in lowercase? Then it may be an ordinary word ("white").
        matched_alias_lower[alias] += row.text[m.start()].islower()
    players_per_comment.append(len(found_players))
    comments_with_match += bool(found_players)

    first_name_here = False
    for w in set(words_of(row.text)):
        key = w.lower()
        if (key in matched_words or key in team_words
                or key.replace("'", "") in STOPWORDS or "'" in key):  # I'm, I've
            continue
        # Name-like = capitalized in most of its uses across the corpus. That covers
        # "SGA" and "Wemby" but not shouted words ("THE"), which are mostly lowercase.
        name_like = w[0].isupper() and capitalized[key] / seen[key] >= 0.7
        if not name_like:
            continue
        if key in first_to_ids:
            first_name_hits[w] += 1
            first_name_here = True
        elif key in league_name_to_players:
            out_of_scope_hits[w] += 1
        else:
            unknown_hits[w] += 1
            if w not in samples:     # a snippet centred on the word
                at = row.text.find(w)
                snippet = row.text[max(0, at - 40):at + 40].replace("\n", " ")
                samples[w] = snippet
    if first_name_here and not found_players:
        comments_with_first_name_only += 1

# --- Report --------------------------------------------------------------------------

n = len(comments)
print("Coverage")
print(f"  comments naming a roster player (full/last name): {comments_with_match:5d}"
      f"  ({comments_with_match / n:.0%})")
print(f"  + comments naming one only by first name:         "
      f"{comments_with_first_name_only:5d}  ({comments_with_first_name_only / n:.0%})")

print("\nPlayers named per comment (full/last name only)")
dist = Counter(players_per_comment)
for k in sorted(dist):
    print(f"  {k} players: {dist[k]:5d}  ({dist[k] / n:.0%})")


def show(title, counter, top=20):
    print(f"\n{title}")
    for word, count in counter.most_common(top):
        print(f"  {count:4d}  {word}")


show("Roster first names (alias candidates — check for two players sharing one)",
     first_name_hits)
show("Players from other teams (out of scope for that game)", out_of_scope_hits, 15)

print("\nRisky aliases: matched, but usually written lowercase (an ordinary word?)")
risky = [(a, c, matched_alias_lower[a] / c) for a, c in matched_alias_counts.items()
         if c >= 2 and matched_alias_lower[a] / c >= 0.5]
for alias, count, share in sorted(risky, key=lambda r: -r[1])[:15]:
    print(f"  {count:4d}  {alias:<20} {share:.0%} lowercase")

print("\nUnknown name-like words (nickname / misspelling candidates)")
for word, count in unknown_hits.most_common(40):
    print(f"  {count:4d}  {word:<10} ...{samples[word]}...")

out = pd.DataFrame(
    [(w, c, samples[w]) for w, c in unknown_hits.most_common()],
    columns=["word", "comments", "sample"],
)
out_file = cache_path("experiments", "unmatched_names.csv")
out.to_csv(out_file, index=False)
print(f"\nAll {len(out)} unknown words -> {out_file}")
