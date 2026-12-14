"""
mentions.py

Finds which players each comment names, then keeps the comments worth scoring:

(1) mentions — one row per (comment, player)
    - comment_id, post_id, player_id
    - matched_text: the name exactly as written ("Wemby's" -> "Wemby"), which the
      sentiment model will be given as the target
    - start, end: where it sits in the comment body
    - method: "alias" (a known name matched) or "ner" (a misspelled name the NER
      model found and difflib linked to a player)
    - in_game: True if the player is on one of the two teams in that thread's
      game; False for off-game talk ("Tatum" in a Pistons-Knicks thread), so
      the analysis can keep, drop, or down-weight those

(2) comment_sample — per thread, the top COMMENTS_PER_GAME comments that name a
    player, ranked by abs(score), plus n_players (how many players it names)

(3) unlinked_names — people the NER model found that no roster name matches:
    nicknames to add to data/nicknames.csv, coaches, players from other teams

How a comment is matched:
  - Two tiers of players:
      in-game (the two teams in that comment's game): full name, last name,
        first name, and nicknames; a name two of them share is dropped.
      everyone else in the league: full name, nicknames, and a last name only
        if no other player has it and it isn't anyone's first name ("Tatum"
        yes; "Williams", "Jordan" no). No first names.
    Names are also tried without periods ("PJ") and suffixes ("Jr."); nicknames
    come from data/nicknames.csv if it has any. If both tiers want the same
    name, the in-game player gets it.
  - Text and names are folded first: lowercase, accents removed ("Jokić" ->
    "jokic"), curly apostrophes straightened, hyphens to spaces.
  - Names that are everyday words ("love", "young") count only where the Hugging
    Face NER model says that spot is a person.
  - People the NER model finds that no alias matched are linked to a player if
    the name is a near-miss spelling ("Embid"); otherwise they're unlinked_names.

Nicknames are optional. Re-run this after adding some: the NER model output is
cached per thread, so only the matching runs again.

    python code/mentions.py
"""

import difflib
import os
import re
import unicodedata
from collections import Counter, defaultdict

import pandas as pd

from games_threads import top_comments
from teams_players import load_nicknames
from underrated.pipeline import ner_step
from underrated.settings import (
    COMMENTS_PER_GAME,
    COMMON_WORD_NAMES,
    FUZZY_NAME_CUTOFF,
    LEAGUE_SKIP_NAMES,
    LEAGUE_WORD_NAMES,
    NICKNAMES_FILE,
    output_path,
)

NAME_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}
APOSTROPHES = "‘’ʼ"
DASHES = "-‐‑‒–—"
MENTION_COLUMNS = ["comment_id", "post_id", "player_id", "matched_text", "start",
                   "end", "method", "in_game"]


# --- Normalizing -------------------------------------------------------------------


def fold(text: str, lower: bool = True) -> str:
    """Plain ASCII, one character in for one character out.

        "Jokić’s" -> "jokic's";  "Gilgeous-Alexander" -> "gilgeous alexander"

    Keeping the length means a match at positions 10-15 in the folded text is
    at 10-15 in the original too, so the name can be cut out exactly as written.
    """
    chars = []
    for ch in text:
        if ch in APOSTROPHES:
            chars.append("'")
        elif ch in DASHES:
            chars.append(" ")
        else:
            plain = unicodedata.normalize("NFKD", ch).encode("ascii", "ignore").decode()
            chars.append(plain[:1] if plain else " ")    # emoji etc. -> space
    folded = "".join(chars)
    return folded.lower() if lower else folded


def alias_variants(name: str) -> set:
    """The folded spellings of one name: as is, without a suffix, without periods.

        "P.J. Washington"   -> {"p.j. washington", "pj washington"}
        "Jaren Jackson Jr." -> {"jaren jackson jr.", "jaren jackson jr",
                                "jaren jackson"}
    """
    base = " ".join(fold(name).split())
    words = base.split()
    while len(words) > 1 and words[-1].strip(".") in NAME_SUFFIXES:
        words.pop()
    variants = {base, " ".join(words)}
    variants |= {variant.replace(".", "") for variant in variants}
    return {variant for variant in variants if variant}


