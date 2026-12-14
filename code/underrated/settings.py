"""
settings.py — where things live, and how to reach each data source.

Everything the rest of the package needs to *find*: folders, URLs, polite delays,
model names, and the portal API key. No other module hardcodes a path or a URL.
"""

import os

from dotenv import load_dotenv

# --- Folders ----------------------------------------------------------------------
REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA_DIR = os.path.join(REPO_ROOT, "data")
CACHE_DIR = os.path.join(REPO_ROOT, "cache")
OUTPUT_DIR = os.path.join(REPO_ROOT, "output")

TEAM_ALIASES_FILE = os.path.join(DATA_DIR, "team_aliases.csv")
NICKNAMES_FILE = os.path.join(DATA_DIR, "nicknames.csv")
LABELS_FILE = os.path.join(DATA_DIR, "labels.csv")

# --- Season -----------------------------------------------------------------------
SEASON = "2026-27"          # nba_api format
BBREF_SEASON_YEAR = 2027    # Basketball-Reference names a season by its end year
TOP_N_PLAYERS_PER_TEAM = 8
MIN_MINUTES = 200           # season minutes before a player's rate stats count
MIN_MENTIONS = 5            # sampled mentions before a player's sentiment counts
SENTIMENT_METRIC = "weighted_distribution"   # or "mean_distribution" (no vote weighting)
VERDICT_CUTOFF = 1.0        # gap std devs from 0 to call a player under/overrated

# NBA.com images, keyed by nba_api's player_id / team_id (linked, not downloaded)
HEADSHOT_URL = "https://cdn.nba.com/headshots/nba/latest/260x190/{player_id}.png"
LOGO_URL = "https://cdn.nba.com/logos/nba/{team_id}/global/L/logo.svg"
MATURITY_HOURS = 36         # Arctic Shift refreshes scores/num_comments ~36h after posting

# Post-game threads for an ET game date D are searched from noon ET to noon ET
# (D 16:00 UTC to D+1 16:00 UTC). No game ends before noon, and nobody always
# posts right away: the Dec 2 Pacers-Hawks thread went up at 7am ET the next day.
# The next day's earliest games end ~2:30pm ET, so they can't leak in.
THREAD_WINDOW_START_HOUR_UTC = 16
THREAD_WINDOW_HOURS = 24
COMMENTS_PER_GAME = 50      # top comments naming a player, ranked by abs(score)

# --- Data sources -----------------------------------------------------------------
ARCTIC_BASE_URL = "https://arctic-shift.photon-reddit.com"
ARCTIC_DELAY_SECONDS = 2.0
ARCTIC_MAX_RETRIES = 12     # rate-limit waits are ~60s each, and can repeat
ARCTIC_PAGE_SIZE = 50       # max is 100, but 100-row pages hit the rate limit more
ARCTIC_POST_FIELDS = "id,title,link_flair_text,num_comments,score,created_utc"

BBREF_ADVANCED_URL = (
    "https://www.basketball-reference.com/leagues/NBA_{year}_advanced.html"
)
BBREF_DELAY_SECONDS = 4.0   # Sports Reference blocks more than 20 requests/minute

NBA_API_DELAY_SECONDS = 1.0
NBA_API_TIMEOUT = 60        # stats.nba.com is slow; nba_api's default is 30s

# A generic client name: no personal details in requests to outside services.
USER_AGENT = "whos-underrated-class-project/0.1"

# --- Course portal (evaluation baseline only) -------------------------------------
PORTAL_BASE_URL = os.environ.get("CENT_API_BASE", "https://portal.app.cent-su.org")
LLM_MODEL = "gpt-6-luna"
LLM_REASONING_EFFORT = "low"
PROMPT_VERSION = "v1"

# --- Mention detection ------------------------------------------------------------
# Named-entity recognition (Hugging Face, run locally): finds people in text. The
# cased model is precise ("Love this team" is not a person, "Kevin Love" is) but
# misses lowercase names, so it backs up alias matching rather than replacing it.
NER_MODEL = "dslim/bert-base-NER"
NER_MODEL_REVISION = "d1a3e8f13f8c3566299d95fcfc9a8d2382a9affc"
NER_LABEL = "ner"           # short name for cache files (model names contain "/")
NER_BATCH_SIZE = 32
NER_MAX_CHARS = 1500        # BERT reads at most 512 tokens; long rants get cut here

