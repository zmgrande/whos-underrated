# Who's Underrated?

Who's Underrated looks at how r/nba talks about players compared to how good they actually are. It pulls comments from post-game threads, finds which players each comment is talking about, and scores whether the comment is positive, negative, or neutral toward that player. Then it compares that sentiment to each player's value (z-scored across PER, Win Shares, and VORP), and the players with the biggest gap between the two are the underrated and overrated ones.

## How to run

1. Install the requirements: `python -m pip install -r requirements.txt`
2. Run the pipeline from the repo root: `python code/run.py`. The first run takes a while since it backfills the whole season and downloads the models, but everything gets cached, so if you stop it you can just run it again and it picks up where it left off.
3. You can manually start any individual step of the pipeline (players, game_threads, mentions, sentiment, analysis) using --steps `python code/run.py --steps mentions sentiment analysis`
4. Open the dashboard: `streamlit run code/dashboard.py`
