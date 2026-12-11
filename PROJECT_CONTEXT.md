# Who's Underrated? — NBA Fan Sentiment vs. Player Value

Class data-pipeline project. Measure how r/nba fans talk about players in post-game threads (how much and how positively), and compare that with each player's actual on-court value. Players whose fan sentiment falls well short of their value are "underrated."

This file is the project context: decisions already made, constraints, and open questions. Read it before writing code.

---

## Goal

- **Input:** r/nba post-game thread (PGT) comments for the 2026-27 NBA season, ingested continuously as games are played.
- **Per player, track:**
  - **Popularity:** number of mentions.
  - **Sentiment:** per-player score on a −2..+2 scale. Binary positive/negative is the sign of the score. A finer rating may come later.
  - **Crowd agreement:** comment `score` (net upvotes) as a weight, how upvoted positive vs. negative comments about the player are, and the `controversiality` flag.
- **Compare against value (DECIDED):** season-level **PER, WS, VORP, and net rating**.
  - Current season: season-to-date values.
  - Previous seasons: full-season values.
- **Output:** a season-level tracker (season-to-date for the current season). "Underrated" = negative residual when sentiment/popularity is regressed on value.
- **Scope:** each team's top 8 players by minutes, recomputed on a rolling basis and keyed by player, not team, so trades are handled.

### Scale facts
- About 1,230 regular-season games, so about 1,230 PGTs (one thread covers both teams). About 7–8 games/day averaged over the season.
- A PGT has hundreds to a few thousand comments, so about 5k–15k new comments/day.
- API cost scales with comments, not player-games.

---

## Hard constraints (already researched — don't re-litigate)

### Reddit access
- **Official Reddit API: unavailable.** Self-service app creation closed Nov 2025, new access requests stopped Oct 31 2026, and public API access is scheduled to close March 2027. Do not try to register an app.
- **Unauthenticated `.json` endpoints return 403** (since ~May 30 2026). Do not build on them.
- **Never** put a logged-in browser session cookie into a script, and never create extra accounts. Both break Reddit's terms.
- Reddit only exposes a net `score` for comments. Separate up/down counts are not available (`downs` is always 0). Use `score` + `controversiality`.

### Data source: Arctic Shift (PENDING INSTRUCTOR APPROVAL)
- Community-run Reddit archive: `https://arctic-shift.photon-reddit.com` (docs: github.com/ArthurHeitmann/arctic_shift). No key, no login.
- Useful endpoints (**verify parameter names against the docs before relying on them**):
  - `/api/posts/search` — subreddit, title, after/before, limit, fields
  - `/api/comments/tree?link_id=<post_id>` — full comment tree for a post (up to ~25k comments, so one call per game)
  - `/api/posts/ids`, `/api/comments/ids` — lookup by ID
- Data is captured with a delay so scores settle (~36h per its docs), which suits our T+24–48h maturity window.
- **Caveats:** one-person project with no uptime guarantees. Its standing under Reddit's terms is a gray area, and live ingestion may stop when Reddit's API closes in March 2027.
  - Cache every raw response; never fetch the same thing twice.
  - Rate-limit politely, with a delay between calls.
  - Check the status page on failures.
  - Pick an analysis cutoff date in case new data stops.
- **Fallback if not approved:** analyze a past season from a fixed historical dataset (Arctic Shift monthly dumps or an existing r/nba dataset). The same pipeline is replayed over historical games.

### Ethics / data handling
- Non-commercial academic use only.
- Do **not** store or send usernames. They're not needed.
- Publish aggregates only, never raw comment dumps.
- Document the data source, its access date, and its gray-area status in the write-up.

---

## Thread discovery

Post URLs look like `/r/nba/comments/<post_id>/<slug>/`. Only `post_id` matters; the slug is decorative.