def load_nickname_lookup(path: str = NICKNAMES_FILE) -> dict:
    """{player_id: [nicknames]} from data/nicknames.csv; {} while it has no rows."""
    if not os.path.exists(path):
        return {}
    nicknames = load_nicknames(path).dropna(subset=["player_id"])
    return dict(zip(nicknames["player_id"].astype(int), nicknames["nicknames"]))


# --- Aliases for one game ------------------------------------------------------------


def name_regex(names, flags: int = 0) -> re.Pattern | None:
    """Any of `names` as a whole word, longest first ("trae young" before "young").
    Lookarounds instead of \\b, because names like "p.j." end in a period."""
    if not names:
        return None
    alternatives = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    return re.compile(rf"(?<![A-Za-z0-9])({alternatives})(?![A-Za-z0-9])", flags)


def unique_aliases(players: pd.DataFrame, nicknames: dict,
                   first_names: bool) -> tuple[dict, dict]:
    """({folded alias: player_id}, {exact alias: player_id}) for these players,
    keeping only the aliases exactly one of them has.

    Auto-made aliases (full, last, and optionally first name) shorter than 3
    letters are skipped. Two-letter all-caps nicknames ("AD", "OG") go in the
    exact dict and are matched case-sensitively, since "ad" and "og" are words.
    """
    candidates, exact_candidates = defaultdict(set), defaultdict(set)
    for player in players.itertuples():
        names = [player.full_name, player.last_name]
        if first_names:
            names.append(player.full_name.split()[0])
        for name in names:
            for alias in alias_variants(name):
                if len(alias) >= 3:
                    candidates[alias].add(player.player_id)
        for nickname in nicknames.get(player.player_id, []):
            if len(nickname) <= 2 and nickname.isupper():
                exact_candidates[nickname].add(player.player_id)
            else:
                for alias in alias_variants(nickname):
                    candidates[alias].add(player.player_id)
    aliases = {a: ids.pop() for a, ids in candidates.items() if len(ids) == 1}
    exact = {a: ids.pop() for a, ids in exact_candidates.items() if len(ids) == 1}
    return aliases, exact


def roster_index(players: pd.DataFrame, nicknames: dict, teams=None) -> dict:
    """Everything needed to match one game's comments, in two tiers.

    In-game tier (players on `teams`; everyone if teams is None):
      full, last and first names plus nicknames; a name two of them share in
      this game (two "Jalen"s) is dropped.
    League tier (every other player):
      full names, nicknames, and last names no other player in the league has.
      No first names ("Josh" could be anyone), no last name that is also some
      player's first name ("Jordan"), nothing in LEAGUE_SKIP_NAMES.
    Where the tiers want the same alias, the in-game player gets it: "Brown"
    in a Celtics game is Jaylen Brown.

    aliases:      {folded alias: player_id}, matched in lowercase text
    exact:        {alias: player_id}, matched case-sensitively
    game_players: player_ids in the in-game tier
    fuzzy:        aliases a misspelled NER name may be linked to: in-game only.
                  League-wide, near-misses are usually someone else ("Cam
                  Johnson" ~ AJ Johnson, coach Mike Brown ~ Mikel Brown Jr.)
    """
    in_game = players["team_id"].isin(teams) if teams is not None else \
        pd.Series(True, index=players.index)
    game_aliases, game_exact = unique_aliases(players[in_game], nicknames, True)

    league_aliases, league_exact = unique_aliases(players, nicknames, False)
    game_players = set(players.loc[in_game, "player_id"])
    first_names = {fold(name.split()[0]) for name in players["full_name"]}
    full_names = {a for n in players["full_name"] for a in alias_variants(n)}
    nickname_aliases = {a for names in nicknames.values() for n in names
                        for a in alias_variants(n)}
    league_aliases = {
        alias: pid for alias, pid in league_aliases.items()
        if pid not in game_players and alias not in game_aliases
        and (alias in full_names or alias in nickname_aliases       # "Giannis"
             or (alias not in first_names and alias not in LEAGUE_SKIP_NAMES))
    }
    league_exact = {a: pid for a, pid in league_exact.items()
                    if pid not in game_players and a not in game_exact}

    aliases = {**league_aliases, **game_aliases}
    exact = {**league_exact, **game_exact}
    fuzzy = game_aliases
    return {"aliases": aliases, "exact": exact, "game_players": game_players,
            "fuzzy": fuzzy,
            "full_names": {p.player_id: " ".join(fold(p.full_name).split())
                           for p in players.itertuples()}, "regex": name_regex(aliases),
            "exact_regex": name_regex(exact)}


