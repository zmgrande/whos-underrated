# Who's Underrated? — NBA Fan Sentiment vs. Player Value

Class data-pipeline project (IST 356). Measure how r/nba fans talk about players in post-game threads (how much and how positively), and compare that with each player's actual on-court value. Players whose fan sentiment falls well short of their value are "underrated."

This file is the project context: decisions already made, constraints, and open questions. Read it before writing code. Grading is in `PROJECT_RUBRIC.md`; the course's code style comes from the example assignments in `IST 356/` (not committed).

---

## Goal

> **Terminology (DECIDED):**
> - **score** is a comment's Reddit net votes (upvotes − downvotes).
> - **distribution** is the sentiment model's output for a (comment, player) pair: `p_neg, p_neu, p_pos`, summarized as `P(pos) − P(neg)` on −1..+1.
>
> Never call the sentiment output a "score".

- **Input:** r/nba post-game thread (PGT) comments for the 2026-27 NBA season, ingested as games are played.
- **Per player, track:**
  - **Popularity:** number of mentions.
  - **Sentiment:** per-player distribution, continuous on **−1..+1** (`P(pos) − P(neg)` from the sentiment model). Its sign gives positive/negative; values near 0 are neutral.
  - **Crowd agreement:** comment `score` (net upvotes) as a weight, and how upvoted positive vs. negative comments about the player are. (`controversiality` was dropped: it's always 0 in Arctic Shift.)
- **Compare against value (DECIDED):** season-level **PER, WS and VORP** (net rating is extracted and shown, but not part of total_value).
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
- Endpoints (checked against the README and live calls, 2026-12-13):
  - `GET /api/posts/search`: `subreddit`, `after`, `before`, `limit` (1–100 or `auto`), `sort` (`asc`/`desc`, by `created_utc`), `fields` (comma list), `query`, `title`, `link_flair_text`.
  - `GET /api/comments/tree`: `link_id` (`t3_` prefix optional), `limit` (default 50, max 25000; use 9999 to get everything), `parent_id`, `start_breadth`/`start_depth`.
  - `GET /api/posts/ids?ids=a,b,c`: up to 500 IDs. `/api/comments/ids` works the same way.
  - Dates accept `YYYY-MM-DD`, ISO datetimes, epoch seconds or ms, or offsets like `2d`. All are UTC.
  - Every response is `{"data": [...]}`, or `{"error": "..."}` on failure.
- **Rate limits (the main constraint):**
  - Budgets are dynamic and reset about every 60s. Headers `X-RateLimit-Reset` (seconds) and `X-RateLimit-Reset-At` (ms timestamp).
  - When over budget, the API returns **HTTP 422 `{"error": "Timeout. Maybe slow down a bit"}`**, not a 429. Treat both 422 and 429 as "sleep `X-RateLimit-Reset` + 1 seconds, then retry".
  - In practice the budget is about 2 search calls per minute. Tree and ID calls are cheap.
  - `title=` and `link_flair_text=` filters on r/nba time out every time (r/nba is too active). `query=` sometimes works but costs a lot.
- **Thread discovery method that works:**
  - List every r/nba post in one game date's window (D 16:00 to D+1 16:00 UTC, see Thread discovery): `sort=asc`, `limit=50` (100-row pages hit the rate limit more often), `fields=id,title,link_flair_text,num_comments,score,created_utc`.
  - Paginate by setting `after` to the last row's `created_utc` until a page has fewer than 100 rows. About 335 posts/day takes 4 calls.
  - Filter locally on `link_flair_text == "Post Game Thread"`.
- **Post-game thread realities (Dec 1–7 sample):**
  - Several threads per game. Users race to post, and the losers get removed with `num_comments == 0`.
  - Some games also get a "big game" or NBA Cup repost (e.g. Hawks–76ers had two threads, with 450 and 322 comments).
  - Titles vary freely ("beat the brakes off", "eviscerate", "The Hospital Philadelphia 76ers", "depleted (18-5)"). Some even have wrong records or teams (a "Thunder (1-0) defeat Lakers (0-1)" thread in December).
  - Rule: drop `num_comments == 0`. Per matched game, keep the thread with the most comments. Match on the two team names plus the score, not the records.
- **Comment tree shape:**
  - The same structure as Reddit's own JSON: `{"data": [{"kind": "t1", "data": {...}}]}`.
  - Nested replies sit in `data.replies.data.children`. `replies` is `""` when a comment has no replies.
  - With `limit=9999` there are **no `more` stubs**. A 450-comment thread came back as 455 comments in one call, so the parser from `example_thread.json` carries over (minus the "load more" handling).
  - Useful fields: `id`, `parent_id` (`t3_` = top-level, `t1_` = reply), `depth`, `body`, `score` (negative values present, down to −97), `controversiality`, `created_utc`, `retrieved_on`, `author` (drop it).
- **Data quality risks:**
  - `controversiality` was **0 on all 455 comments**, including ones with large negative scores, so Arctic Shift may not refresh it. Don't rely on it. Use the sign and size of `score` instead, or check a few threads to confirm.
  - `score`/`num_comments` are 0 or 1 until the archive refreshes (~36h). Only ingest threads older than `MATURITY_HOURS`, and check `retrieved_on - created_utc` if counts look low.
- **Scraping reddit.com directly is not an option:** the `.json` endpoints return 403, and HTML scraping breaks Reddit's User Agreement. Arctic Shift returns the same JSON Reddit would, so there is nothing to gain from it.
- **Verify completeness:** compare the comment count from the tree with the post's `num_comments`, and log big gaps.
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

Built in `code/games_threads.py` (transforms) plus `game_log_step` / `posts_step` / `tree_step` in `pipeline.py`:

1. **Games:** one `nba_api` `LeagueGameLog` call per season (cached daily). It has two rows per game, and `MATCHUP` "PHI vs. DEN" means home, "DEN @ PHI" means away. `GAME_DATE` is in **US Eastern**.
2. **Time window (DECIDED):** for ET game date D, list r/nba posts from **D 16:00 UTC to D+1 16:00 UTC (noon ET to noon ET)**, paginated, and keep `link_flair_text == "Post Game Thread"`. A plain UTC day is wrong: the "Dec 3 UTC" listing held the 11 Dec 2 ET games, because a 7pm ET tip-off is midnight UTC.
3. **Maturity:** a window is fetched and cached only once `now ≥ window end + MATURITY_HOURS`, so ingestion runs about 2 days behind. Before that, `num_comments` is 0 and the duplicate rule below would drop every thread.
4. **Team matching:** find aliases from `data/team_aliases.csv` as whole words, case-sensitive, longest first. The first two distinct teams form an order-free pair key, and threads join to that night's games on it. A team plays once a day, so the pair identifies the game.
5. **Score check:** strip `(records)` from the title, read the final score, and compare it with nba_api's. This catches threads with the wrong teams or score.
6. **Duplicates:** drop `num_comments == 0` (removed race losers). Per game, prefer `score_matches`, then the most comments. Log unmatched threads and games with no thread; never drop them silently.
7. Save `game_id → post_id` in the `threads` table.

The PGT body (`selftext`) also contains both teams' box scores (players, minutes, stats), which is a fallback for rosters if `nba_api` fails.

---

## Mention detection

Built in `code/mentions.py`. Outputs: `mentions`, `comment_sample` and `unlinked_names`.

- **Scope (DECIDED, two tiers):** every player in the league counts, so negativity about Tatum in a Pistons–Knicks thread is recorded. Each mention has an **`in_game`** flag, so analysis can keep, drop or down-weight off-game talk, which leans toward stars and comparisons.
  - **In-game tier** (current rosters of the thread's two teams, from `players.team_id`): full name, last name, **first name** (first names are about a quarter of missed mentions: Luka, Bones, Scoot, Ayo) and nicknames. An alias two of them share is dropped. No per-game box-score step; current rosters also include injured players, whom fans discuss.
  - **League tier** (everyone else): full name, nicknames, and a last name only if no other player has it **and** it isn't any player's first name ("Tatum" yes; "Williams" ×10, "Jordan" no). No first names. `LEAGUE_SKIP_NAMES` (jenkins, simmons, pippen, wade) needs the full name off-game, because those usually mean a coach, Bill Simmons or a retired player. Word-like surnames in `LEAGUE_WORD_NAMES` (castle, ware, fears, small, topic…) need NER to mark a person, but only off-game.
  - If both tiers want an alias, the in-game player gets it ("Brown" in a Celtics game is Jaylen Brown).
- **Aliases** are built in mentions.py itself, not taken from `players.aliases`:
  - each also without periods ("PJ") and suffixes ("Jr.")
  - nicknames from `data/nicknames.csv`, **optional**. Re-run mentions.py after adding some.
  - Auto aliases under 3 letters are skipped. Two-letter all-caps nicknames ("AD", "OG") match case-sensitively.
- **Normalizing:** text and names are lowercased, accents removed ("Jokić" → "jokic"), curly apostrophes straightened, and hyphens turned into spaces. This is done **one character for one character**, so a match's position is the same in the original text and the name can be cut out exactly as written (`matched_text`, the target for the sentiment model).
- **Hugging Face NER (DECIDED):** `dslim/bert-base-NER` (cased, revision pinned), `aggregation_strategy="first"`, cached per thread in `cache/ner/`. Tested on our comments:
  - It's precise ("Love this team" → not a person, "Kevin Love" → person) and finds unknown nicknames (Wemby, Ant, Joker).
  - It **misses every lowercase name** ("maxey cooked"), labels "SGA" as an organization, and can't say *which* player a name means. The uncased variant catches lowercase names but calls "Love this team" a person.
  - So NER **backs up** alias matching rather than replacing it:
    1. Common-word names (`COMMON_WORD_NAMES`: love, young, ball, fall, will, max, …) count only where NER marks a person.
    2. Person spans no alias matched are linked to an **in-game** player by difflib (≥0.85 similarity, ≥5 letters): Embid, Brazille, De Silva, Gianni's. Not off-game: league-wide near-misses were usually someone else ("Cam Johnson" → AJ Johnson, coach Mike Brown → Mikel Brown Jr.).
    3. When NER sees a longer name than the alias inside it ("Miles Turner" vs McBride's first name "Miles"), the whole name wins if it points to someone else. An off-game surname inside a longer name that isn't that player ("Bill Simmons", "Jeff Peterson", "Mike Tyson") is dropped, unless the longer name is a near-miss of the player's own ("Jason Tatum").
    4. Everything else goes to `unlinked_names`, the nickname to-do list.
- **First results (14 games, 2,396 comments):** 33% of comments name a player (25% with full and last names only). 1,152 mentions; 72% of naming comments name one player, 20% two. The top unlinked names are Wemby, Ant, Hali, Joker, AJ and TJ (nicknames); Finch, Adelman and Malone (coaches); and Giannis, Brunson and Luka (other teams).
  - With the league tier: 35% of comments, 1,247 mentions (1,151 in-game, 96 off-game). Top off-game names are Brunson 10, Maxey 7, Harden 4, Curry 4 and Jokić 3. Off-game first-name references (Giannis, Luka, Cade) need nicknames.csv entries.
- Known misses: pronouns ("he") and nicknames not yet in the CSV. Report these in the gap analysis.
- **Comment sample (DECIDED):** fetch and cache the *whole* tree (still one call), then per thread keep the **top `COMMENTS_PER_GAME` = 50 comments that name a player, ranked by `abs(score)`** (`games_threads.top_comments`).
  - Filter first, then rank, so every game contributes the same number of comments.
  - `abs(score)` keeps heavily downvoted takes too. Ranking by raw score would favour agreeable (usually positive) comments and push sentiment upward.
  - Why 50: sentiment runs locally, so there's no API cap. The limit is CPU time and balance across games. 50 × ~1,230 games is about 60k comments, or ~75k (comment, player) pairs, roughly 1–2 hours of CPU scoring for a full season. Raise it later without refetching anything.
  - Weighting uses `score` only (net upvotes − downvotes). `controversiality` is dropped (always 0 in Arctic Shift).

---

## Sentiment (DECIDED: local Hugging Face models)

### Primary: aspect-based model, run locally
- **`yangheng/deberta-v3-base-absa-v1.1`** via `transformers.pipeline`: input (comment text, target player name as written in the comment) → negative/neutral/positive with probabilities.
- Distribution = `p_neg, p_neu, p_pos`, summarized as `P(pos) − P(neg)` → continuous −1..+1.
- One inference per (comment, player) pair, so a comment that mentions two players gets two separate scores.
- **Built in `code/sentiment.py`** (scores every pair in `comment_sample`; model in `models.score_aspects`; cache in `pipeline.sentiment_step`). Revision pinned to `10c9dff`.
  - Comments longer than `SENTIMENT_CONTEXT_CHARS` (1200) are cut to the window centred on the mention.
  - `label` = the most likely of the three classes.
  - Per player: `mean_distribution`, plus `weighted_distribution = Σ(score·distribution) / Σ|score|`. A downvoted comment counts against its own opinion ("Embiid is washed" at −50 pushes Embiid up). Players whose comments all have score 0 get NA.
  - First run: 634 pairs in ~2.5 min on CPU (~40 s of that is loading the model). 252 negative, 232 positive, 150 neutral.
  - Spot-checking Jokić (20 negative of 29) showed mostly correct reads of a bad game. Misses: criticism of the coach landing on the player ("39 mins for Jokic in a blowout! Insanity") and slang ("Jokic is a cone").
- **Postponed to focus on finishing:** sarcasm flag (`cardiffnlp/twitter-roberta-base-irony`) and the hand-labeled accuracy check below.
- Run **locally**, not through Hugging Face's hosted Inference API (that brings rate limits and a token back).
- Pin the model revision in `settings.py` for reproducibility. The first run downloads a few hundred MB; say so in the README.
- CPU-only torch is fine: roughly tens of pairs/second with batching, so a season-to-date backfill takes an hour or two, done once.
- **Cache results** keyed by `(comment_id, player_id, model, revision)`, saved one file per thread under `cache/sentiment/` (see Storage). Inference is now the slow step; never redo it.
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

## Player value data (DECIDED: season-level PER, WS, VORP in total_value; net rating extracted for display)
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
- **`total_value` (DECIDED):** the mean of the z-scores of **PER, WS and VORP** (`teams_players.VALUE_STATS`, `add_total_value`). Net rating is still extracted, stored in `player_stats`, and shown on the dashboard, but it is **not** averaged in.
  - Tried on 2026-12-14: raw net rating correlates 0.70 with team win %. Adding it pushed total_value's team correlation from 0.36 to 0.50.
  - Team-relative versions tested: player minus team net (r 0.02 with win %), and approximate on/off (r 0.07). Both removed the team effect, but on/off punishes stars' backups. Decision: keep 3 stats. This is worth a mention in the gap analysis. Mean and std come from players with `MIN_MINUTES`+; everyone else gets a missing value. Multiplying `per * ws * vorp` was rejected because two negatives make a positive (WS −0.5 × VORP −0.4 > 0), and early-season VORP ≈ 0 zeroes out everyone.

---

## Pipeline architecture

Same design as assignment 06: **extract steps** call the network and cache raw responses; **transform steps** turn cached JSON into DataFrames and never touch the network. `run.py` runs every step in order. It is safe to re-run: anything already cached or scored is skipped.

**`run.py` (built):**
- Calls each script's `build()` and saves its tables with `settings.write_tables`. The scripts still run on their own too.
- Meant to run about once a day. Missed days are caught up automatically.
- Checks inputs before a subset of steps ("run the `threads` step first").
- Stops at the first failing step, exit code 1, so later steps never run on stale tables.
- Ctrl+C during `threads` keeps the finished nights.
- Fully cached run of Dec 2–3: 6 s end to end.

Each game moves through:

```
SCHEDULED → THREAD_FOUND → MATURE (≥36h after thread) → COMMENTS_FETCHED
          → MENTIONS_LINKED → SCORED → AGGREGATED
```

### Time alignment and backfill (DECIDED)
- Value data (nba_api, BBRef) is a season-to-date snapshot that one request refreshes. Reddit data has to be fetched night by night. So the Reddit side is **backfilled to cover the whole season so far** (opening night 2026-10-20 onward, ~51 nights), then topped up daily. The comparison is season-to-date vs. season-to-date.
- `python code/games_threads.py` with no dates covers opening night through the latest night with games. The first run takes hours because of Arctic Shift rate limits; later runs only fetch new mature nights.
- **Stop/restart safe:**
  - Every night's posts and every thread's tree are cached the moment they arrive, so a restart skips them.
  - Cache files are written to a `.tmp` file and renamed, so an interrupted write never leaves a half-written file behind.
  - An Arctic Shift `{"error": ...}` body raises instead of being cached.
  - A failed night or thread is reported and retried on the next run.
  - Ctrl+C still writes tables for the nights finished so far.
  - mentions.py (NER per thread) and sentiment.py (per-thread files that grow) resume the same way.
- Expected lag: stats run through yesterday; Reddit through about 2 days ago (36h maturity). Show both as-of dates in `player_summary` and on the dashboard.

### Storage (DECIDED: files, not SQLite)
- Raw responses: `cache/` as JSON/HTML, one file per call:
  - `cache/arctic/posts_<date>.json`
  - `cache/arctic/tree_<post_id>.json`
  - `cache/nba/...`
  - `cache/bbref/advanced_<year>_<date>.html`
  - `cache/portal/...`
- **NER output: `cache/ner/<post_id>_ner_<revision[:7]>.parquet`, one file per thread** (`pipeline.ner_step`). The same pattern as sentiment below, already in use.
- **Model output: `cache/sentiment/<post_id>_absa_<revision[:7]>.parquet`, one file per thread** (`pipeline.sentiment_step`).
  - Scoring is the slow step, so it can't be redone on every rebuild. Each file is keyed by (comment_id, player_id, matched_text). On a re-run only pairs not already in the file are scored and appended, so new threads or new nicknames cost only the new pairs. The transform step combines the files with `pd.concat`.
  - Parquet files can't be appended to. One file per thread is what lets new threads be added without rewriting old ones.
  - `model_label` is a short name set in `settings.py` (e.g. `absa`, `irony`), because Hugging Face model names contain `/`.
  - `revision` must be a pinned commit hash, not `main`, before scoring at scale. Otherwise the file name doesn't say which model version produced the scores. Changing the label or revision means new files, so old and new scores never mix.
- Tables: `output/*.parquet`. Every table is rebuilt from `cache/` (raw responses + cached model output), so outputs are always reproducible.
  - Comments and mentions are cheap transforms, so they're rebuilt in full from the cached comment trees each run. If that gets slow, use the same one-file-per-thread pattern.
  - `games` — game_id, date, home/away team IDs, final score, status
  - `threads` — game_id, post_id, title, num_comments, discovered_at
  - `comments` — comment_id, post_id, parent_id, depth, body, score, created_utc (no author)
  - `rosters` — game_id, player_id, team_id, minutes
  - `mentions` — comment_id, post_id, player_id, matched_text, start, end, method (alias/ner), in_game
  - `comment_sample` — comments columns + n_players; the top 50 per thread that name a player, by abs(score)
  - `unlinked_names` — name, comments (people NER found that no roster name matches)
  - `sentiment` — comment_id, post_id, game_id, game_date, player_id, matched_text, in_game, score, n_players, p_neg, p_neu, p_pos, distribution (P(pos) − P(neg)), label
  - `player_sentiment` — player_id, full_name, team_id, mentions, in_game_mentions, games, positive, neutral, negative, score (sum), mean_distribution, weighted_distribution
  - `player_season_value` — player_id, season, snapshot_date, games, minutes, per, ws, vorp, net_rating
  - `players` — player_id (NBA), bbref_id, name, current team
  - `player_summary` — the final per-player table the dashboard reads: team, value stats, sentiment totals, value_z, sentiment_z, sentiment_residual, verdict, rank, attention_residual, attention_verdict, sentiment_through, stats_as_of
  - `player_daily` — player_id, full_name, game_date + the player_sentiment totals for that night
- SQLite is the documented next step if the data outgrows files (gap analysis material).

### Aggregation (built in `code/analysis.py`)
- Season vs. season: `player_sentiment` (all fetched nights) against `player_stats` (season-to-date snapshot, `stats_as_of`).
- Eligible: `MIN_MINUTES` (200) played, so `total_value` exists, and `MIN_MENTIONS` (5) sampled mentions.
- `value_z` and `sentiment_z` (of `SENTIMENT_METRIC`, default `weighted_distribution`) are z-scores among eligible players.
- **Verdict = the direct gap (DECIDED):** `sentiment_gap = sentiment_z − value_z`. The question is the outliers at the extremes, not whether sentiment tracks value. Verdict when the gap is beyond ±`VERDICT_CUTOFF` of its own standard deviation; `rank` 1 = most negative gap. The same with z(log mentions) → `attention_gap`, `attention_verdict`.
- `sentiment_residual` (distance from a `numpy.polyfit` line) is kept only for the scatter chart's trend line.
- `headshot_url`, `logo_url`: NBA.com images (`cdn.nba.com/headshots/nba/latest/260x190/{player_id}.png`, `cdn.nba.com/logos/nba/{team_id}/global/L/logo.svg`), linked, never downloaded or committed. Unknown IDs return a silhouette.
- `player_daily`: per (player, game_date) totals for the trend chart. Nights without mentions have no row.
- **Shrinkage: on hold** unless, after the backfill, the verdict extremes are dominated by players just over the mention cutoff.
- Why not the residual: with 14 games the fitted slope was ~0.08, so the residual was just raw sentiment and high-value, well-liked players (Avdija) came out "overrated". With the gap, Avdija is fair, and the underrated end is Jokić, Murray, Brunson, Giannis and Luka.
- No team-level aggregation and no prior-season comparison (out of scope).

### Dashboard (built: `code/dashboard.py` + `code/underrated/charts.py`)
- Streamlit + Plotly, reading `player_summary` and `player_daily` (cached with `st.cache_data`). `streamlit run code/dashboard.py`
- Filters in one row: sentiment/attention, teams, minimum mentions. They narrow the view; verdicts stay relative to all eligible players.
- **Overview tab:** `value_scatter` (diagonal = gap 0, gray fair band, outliers named, top-3 headshots, optional trend line), `gap_leaderboard`, `label_breakdown`, and a sortable table with headshots.
- **Player tab:** headshot, logo, stat line, verdict, `player_trend` (dots per night + 5-night rolling average), label mix.
- Colors: orange = underrated, aqua = overrated, gray = fair. Comment labels are red / gray / blue. Verdicts are always named (legend, labels, hover).
- No raw comment text is shown (aggregates only).
- Chart functions take DataFrames and return figures (tests in `tests/test_charts.py`). Kaleido was installed locally only to render PNGs for checking; it's not a project dependency.

---

## Repository layout

```
code/
  underrated/          the pipeline package
    settings.py        paths, URLs, model names, key loader, cache_path()
    apicalls.py        one function per external endpoint; no loops, no caching
    pipeline.py        cached extract steps only (check cache → call apicalls → save raw)
    models.py          one function per local HF model (NER, aspect sentiment); no caching
    charts.py          Plotly figures for the dashboard
  teams_players.py     transforms: players, aliases, team IDs, value stats (PER/WS/VORP,
                       net rating), total_value, team records
  games_threads.py     transforms: games, post-game thread matching, comment flattening,
                       top_comments sampling; `--start/--end` ET dates
  mentions.py          transforms: aliases, normalizing, NER-backed mention matching,
                       comment_sample (top 50 by abs(score)), unlinked_names
  sentiment.py         transforms: (comment, player) pairs, distribution + label,
                       player_sentiment counts and score-weighted distribution
  analysis.py          transforms: eligibility, z-scores, polyfit residuals, verdicts,
                       attention, player_daily -> player_summary, player_daily
  run.py               end-to-end run (the Video 1 demo): players -> threads -> mentions ->
                       sentiment -> analysis; --steps subset, --start/--end for threads
  dashboard.py         Streamlit app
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
