"""
run_pipeline.py — run every step once, in order. Safe to re-run: anything already
cached or scored is skipped.

    python code/run_pipeline.py
    python code/run_pipeline.py --start 2026-12-01 --end 2026-12-10
"""

import argparse

STEPS = [
    "schedule",     # nba_api games list
    "threads",      # find + match post-game threads
    "comments",     # fetch + flatten comment trees
    "mentions",     # roster-scoped player mentions
    "sentiment",    # Hugging Face scoring
    "values",       # PER / WS / VORP / net rating
    "analysis",     # aggregate + residuals -> output/player_summary.parquet
]


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Who's Underrated? pipeline")
    parser.add_argument("--start", help="first game date, YYYY-MM-DD (UTC)")
    parser.add_argument("--end", help="last game date, YYYY-MM-DD (UTC)")
    parser.add_argument("--steps", nargs="+", choices=STEPS, default=STEPS,
                        help="run only these steps")
    return parser.parse_args(argv)


def main(argv=None) -> None:
    args = parse_args(argv)
    for step in args.steps:
        print(f"[{step}] not implemented yet")


if __name__ == "__main__":
    main()