# --- Matching ----------------------------------------------------------------------


def overlaps(span: tuple, spans) -> bool:
    return any(span[0] < end and start < span[1] for start, end in spans)


def link_name(name: str, aliases: dict) -> int | None:
    """The player a misspelled name most likely means ("embid" -> Embiid), if
    exactly one roster alias is close enough; otherwise None."""
    name = " ".join(fold(name).split()).strip(" .'")
    if len(name) < 5:          # "bron" is 89% like "brown", but means LeBron
        return None
    close = difflib.get_close_matches(name, list(aliases), n=3, cutoff=FUZZY_NAME_CUTOFF)
    players = {aliases[alias] for alias in close}
    return players.pop() if len(players) == 1 else None


def comment_mentions(body: str, index: dict, people: list) -> tuple[list, list]:
    """Mentions in one comment, plus the names NER found but couldn't link.

    `people` are the (start, end) spans the NER model labelled as a person.
    Returns ([(player_id, start, end, method), ...], [unlinked name, ...]).
    """
    found = []
    if index["regex"] is not None:
        for match in index["regex"].finditer(fold(body)):
            alias = match.group(1)
            player_id = index["aliases"][alias]
            is_word = alias in COMMON_WORD_NAMES or (
                alias in LEAGUE_WORD_NAMES and player_id not in index["game_players"])
            if is_word and not overlaps(match.span(), people):
                continue                      # "love this team", not Kevin Love
            found.append((player_id, match.start(), match.end(), "alias"))
    if index["exact_regex"] is not None:
        for match in index["exact_regex"].finditer(fold(body, lower=False)):
            found.append((index["exact"][match.group(1)], match.start(), match.end(),
                          "alias"))

    unlinked = []
    for start, end in people:
        inside = [f for f in found if overlaps((start, end), [(f[1], f[2])])]
        if inside:
            # NER saw a longer name than the alias that matched inside it.
            if all(end - start > f[2] - f[1] for f in inside):
                player_id = link_name(body[start:end], index["fuzzy"])
                if player_id is not None and any(f[0] != player_id for f in inside):
                    # "Miles Turner" (a misspelled Myles Turner) where only
                    # "Miles" matched Miles McBride: the whole name wins.
                    found = [f for f in found if f not in inside]
                    found.append((player_id, start, end, "ner"))
                elif player_id is None:
                    # "Bill Simmons", "Jeff Peterson": someone else who shares
                    # an off-game player's last name. Drop the off-game match,
                    # unless the whole name is a near-miss of that player's own
                    # ("Jason Tatum").
                    name = " ".join(fold(body[start:end]).split())
                    off_game = [
                        f for f in inside if f[0] not in index["game_players"]
                        and difflib.SequenceMatcher(
                            None, name, index["full_names"][f[0]]).ratio()
                        < FUZZY_NAME_CUTOFF
                    ]
                    found = [f for f in found if f not in off_game]
                    if off_game and len(off_game) == len(inside):
                        unlinked.append(body[start:end])
            continue
        player_id = link_name(body[start:end], index["fuzzy"])
        if player_id is not None:
            found.append((player_id, start, end, "ner"))
        else:
            unlinked.append(body[start:end])
    return found, unlinked


