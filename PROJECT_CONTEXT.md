# Who's Underrated? — NBA Fan Sentiment vs. Player Value

Class data-pipeline project (IST 356). Measure how r/nba fans talk about players in post-game threads (how much and how positively), and compare that with each player's actual on-court value. Players whose fan sentiment falls well short of their value are "underrated."

This file is the project context: decisions already made, constraints, and open questions. Read it before writing code. Grading is in `PROJECT_RUBRIC.md`; the course's code style comes from the example assignments in `IST 356/` (not committed).

---

## Goal

- **Input:** r/nba post-game thread (PGT) comments for the 2026-27 NBA season, ingested as games are played.
- **Per player, track:**
  - **Popularity:** number of mentions.
  - **Sentiment:** per-player score, continuous on **−1..+1** (`P(pos) − P(neg)` from the sentiment model). Its sign gives positive/negative; values near 0 are neutral.
  - **Crowd agreement:** comment `score` (net upvotes) as a weight, how upvoted positive vs. negative comments about the player are, and the `controversiality` flag.
- **Compare against value (DECIDED):** season-level **PER, WS, VORP, and net rating**.
  - Current season: season-to-date values.
  - Previous seasons: full-season values.
- **Output:** a season-level tracker (season-to-date for the current season). "Underrated" = negative residual when sentiment/popularity is regressed on value.
- **Scope:** each team's top 8 players by minutes, recomputed on a rolling basis and keyed by player, not team, so trades are handled. Mentions are detected for every player; the top-8 filter is applied at analysis time.

### Scale facts
- About 1,230 regular-season games, so about 1,230 PGTs (one thread covers both teams). About 7–8 games/day averaged over the season.
- A PGT has hundreds to a few thousand comments, so about 5k–15k new comments/day.
- Sentiment runs locally, so there is no per-day API limit on scoring. Cost is CPU time: one (comment, player) pair per inference.

---

## Grading-driven principles (from PROJECT_RUBRIC.md)

- 12 of 20 points are the two videos. **Code you can't explain counts as code you didn't write.** Prefer simple, explainable designs over clever ones.
- A2 rewards course techniques **that fit the problem**. Ones this project uses naturally:
  - `requests` + `raise_for_status()` + on-disk caching + `.env` secrets
  - `pd.json_normalize` / recursive JSON flattening
  - `merge`, `groupby`, `pivot_table`
  - regex and string cleaning, UTC date handling
  - scraping with `pd.read_html`
  - Streamlit (`st.cache_data`) + Plotly
- A3 rewards visible history: commit after every step, keep early attempts in `experiments/`, and log dead ends and AI corrections in `DEVLOG.md` (this is the source material for Video 2).
- README needs: one-paragraph description, install/run steps, data sources, AI use statement.

---

## Hard constraints (already researched — don't re-litigate)

### Reddit access
- **Official Reddit API: unavailable.** Self-service app creation closed Nov 2025, new access requests stopped Oct 31 2026, and public API access is scheduled to close March 2027. Do not try to register an app.
- **Unauthenticated `.json` endpoints return 403** (since ~May 30 2026). Do not build on them.
- **Never** put a logged-in browser session cookie into a script, and never create extra accounts. Both break Reddit's terms.
- Reddit only exposes a net `score` for comments. Separate up/down counts are not available (`downs` is always 0). Use `score` + `controversiality`.

### Data source: Arctic Shift (APPROVED by instructor, Dec 2026)
- Community-run Reddit archive: `https://arctic-shift.photon-reddit.com` (docs: github.com/ArthurHeitmann/arctic_shift). No key, no login.
- Useful endpoints (**verify parameter names against the docs before relying on them**):
  - `/api/posts/search` — subreddit, title, after/before, limit, fields
  - `/api/comments/tree?link_id=<post_id>` — full comment tree for a post (up to ~25k comments, so one call per game)
  - `/api/posts/ids`, `/api/comments/ids` — lookup by ID