1. Search Arctic Shift posts in r/nba with titles containing "Post Game Thread", in a window from game date to game date + 1 day, **in UTC** (late West Coast games end after midnight UTC).
2. Regex-parse both team names from titles like `[Post Game Thread] The Washington Wizards (8-15) defeat/fall to the ...`. Map names to team IDs via an alias table ("Wizards", "Washington Wizards", "WAS").
   - Before writing the regex, pull a week of real titles and look at all the variants: defeat/beat, OT notes, NBA Cup wording, etc.
3. Match each thread to a game from `nba_api` by date and both teams. The join key is the matched game, not the URL.
4. Edge cases:
   - Duplicate threads → keep the one with the most comments and log the rest.
   - No thread → mark missing and retry the next day.
   - Unparseable title → log for manual review; never drop silently.
5. Persist `game_id → post_id` in `threads`.

---

## Sentiment: school's Azure AI Foundry LLM endpoint (primary)

```
POST /api/azure/foundry/generate
```
- Single-shot generation; returns only the generated text.
- Models: `gpt-6-luna` (default), `gpt-5-nano`, `claude-haiku-5-5`.
- **These are reasoning models: thinking counts toward `max_tokens`.** A small `max_tokens` returns an empty answer. Start around 8000, and log response lengths.
- No temperature setting.
- Server-side cache: 1 day, shared, and only identical requests hit it. A hit doesn't count toward the daily limit. `cache=false` forces a fresh answer; leave it at the default.
- Daily limit is about 250 requests/day. **OPEN QUESTION:** does it count requests or tokens? That decides batch size.
- **OPEN QUESTION:** exact request body fields and auth — get them from the course docs.

### Approach
- **Batch 30–50 comments per request, grouped by game,** so the game context is sent once per batch.
- The prompt includes:
  - the final score
  - tracked players for both teams with canonical names and **NBA player IDs**, with an instruction to use only those IDs (the model handles nicknames like SGA, Joker, Bron, and pronouns)
  - stat lines, which help it catch sarcasm
  - comments with short IDs (`c1`, `c2`, ...)
  - an instruction to return JSON only
- Output schema:
  ```json
  {"results":[{"c":"c1","p":1628369,"s":2,"sarc":false}]}
  ```
  `s` ∈ {−2..2}; skip comments that refer to no listed player.
- **Validate every response:**
  - strip code fences and parse
  - check every comment ID is accounted for and every player ID is valid
  - re-queue missing or failed items into the next batch
- **Our own cache:** key results by `comment_id + model + prompt_version`. Never re-call for anything already scored. Store the raw response text.

### Secondary / fallback models
- **Free local per-player (aspect-based) model:** `yangheng/deberta-v3-base-absa-v1.1` (text + target player → sentiment). Use it when the daily limit runs out; P(pos) − P(neg) gives a continuous score.
- **`cardiffnlp/twitter-roberta-base-sentiment-latest`** (general) and **`cardiffnlp/twitter-roberta-base-irony`** (sarcasm flag) — free, local.
- **Azure AI Language sentiment API** (the class-provided baseline): up to 10 docs/request, billed per 1,000-char text record, with sentence-level output and `opinionMining=true` for target-level results. Run it on a sample and report it as a comparison baseline. It is scheduled to retire March 31 2029.

### Evaluation (do this early)
- Hand-label 200–300 comments (per-player sentiment + sarcasm).
- Score every candidate against the labels: each LLM model, the local aspect-based model, and Azure sentiment.
- Report overall accuracy, accuracy on sarcastic comments, JSON failure rate, and empty-response rate.
- Pick the primary model based on these results. Sports slang ("cooking", "cooked", "filthy") and sarcasm are known weak spots.

---

## Player value data (DECIDED: season-level PER, WS, VORP, net rating)
- **PER, WS, VORP — Basketball-Reference** season "Advanced" page, e.g. `https://www.basketball-reference.com/leagues/NBA_2027_advanced.html` (2026-27 season).
  - One page covers all players. Parse with `pandas.read_html`.
  - Current season: fetch once a day. Past seasons: fetch once.
  - Sports Reference blocks clients sending more than 20 requests/min, so add a delay and cache the HTML with its fetch date.
  - For traded players, use the combined-season row (`TOT`/`2TM`-style), not the per-team rows.
  - BBRef player IDs are slugs (e.g. `jamesle01`). Store a `bbref_id` alongside the NBA player ID; fill it once by name + team matching and fix accent/suffix mismatches by hand.