def find_mentions(comments: pd.DataFrame, players: pd.DataFrame, nicknames: dict,
                  entities: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """mentions and unlinked_names for every comment.

    `comments` needs comment_id, post_id, body, home_team_id, away_team_id;
    `players` needs player_id, full_name, last_name, team_id;
    `entities` is ner_step output (comment_id, label, start, end).
    """
    people = defaultdict(list)
    for row in entities[entities["label"] == "PER"].itertuples():
        people[row.comment_id].append((row.start, row.end))

    indexes, rows, unlinked = {}, [], Counter()
    for comment in comments.itertuples():
        teams = (comment.home_team_id, comment.away_team_id)
        if teams not in indexes:
            indexes[teams] = roster_index(players, nicknames, teams)
        index = indexes[teams]
        found, missed = comment_mentions(comment.body, index,
                                         people.get(comment.comment_id, []))
        for player_id, start, end, method in found:
            rows.append((comment.comment_id, comment.post_id, player_id,
                         comment.body[start:end], start, end, method,
                         player_id in index["game_players"]))
        unlinked.update(" ".join(name.split()) for name in missed)

    mentions = pd.DataFrame(rows, columns=MENTION_COLUMNS)
    # One row per (comment, player): the first time the comment names them.
    mentions = (mentions.sort_values(["comment_id", "start"])
                .drop_duplicates(subset=["comment_id", "player_id"])
                .reset_index(drop=True))
    unlinked_names = pd.DataFrame(unlinked.most_common(), columns=["name", "comments"])
    return mentions, unlinked_names


def comment_sample(comments: pd.DataFrame, mentions: pd.DataFrame,
                   n: int = COMMENTS_PER_GAME) -> pd.DataFrame:
    """The top n comments per thread that name a player (by abs(score)), with
    n_players = how many different players each one names."""
    sample = top_comments(comments, mentions["comment_id"], n)
    counts = mentions.groupby("comment_id")["player_id"].nunique().rename("n_players")
    return sample.merge(counts, left_on="comment_id", right_index=True)


# --- Run ---------------------------------------------------------------------------


def build() -> dict:
    """Mentions for every comment in output/comments.parquet."""
    comments = pd.read_parquet(output_path("comments"))
    threads = pd.read_parquet(output_path("threads"))
    games = pd.read_parquet(output_path("games"))
    players = pd.read_parquet(output_path("players"))
    nicknames = load_nickname_lookup()

    with_teams = comments.merge(threads[["post_id", "game_id"]], on="post_id").merge(
        games[["game_id", "home_team_id", "away_team_id"]], on="game_id")

    # The NER model: slow the first time per thread, then read from cache/ner/.
    entities = pd.concat(
        [ner_step(post_id, thread) for post_id, thread in comments.groupby("post_id")],
        ignore_index=True,
    )
    mentions, unlinked_names = find_mentions(with_teams, players, nicknames, entities)
    return {
        "mentions": mentions,
        "comment_sample": comment_sample(comments, mentions),
        "unlinked_names": unlinked_names,
    }


if __name__ == "__main__":
    tables = build()
    for name, df in tables.items():
        df.to_parquet(output_path(name), index=False)
        print(f"{name}: {len(df)} rows -> {output_path(name)}")

    comments = pd.read_parquet(output_path("comments"))
    mentions, sample = tables["mentions"], tables["comment_sample"]
    named = mentions["comment_id"].nunique()
    print(f"\n{named} of {len(comments)} comments name a player "
          f"({named / len(comments):.0%}); {len(sample)} kept in the sample")
    print("mentions by method:", mentions["method"].value_counts().to_dict())
    print("in-game vs off-game:", mentions["in_game"].value_counts().to_dict())
    print("players per comment:", mentions.groupby("comment_id").size()
          .value_counts().sort_index().to_dict())

    players = pd.read_parquet(output_path("players"))
    top = (mentions.merge(players[["player_id", "full_name"]], on="player_id")
           .groupby("full_name").size().sort_values(ascending=False).head(10))
    print("\nMost-mentioned players:\n" + top.to_string())
    print("\nTop unlinked names (nickname candidates):")
    print(tables["unlinked_names"].head(20).to_string(index=False))