- Data is captured with a delay so scores settle (~36h per its docs), which suits our T+24–48h maturity window.
- **Verify completeness:** compare the comment count from the tree with the post's `num_comments`. (`example_thread.json`, saved from Reddit's own endpoint, held only 200 of 483 comments behind "load more" stubs; the Arctic Shift response format will differ, so don't write the parser against that file.)
- **Caveats:** one-person project with no uptime guarantees. Its standing under Reddit's terms is a gray area, and live ingestion may stop when Reddit's API closes in March 2027.
  - Cache every raw response; never fetch the same thing twice.
  - Rate-limit politely, with a delay between calls.
  - Check the status page on failures.
  - Pick an analysis cutoff date in case new data stops.
- **Fallback if not approved:** analyze a past season from a fixed historical dataset (Arctic Shift monthly dumps or an existing r/nba dataset). The same pipeline is replayed over historical games.

### Ethics / data handling
- Non-commercial academic use only.
- Do **not** store or send usernames. They're not needed. Drop the author field when flattening.
- Publish aggregates only, never raw comment dumps. `cache/`, `output/` and `example_thread.json` are git-ignored.
- Document the data source, its access date, and its gray-area status in the README.

---

## Thread discovery

Post URLs look like `/r/nba/comments/<post_id>/<slug>/`. Only `post_id` matters; the slug is decorative.

1. Search Arctic Shift posts in r/nba with titles containing "Post Game Thread", in a window from game date to game date + 1 day, **in UTC** (late West Coast games end after midnight UTC).
2. Regex-parse both team names from titles like `[Post Game Thread] The Washington Wizards (8-15) defeat the New York Knicks (12-11), 115-112, ...`. Map names to team IDs with `data/team_aliases.csv`.
   - Before writing the regex, pull a week of real titles and look at all the variants: defeat/beat/fall to, OT notes, NBA Cup wording, etc.
3. Match each thread to a game from `nba_api` by date and both teams (a pandas `merge`). The join key is the matched game, not the URL.
4. Edge cases:
   - Duplicate threads → keep the one with the most comments and log the rest.
   - No thread → mark missing and retry the next run.
   - Unparseable title → log for manual review; never drop silently.
5. Save `game_id → post_id` in the `threads` table.

The PGT body (`selftext`) also contains both teams' box scores (players, minutes, stats), which is a fallback for rosters if `nba_api` fails.

---

## Mention detection

- Match each comment against **only the players in that game's box score**, using last names, full names, and `data/nicknames.csv` (SGA, Joker, Bron, Ant, Wemby, ...). This removes most ambiguity ("Jalen" is usually only one player in a given game).
- Fixed league-wide nickname tables go stale: the example thread's title credits "AD" to **Washington**. Always resolve to NBA player IDs via the game roster.
- Known misses: pronouns ("he") and unlisted nicknames. Report these in the gap analysis.

---

## Sentiment (DECIDED: local Hugging Face models)

### Primary: aspect-based model, run locally
- **`yangheng/deberta-v3-base-absa-v1.1`** via `transformers.pipeline`: input (comment text, target player name as written in the comment) → negative/neutral/positive with probabilities.
- Score = `P(pos) − P(neg)` → continuous −1..+1.
- One inference per (comment, player) pair, so a comment that mentions two players gets two separate scores.
- **Sarcasm flag:** `cardiffnlp/twitter-roberta-base-irony` on each mentioning comment. It doesn't change the score. It measures how much sarcasm there is and lets the dashboard filter or flag it.
- Run **locally**, not through Hugging Face's hosted Inference API (that brings rate limits and a token back).
- Pin the model revision in `settings.py` for reproducibility. The first run downloads a few hundred MB; say so in the README.
- CPU-only torch is fine: roughly tens of pairs/second with batching, so a season-to-date backfill takes an hour or two, done once.
- **Cache results** keyed by `(comment_id, player_id, model, revision)`. Inference is now the slow step; never redo it.
- Import `transformers` inside functions so tests and the dashboard don't load torch.

### Evaluation baseline: course portal (Azure)
Use the portal only on the hand-labeled set (~200 comments), so the daily limit doesn't matter:
- **Azure AI Language sentiment** (`/api/azure/sentiment`, form data, opinion mining in the response).
- **LLM** (`/api/azure/foundry/chat/completions`): given the game's roster with player IDs, return per-player sentiment as JSON.