- **Net rating — `nba_api`:** `LeagueDashPlayerStats(season=..., measure_type_detailed_defense="Advanced")`. One call per season covers every player. It returns a single combined row for traded players. Rate-limited and often blocks cloud IPs, so run it locally and cache it.
- **`nba_api` is also used for:** the schedule/games list (thread matching) and per-game stat lines, which only serve as LLM prompt context, not as value metrics.
- **Snapshot alignment:** for the current season, store each value snapshot with its date. Compare it against sentiment aggregated through the same date.
- **Metric scales differ:**
  - WS and VORP are cumulative, so they grow with minutes and games.
  - PER and net rating are rates.
  - Pair like with like: totals vs. mention counts, rates vs. sentiment per mention (or per game). Alternatively, control for minutes in the regression.
- **Low-minute instability:** PER and net rating are noisy at low minutes. The top-8-by-minutes scope helps; also set a minimum-minutes threshold.

---

## Pipeline architecture

One idempotent daily job (cron or similar). It must be safe to re-run and resumable after a crash. Each game moves through these states:

```
SCHEDULED → THREAD_FOUND → MATURE (≥24–48h after thread) → COMMENTS_FETCHED
          → MENTIONS_LINKED → SCORED (partial OK) → AGGREGATED
```

### SQLite tables
- `games` — game_id, date, home/away team IDs, final score, status
- `threads` — game_id → post_id, title, num_comments, discovered_at
- `comments` — comment_id (PK), post_id, parent_id, body, score, controversiality, created_utc, captured_at
  - no author field
- `mentions` — comment_id, player_id, (sentence_idx if used)
- `sentiment` — comment_id, player_id, score (−2..2), sarcastic, model, prompt_version, raw_response_ref, scored_at
- `api_budget` — date, service, calls_used
  - enforce the daily cap with a safety margin
- `player_game_stats` — player_id, game_id, minutes, box stats (prompt context only)
- `player_season_value` — player_id, season, snapshot_date, games, minutes, per, ws, vorp, net_rating, source
- `players` — player_id (NBA), bbref_id, canonical name, team (current), aliases
- Raw API responses go to `cache/` on disk, e.g. `cache/threads/<post_id>.json`.

### Budget allocator
- Each day: new games first, then backfill.
- The season started in October, so decide early whether to backfill everything at a lower per-game cap or start the dataset at a fixed date.
- If the endpoint's quota runs out, prioritize player-mentioning comments by |score|. Also deliberately sample low/negative-score comments; otherwise the downvoted takes get lost.

### Aggregation
- Shrink small samples toward the league mean (a Bayesian average) so bench players with few mentions don't dominate.
- Regress sentiment/popularity on value metrics; large negative residuals = underrated.

---

## Conventions
- Python. Secrets in `.env` (add it to `.gitignore` before the first commit); never hardcode keys.
- Every external call goes through one cached, rate-limited wrapper per service.
- Version prompts (`prompt_version`) so results stay comparable.

## Open questions
1. Does the ~250/day limit count requests or tokens?
2. Request body fields and auth for `/api/azure/foundry/generate`.
3. Has the instructor approved Arctic Shift as a data source?
4. Backfill strategy: whole season to date vs. start from a fixed date.
5. Course sample projects (structure/format expectations) — to be provided.

## Suggested first tasks
1. Arctic Shift client with an on-disk cache. Pull a week of r/nba PGT titles and inspect the variants.
2. Thread discovery + matching against the `nba_api` schedule.
3. SQLite schema + comment ingestion for one thread.
4. Hand-label ~200 comments.
5. LLM batching/validation module, then compare models on the labeled set.