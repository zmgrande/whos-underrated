"""
run.py — run every step of the pipeline once, in order.

    python code/run.py                                      # everything, season so far
    python code/run.py --steps mentions sentiment analysis  # e.g. after editing nicknames
    python code/run.py --start 2026-12-02 --end 2026-12-03  # a date range (testing)

Each step is one of the scripts in code/: run.py calls its build() and saves
the tables it returns, exactly as running that script by hand would.

    1 players    teams_players.py  nba_api + Basketball-Reference -> players, player_stats, teams
    2 threads    games_threads.py  nba_api + Arctic Shift          -> games, threads, comments
    3 mentions   mentions.py       names + NER model                -> mentions, comment_sample, ...
    4 sentiment  sentiment.py      sentiment model                  -> sentiment, player_sentiment
    5 analysis   analysis.py       z-scores, gaps, verdicts         -> player_summary, player_daily

Safe to re-run, and meant to be run about once a day. Everything slow is cached
(API responses per day / night / thread, model output per thread), so a re-run
only fetches nights that have matured since the last run and only runs the
models on new comments; missed days are caught up automatically. The tables
themselves are rebuilt from the cache every run, so nothing is double-counted.

If a step fails, the run stops there (later steps would otherwise run on stale
tables) and exits with an error; whatever was cached before the failure is
kept, so running again picks up where it stopped. Ctrl+C during `threads` keeps
the nights finished so far and carries on with them.
"""

import argparse
import importlib
import os
import sys
import time
import traceback
from dataclasses import dataclass, field

import pandas as pd

from underrated.settings import output_path, write_tables


@dataclass
class Step:
    name: str
    module: str                 # the script in code/ whose build() this step calls
    about: str
    inputs: list = field(default_factory=list)   # output tables it needs first


STEPS = [
    Step("players", "teams_players", "players, value stats, team records"),
    Step("threads", "games_threads", "games, post-game threads, comments"),
    Step("mentions", "mentions", "which players each comment names",
         ["comments", "threads", "games", "players"]),
    Step("sentiment", "sentiment", "how each comment feels about each player",
         ["comment_sample", "mentions", "threads", "games", "players"]),
    Step("analysis", "analysis", "value vs. sentiment gaps and verdicts",
         ["sentiment", "player_sentiment", "player_stats", "players", "teams"]),
]
STEP_NAMES = [step.name for step in STEPS]
# Which earlier step writes each table, for the "run X first" message.
WRITTEN_BY = {
    "players": "players", "player_stats": "players", "teams": "players",
    "games": "threads", "threads": "threads", "comments": "threads",
    "mentions": "mentions", "comment_sample": "mentions",
    "sentiment": "sentiment", "player_sentiment": "sentiment",
}


class MissingInput(Exception):
    """A step's input table doesn't exist yet."""


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Who's Underrated? pipeline: players -> threads -> mentions "
                    "-> sentiment -> analysis")
    parser.add_argument("--steps", nargs="+", choices=STEP_NAMES, default=STEP_NAMES,
                        help="run only these steps (always in pipeline order)")
    parser.add_argument("--start", help="first game date for `threads`, YYYY-MM-DD "
                                        "(US Eastern); default: opening night")
    parser.add_argument("--end", help="last game date for `threads`; default: the "
                                      "latest night with games")
    args = parser.parse_args(argv)
    args.steps = [name for name in STEP_NAMES if name in args.steps]
    return args


def check_inputs(step: Step) -> None:
    """Raise MissingInput, naming the step to run first, if an input is missing."""
    for table in step.inputs:
        if not os.path.exists(output_path(table)):
            raise MissingInput(f"output/{table}.parquet is missing; run the "
                               f"`{WRITTEN_BY[table]}` step first")


def load_build(step: Step):
    """The build() function of the step's script. Imported only when the step
    runs, so `--steps analysis` never loads the model libraries."""
    return importlib.import_module(step.module).build


def run_step(step: Step, args: argparse.Namespace) -> dict:
    """Build one step's tables and save them."""
    check_inputs(step)
    build = load_build(step)
    tables = build(args.start, args.end) if step.name == "threads" else build()
    write_tables(tables)
    return tables


def main(argv=None) -> int:
    """Run the chosen steps; 0 if all succeeded, 1 if one failed."""
    args = parse_args(argv)
    started = time.time()
    for number, name in enumerate(args.steps, start=1):
        step = STEPS[STEP_NAMES.index(name)]
        print(f"\n[{number}/{len(args.steps)}] {step.name}: {step.about}")
        step_started = time.time()
        try:
            run_step(step, args)
        except MissingInput as error:
            print(f"  STOPPED: {error}")
            return 1
        except KeyboardInterrupt:
            print(f"\n  Stopped during `{step.name}`. Everything finished so far is "
                  "cached; run again to continue.")
            return 130
        except Exception:
            traceback.print_exc()
            print(f"  FAILED in `{step.name}`. Later steps were not run, so the "
                  "dashboard still shows the previous results. Cached work is "
                  "kept; fix the problem and run again.")
            return 1
        print(f"  done in {elapsed(step_started)}")

    print(f"\nPipeline finished in {elapsed(started)}.")
    if os.path.exists(output_path("player_summary")):
        summary = pd.read_parquet(output_path("player_summary"))
        if len(summary) and {"sentiment_through", "stats_as_of"} <= set(summary):
            print(f"{len(summary)} players · sentiment through "
                  f"{summary['sentiment_through'].iloc[0]} · stats as of "
                  f"{summary['stats_as_of'].iloc[0]}")
    print("Open the dashboard:  streamlit run code/dashboard.py")
    return 0


def elapsed(since: float) -> str:
    seconds = int(time.time() - since)
    return f"{seconds // 60}m {seconds % 60:02d}s" if seconds >= 60 else f"{seconds}s"


if __name__ == "__main__":
    sys.exit(main())