This gives a measured reason for choosing the HF model, keeps a course API technique in the project, and is the likely source of the "AI was wrong" example for Video 2.

**Hybrid option** if the HF model is clearly worse on sarcasm: HF scores everything, plus the LLM re-scores the most-upvoted ~100 comments per day (fits the daily limit).

### Evaluation (do this early, before building the rest)
- Hand-label ~200 comments in `data/labels.csv`: `comment_id, player_id, label` (−1/0/+1), `sarcastic` (0/1).
- Score each candidate: HF ABSA, HF general (`cardiffnlp/twitter-roberta-base-sentiment-latest`, comment-level), Azure sentiment, LLM.
- Report overall accuracy, accuracy on sarcastic comments, and (for the LLM) JSON failure rate.
- Sports slang ("cooking", "cooked", "filthy") and sarcasm are known weak spots.

---

## Course portal (resolved from assignment 06)

- Base URL: `https://portal.app.cent-su.org` (can be overridden with the `CENT_API_BASE` env var).
- Auth: `X-API-KEY` header. Read the key from `.env` as `CENT_API_KEY=...` using `python-dotenv`. Never put it in code.
- Endpoints:
  - `POST /api/azure/sentiment` takes **form data** (`data={"text": ...}`). The result is at `["results"]["documents"][0]`.
  - `POST /api/azure/foundry/chat/completions` takes a **JSON list** of `{"role","content"}` messages, with `params={"model": "gpt-6-luna", "reasoning_effort": "low"}`. The reply is at `["choices"][0]["message"]["content"]`. No temperature.
- The portal caches identical requests for a day. Cache hits don't count toward the limit.
- Daily limit: assignment 06 says **150/day**; you were told ~250. Only matters for evaluation now.

---

## Player value data (DECIDED: season-level PER, WS, VORP, net rating)
- **PER, WS, VORP — Basketball-Reference** season "Advanced" page, e.g. `https://www.basketball-reference.com/leagues/NBA_2027_advanced.html` (2026-27 season).
  - One page covers all players. Parse with `pandas.read_html`.
  - Current season: fetch once a day. Past seasons: fetch once.
  - Sports Reference blocks clients sending more than 20 requests/min, so add a delay and cache the HTML with its fetch date.
  - For traded players, use the combined-season row (`TOT`/`2TM`-style), not the per-team rows.
  - BBRef player IDs are slugs (e.g. `jamesle01`). Keep a `bbref_id` crosswalk to the NBA player ID; fill it once by name + team matching and fix accent/suffix mismatches by hand.
- **Net rating — `nba_api`:** `LeagueDashPlayerStats(season=..., measure_type_detailed_defense="Advanced")`. One call per season covers every player. It returns a single combined row for traded players. Rate-limited and often blocks cloud IPs, so run it locally and cache it.
- **`nba_api` is also used for:** the schedule/games list (thread matching), game rosters (mention scoping), and minutes (top-8 filter).
- **Snapshot alignment:** for the current season, store each value snapshot with its date. Compare it against sentiment aggregated through the same date.
- **Metric scales differ:**
  - WS and VORP are cumulative, so they grow with minutes and games.
  - PER and net rating are rates.
  - Pair like with like: totals vs. mention counts, rates vs. sentiment per mention. Alternatively, control for minutes in the regression.
- **Low-minute instability:** PER and net rating are noisy at low minutes. The top-8-by-minutes scope helps; also set a minimum-minutes threshold.

---

## Pipeline architecture

Same design as assignment 06: **extract steps** call the network and cache raw responses; **transform steps** turn cached JSON into DataFrames and never touch the network. `run_pipeline.py` runs every step in order. It is safe to re-run: anything already cached or scored is skipped.

Each game moves through:

```
SCHEDULED → THREAD_FOUND → MATURE (≥36h after thread) → COMMENTS_FETCHED
          → MENTIONS_LINKED → SCORED → AGGREGATED
```