# Player names that are also everyday words. They only count as a mention where
# the NER model says that spot in the comment is a person.
COMMON_WORD_NAMES = {
    "ball", "banks", "battle", "bridges", "brown", "buddy", "cash", "chance",
    "fall", "grant", "green", "hart", "holiday", "house", "jay", "king", "little",
    "love", "max", "miles", "porter", "post", "price", "rose", "sharpe", "smart",
    "strong", "walker", "wells", "white", "will", "wood", "young",
}
# Same rule, but only for players outside the thread's game. Inside his own
# game thread "Ware" or "Castle" is nearly always the player (and the NER
# model often misses them); in another team's thread they're usually words.
LEAGUE_WORD_NAMES = {
    "bane", "brooks", "cain", "castle", "coward", "dick", "fears", "fox", "gill",
    "grimes", "hall", "hardy", "huff", "hunter", "monk", "moody", "nickel",
    "peat", "potter", "prince", "prosper", "queen", "reed", "sharp", "sims",
    "small", "swain", "tate", "topic", "ware", "wolf",
}
# Surnames that on r/nba usually mean someone else: a retired player (Scottie
# Pippen, Dwyane Wade), a coach (Taylor Jenkins), a podcaster (Bill Simmons).
# They only match the current player inside his own game threads; elsewhere
# the full name is needed. Last names that are also some player's first name
# ("Jordan", "Thomas") are left out of off-game matching automatically.
LEAGUE_SKIP_NAMES = {"jenkins", "pippen", "simmons", "wade"}
FUZZY_NAME_CUTOFF = 0.85    # how close a misspelled name must be (difflib ratio)

# --- Sentiment models (Hugging Face, run locally) ---------------------------------
# Aspect-based sentiment: given a comment AND a player name in it, how does the
# comment feel about that player? Pinned to a commit so results stay comparable.
SENTIMENT_MODEL = "yangheng/deberta-v3-base-absa-v1.1"
SENTIMENT_MODEL_REVISION = "10c9dff335a44073e1352360c3a7bc54dc58eb01"
SENTIMENT_LABEL = "absa"
SENTIMENT_BATCH_SIZE = 16
# DeBERTa reads at most 512 tokens, so a long comment is cut to this many
# characters around the mention (the part that talks about that player).
SENTIMENT_CONTEXT_CHARS = 1200
# Not used yet (sarcasm flag postponed).
IRONY_MODEL = "cardiffnlp/twitter-roberta-base-irony"
IRONY_MODEL_REVISION = "main"


def get_api_key() -> str:
    """The portal API key, from the CENT_API_KEY environment variable or `.env`."""
    load_dotenv(os.path.join(REPO_ROOT, ".env"))
    key = os.environ.get("CENT_API_KEY", "").strip()
    if not key:
        raise RuntimeError(
            "No API key found. Create a file named .env at the root of the "
            "repository containing one line: CENT_API_KEY=your-key-here"
        )
    return key


def season_end_year(season: str) -> int:
    """'2026-27' -> 2027, the year Basketball-Reference names the season by."""
    return int(season[:4]) + 1


def cache_path(*parts: str) -> str:
    """A file path inside cache/, creating its folder if needed.

        cache_path("arctic", "tree_1yeqobd.json")
        -> ".../cache/arctic/tree_1yeqobd.json"
    """
    path = os.path.join(CACHE_DIR, *parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def output_path(table: str) -> str:
    """Where a pipeline table is saved: output/<table>.parquet."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    return os.path.join(OUTPUT_DIR, f"{table}.parquet")


def write_tables(tables: dict) -> None:
    """Save each {name: DataFrame} to output/<name>.parquet and say so."""
    for name, df in tables.items():
        df.to_parquet(output_path(name), index=False)
        print(f"  {name}: {len(df)} rows -> output/{name}.parquet")
