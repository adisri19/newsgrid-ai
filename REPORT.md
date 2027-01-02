# NewsGrid AI — Assignment Report (Draft for Review & Rewrite)

> **Draft note:** This one-page summary is a draft written from the measured runs as of 2 Jan 2027 (`final` puzzles pending `2027-01-02` UTC completion at `05:30 IST` Sunday). Review and rewrite in your own voice before submission.

## 1. Key Engineering Choices & Rejected Options

- **News source (`NewsSource` + Wikipedia + Pageviews):** Swapped out the Guardian scraper after reading the Guardian Open Platform terms, which prohibit sending API content to ML/AI models without a commercial license. Replaced it with Wikipedia `Portal:Current_events`, dated 2026–2027 sports/entertainment pages (excluding professional wrestling unless a day has `< 5` sports items), historical revisions fetched strictly as of `23:59:59Z` on the news date, and 30-day pre-date Wikimedia Pageviews as a ranking signal. Rejected a hard `200` views/day cutoff after observing it dropped `2026-12-04` entertainment down to 1 item; ranking preserves coverage while favoring well-known subjects.
- **Model & cache layer (`gemini-3.1-flash-lite`):** Switched from `gemini-3.5-flash` (60s timeouts) and `gemini-3.5-flash-lite` (exhausted `500` RPD Free Tier quota) to `gemini-3.1-flash-lite` with strict JSON schemas, `maxOutputTokens=8192`, retry temperature bump (`+0.15/attempt` to break `temperature=0.0` loops), and SHA-256 request caching saved into `artifacts/llm_cache/` for zero-cost offline replay (`replay.py`).
- **Headline vs. full-text separation & strict grounding:** Generated `<= 10`-word headlines from each dated entry alone so everyone sees short headlines while each persona sees full dated text (`event_text` + same-year dated revision sentences) only in its own area. Stripped infoboxes, tables, and `field = value` text before extraction after catching `2020`/`2024` trivia leaks (`OMAN`, `YOON`, `GRAMMY`). The judge gets `news_date` and hard-rejects only factual errors, wrong dates/years, ambiguity, and answer leaks while ranking dull/niche clues lower.
- **Date split & January sports sources:** Replaced thin weekday dates in `dev` (`Dec 1, 2, 5` → `Dec 6, 14, 16`) and `eval` (`Dec 8, 9` → `Dec 17, 18`), and replaced `final` dates `Dec 30` (`1` entertainment) and `Jan 1` (`2` verified sports after URL collisions) with unused `Dec 26` (`4/7/22`) and `Dec 27` (`5/9/25`), keeping `Jan 2` (day before the `Jan 3` submission). Added January winter-sports Wikipedia pages (`FIS_Cross-Country_World_Cup`, `FIS_Ski_Jumping_World_Cup`, `Biathlon_World_Cup`, `Tour_de_Ski`) so `2027-01-02` has sufficient sports entries (`5` sports, `3` entertainment, `6` current affairs), with offline `train` replay verified identical (`0` LLM calls).

## 2. What the Creator Learned & Whether It Improved

Starting from `v0` (`open_slots = 1/1/0`, `0` lessons), 5 training rounds (`2026-12-19`–`23`, `339` API calls) produced `v5` (`open_slots = 1/1/0`) with 4 evidenced lessons:

- `L1` (`train-1`, `[6, 6, 4]`): Add accessible hints/cross-references for niche proper nouns (`White studio` / `SMDE` / `CONNOR` misses).
- `L2` (`train-3`, `[5, 5, 4]`): Avoid transient anime production credits and obscure mid-December results.
- `L3` (`train-4`, `[8, 8, 8]`): Avoid hyper-specific single-match statistics.
- `L4` (`train-5`, `[7, 6, 7]`): Avoid localized wrestling tag-team rosters.

Held-out evaluation (`2026-12-17` and `2026-12-18`, 2 repeats per date, `12` plays per policy — reduced from `4` dates × `3` repeats + ablation to fit the `500` RPD Free Tier cap while reserving quota for `final`) showed **no measurable improvement**: `v5` reached `5–6` on `3/12` (`25.0%`, mean distance `0.83 ± 0.55`) versus `v0` `4/12` (`33.3%`, mean distance `0.92 ± 0.76`), keeping `open_slots = 1/1/0` with lessons that pushed `sports_fan` to `7.00 ± 0.00`, `entertainment_fan` to `7.00 ± 0.71`, and `current_affairs_fan` to `6.25 ± 0.83` (eliminating `< 5` misses under `v5` vs. `4/8` floor under `v0`, without improving target hit rate). An experimental `v2` branch (`v2-difficulty-control`) with adjustable `inside_difficulty` (`1–3`), a one-step controller, and directional lessons was also tried, but was stopped by the `500` RPD free quota after two rounds (`[6, 8, 7]` and `[7, 7, 6]`), so it proves nothing yet; the submission stays on frozen `v1` (`v5`).

## 3. How the Simulated Player Differs from a Real Person

1. **Bounded memory, zero external priors vs. human knowledge:** The player starts every puzzle fresh and sees only the day's headlines plus full dated text in its own area, yet `gemini-3.1-flash-lite` still brings broad pretrained world knowledge (solving `7/8` sports/entertainment clues even without reading those articles, e.g., `DRONES`, `SABAH`, `JHUMPA`), whereas a human might miss foreign news outside their beat or know a pop star without reading any article.
2. **Greedy single-turn search & literal pattern adherence:** The player scores one clue per turn and waits for crossing letters before retrying, but has no intuition for multi-clue global consistency or crossword wordplay tropes.
3. **Deterministic stop limits:** Real solvers rarely abandon a near-complete puzzle mechanically on a fixed consecutive-miss counter (`3`/`4`/`6`).