### Storage (DECIDED: files, not SQLite)
- Raw responses: `cache/` as JSON/HTML, one file per call:
  - `cache/arctic/posts_<date>.json`
  - `cache/arctic/tree_<post_id>.json`
  - `cache/nba/...`
  - `cache/bbref/advanced_<year>_<date>.html`
  - `cache/portal/...`
- Tables: `output/*.parquet`. Every table is rebuilt from the cache, so outputs are always reproducible.
  - `games` — game_id, date, home/away team IDs, final score, status
  - `threads` — game_id, post_id, title, num_comments, discovered_at
  - `comments` — comment_id, post_id, parent_id, body, score, controversiality, created_utc (no author)
  - `rosters` — game_id, player_id, team_id, minutes
  - `mentions` — comment_id, player_id, matched_text
  - `sentiment` — comment_id, player_id, p_neg, p_neu, p_pos, score, sarcastic, model, revision
  - `player_season_value` — player_id, season, snapshot_date, games, minutes, per, ws, vorp, net_rating
  - `players` — player_id (NBA), bbref_id, name, current team
  - `player_summary` — the final per-player table the dashboard reads
- SQLite is the documented next step if the data outgrows files (gap analysis material).

### Aggregation
- Shrink small samples toward the league mean (a weighted average) so bench players with few mentions don't dominate.
- Regress sentiment/popularity on value metrics (`numpy.polyfit` is enough); large negative residuals = underrated.

### Dashboard
- Streamlit + Plotly, reading `output/player_summary.parquet` (cached with `st.cache_data`):
  - value vs. sentiment scatter with the most under- and overrated players labeled
  - filterable leaderboard
  - per-player drill-down: trend over time and sample comments, with a sarcasm flag

---

## Repository layout

```
code/
  underrated/          the pipeline package
    settings.py        paths, URLs, model names, key loader, cache_path()
    apicalls.py        one function per external endpoint; no loops, no caching
    pipeline.py        cached extract steps + JSON → DataFrame transforms
    mentions.py        roster-scoped player mention detection
    sentiment.py       HF model scoring (+ portal baselines for evaluation)
    values.py          BBRef + nba_api value metrics, player ID crosswalk
    analysis.py        aggregation, shrinkage, residuals
    charts.py          Plotly figures for the dashboard
  run_pipeline.py      end-to-end run (the Video 1 demo)
  dashboard.py         Streamlit app
  explore.py           step-by-step debugging script
experiments/           early attempts and notebooks (development history)
data/                  hand-made inputs: team_aliases.csv, nicknames.csv, labels.csv
cache/                 raw API responses (git-ignored)
output/                pipeline tables (git-ignored)
tests/                 unit + smoke tests; tests/fixtures/ holds small recorded responses
```

## Conventions
- Python, run in the course dev container (`mafudge/ist356`). Style checked with `ruff check` (`ruff.toml` matches the course config).
- Secrets in `.env` (git-ignored); never hardcode keys.
- Every external call goes through one function in `apicalls.py`, called from a cached step in `pipeline.py`.
- Version prompts (`PROMPT_VERSION`) and pin model revisions so results stay comparable.

## Open questions
1. ~~Has the instructor approved Arctic Shift as a data source?~~ Yes.
2. Project due date. This decides scope: full season backfill vs. a fixed start date.
3. Daily portal limit: 150 or 250, counted in requests or tokens? (Only matters for evaluation and the hybrid option.)
4. Does the HF ABSA model hold up on r/nba slang and sarcasm? Answered by the evaluation step.

## Next tasks
1. `experiments/`: pull a week of PGT titles and one comment tree from Arctic Shift. Inspect title variants and check tree completeness.
2. `apicalls.py` + `settings.py`: Arctic Shift functions with polite delays.
3. Thread discovery and matching against the `nba_api` schedule.
4. Flatten one thread into the `comments` table. Detect mentions.
5. Hand-label ~200 comments. Run the evaluation (HF vs. Azure vs. LLM).
6. Sentiment step over all mentions, value data, analysis, dashboard.
