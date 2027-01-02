# NewsGrid AI

![Python](https://img.shields.io/badge/python-3.11%2B%20%283.14.6%29-blue)
![Model](https://img.shields.io/badge/model-gemini--3.1--flash--lite-teal)
![Tests](https://img.shields.io/badge/tests-10%2F10_passing-brightgreen)

NewsGrid AI converts one day of openly licensed Wikipedia news into a connected 9×9 eight-word crossword and runs a closed-loop calibration over five days using three isolated `gemini-3.1-flash-lite` persona players targeting `5–6` solved words each. After replacing the Guardian API (whose Open Platform terms forbid ML/LLM use), grounding candidate facts strictly in same-day Wikipedia revisions, adding an LLM judge, and committing `665` deterministic SHA-256-cached responses for offline replay, five rounds of policy updates (`v0` → `v5`) lowered mean held-out distance from the `5–6` band (`0.92` → `0.83`) and eliminated `< 5` collapses, but **did not measurably improve target hit rate** (`4/12` vs. `3/12`) because `v5` returned to `1/1/0` `open_slots` and its four lessons made `inside` clues easier rather than harder; held-out ablation (`final_no_lessons`) and the three `final` puzzles (`2026-12-26`, `2026-12-27`, `2027-01-02`) remain pending the Sunday (`2027-01-03`, after `1:30 PM IST`) daily quota reset.

---

## 2. What This Does and Does Not Do

| Capability | Current Status | Limit |
| --- | --- | --- |
| Turn one day's news into a valid connected 9×9, 8-word crossword | **Working** (`check_puzzle.py` passes on all `10` train/baseline and `8` eval puzzles) | Candidate pool still relies on Wikipedia coverage (`5` verified sports entries on `2027-01-02` only after adding 4 winter-sport pages). |
| Ground answers/facts in `news_date` using historical revisions | **Working** (`rvstart={day}T23:59:59Z`, balanced table/template stripping, judge `about_news_date`) | Entity articles still surface cross-year events if an older-year date sits inside a dated `news_date` sentence (see `COURT` in Section 9). |
| Enforce strict persona information isolation during play | **Working** (`PLAYER_CONFIG_HASH` locked, `packet()` + `public()` tested) | All three personas share `gemini-3.1-flash-lite` weights, so world knowledge leaks `inside` answers without article text. |
| Self-calibrate clue difficulty to `5–6` solves per persona | **Partial** (`v0 → v5` reduced spread `SD 0.76 → 0.55` and `< 5` misses) | Held-out `5–6` share dropped (`4/12 → 3/12`); `open_slots` alone cannot push scores down once lessons make clues clearer. |
| Replay saved training/evaluation deterministically offline | **Working** (`replay.py` verifies `665` cached calls in `0.013s`, `$0` cost) | Requires live Gemini API key (`GEMINI_API_KEY`) for unseen dates (`final-1..3`, ablation). |
| Final 3-puzzle evaluation and `final_no_lessons` ablation | **Not measured** (`final` scheduled after `1:30 PM IST` Sunday `2027-01-03`) | Capped by Gemini Free Tier's `500` requests/day limit (`12` RPM throttle). |

---

## 3. Results First

All numbers below come directly from [`artifacts/eval/evaluation.json`](artifacts/eval/evaluation.json), [`artifacts/train/state.json`](artifacts/train/state.json), and [`scripts/build_readme_tables.py`](scripts/build_readme_tables.py). Missing metrics are explicitly marked `not measured`.

### Initial (`v0`) vs. Final (`v5`) on Held-Out Days (`2026-12-17`, `2026-12-18`, 2 Repeats)

| Policy | Share in 5–6 | Mean Distance ± SD | Sports (Mean ± SD) | Entertainment (Mean ± SD) | Current Affairs (Mean ± SD) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Initial (`v0`) | `4/12` (`33.3%`) | `0.92 ± 0.76` | `6.25 ± 1.48` | `7.00 ± 1.23` | `6.25 ± 0.83` |
| Final (`v5`) | `3/12` (`25.0%`) | `0.83 ± 0.55` | `7.00 ± 0.00` | `7.00 ± 0.71` | `6.25 ± 0.83` |
| Final without lessons (`final_no_lessons`) | not measured | not measured | not measured | not measured | not measured |

> **Honest readout:** `v5` narrowed score variance (`mean_distance` `0.92 → 0.83`, eliminating `4/8` under-band collapses), but **showed no measurable improvement** in hitting the `5–6` band (`3/12` vs. `4/12`) because `v5` converged back to `open_slots = 1/1/0` and averaged `7.00` in both sports and entertainment.

### Training Rounds (`2026-12-19` to `2026-12-23`)

| Round | Date | Actual `[S, E, CA]` | Loss | Initial `[S, E, CA]` | Baseline Loss | `open_slots` (Before → After) | Lesson Added |
| ---: | --- | --- | ---: | --- | ---: | --- | --- |
| 1 | `2026-12-19` | `[6, 6, 4]` | 1 | `[6, 6, 4]` | 1 | `1/1/0` → `2/1/0` | `L1` |
| 2 | `2026-12-20` | `[6, 5, 6]` | 0 | `[6, 8, 4]` | 3 | `2/1/0` → `2/1/0` | — |
| 3 | `2026-12-21` | `[5, 5, 4]` | 1 | `[3, 5, 5]` | 2 | `2/1/0` → `2/2/0` | `L2` |
| 4 | `2026-12-22` | `[8, 8, 8]` | 6 | `[6, 6, 4]` | 1 | `2/2/0` → `2/1/0` | `L3` |
| 5 | `2026-12-23` | `[7, 6, 7]` | 2 | `[5, 6, 5]` | 0 | `2/1/0` → `1/1/0` | `L4` |

- **Training totals:** Actual loss `10` (`8/15` plays in `5–6`); fixed `v0` baseline loss `7` (`10/15` plays in `5–6`).

### Three Final Puzzles (`2026-12-26`, `2026-12-27`, `2027-01-02`)

| Puzzle | Date | Frozen `v5` `[S, E, CA]` | Loss | Initial `v0` `[S, E, CA]` | Baseline Loss | Status |
| --- | --- | --- | ---: | --- | ---: | --- |
| `final-1` | `2026-12-26` | not measured | not measured | not measured | not measured | Pending (`1:30 PM IST` Sunday quota reset) |
| `final-2` | `2026-12-27` | not measured | not measured | not measured | not measured | Pending (`1:30 PM IST` Sunday quota reset) |
| `final-3` | `2027-01-02` | not measured | not measured | not measured | not measured | Pending (`2027-01-02` UTC completion + reset) |

---

## 4. Sample Final Puzzle

`artifacts/final/final-1..3.json` are **not measured** yet (scheduled after `1:30 PM IST` Sunday `2027-01-03`). Below is the frozen `v5` puzzle from held-out evaluation on unseen date `2026-12-17` (`eval-final-2026-12-17-r0` in [`artifacts/eval/evaluation.json`](artifacts/eval/evaluation.json), printed by [`scripts/build_readme_tables.py`](scripts/build_readme_tables.py)):

```text
# # # # # # # # #
# _ _ _ _ _ _ # #
# # # # # # _ # #
# _ # # # # _ # _
# _ _ _ _ _ _ # _
# _ # # _ # _ # _
# _ # _ _ _ # # _
# # # # _ # # # _
# # # _ _ _ _ _ _
```

- **1A** (6): The 181 flying devices seized by Iraqi authorities from a Baghdad warehouse.
- **2D** (5): Kids group that dropped the second part of their Replay project.
- **3D** (4): Format of the match numbered 1577 played in Dominica.
- **4D** (6): First name of the Italian skier who rounded out the top three at Val Gardena.
- **5A** (6): Indian football club that recently parted ways with their head coach.
- **6D** (5): The Malaysian state where seven Filipinos were sentenced in a Lahad Datu court.
- **7A** (3): Network that aired the 75th-anniversary special for a legendary sitcom.
- **8A** (6): The author whose 2008 short story collection inspired the new streaming series.

<details>
<summary>Reveal answers, topics, levels, sources, and plays</summary>

- **1A** `DRONES` (`current_affairs`, `inside`): [Iraqi forces seize drones in Baghdad](https://en.wikipedia.org/wiki/Iraq)
- **2D** `STRAY` (`entertainment`, `open`): [Stray Kids releases new music project](https://en.wikipedia.org/wiki/Stray_Kids)
- **3D** `WODI` (`sports`, `inside`): [Dominica secures victory by thirty-nine runs](https://en.wikipedia.org/wiki/Dominica)
- **4D** `MATTIA` (`sports`, `inside`): [Dominik Paris wins Val Gardena ski race](https://en.wikipedia.org/wiki/Beaver_Creek_Resort)
- **5A** `ODISHA` (`sports`, `open`): [Odisha sacks head coach Purushothaman](https://en.wikipedia.org/wiki/Odisha_FC)
- **6D** `SABAH` (`current_affairs`, `inside`): [Malaysian court sentences seven Filipinos to prison](https://en.wikipedia.org/wiki/Sabah)
- **7A** `CBS` (`entertainment`, `inside`): [CBS airs I Love Lucy anniversary special](https://en.wikipedia.org/wiki/I_Love_Lucy)
- **8A** `JHUMPA` (`entertainment`, `inside`): [Unaccustomed Earth adaptation released](https://en.wikipedia.org/wiki/Unaccustomed_Earth_(TV_series))

Plays: `sports_fan`: **7/8** (`gave_up=False`), `entertainment_fan`: **6/8** (`gave_up=False`), `current_affairs_fan`: **5/8** (`gave_up=False`).

</details>

---

## 5. Quick Start

### Offline Verification from a Fresh Clone (Zero API Key Needed)

NewsGrid AI uses only the Python standard library (`Python 3.11+`; verified on `Python 3.14.6`), with zero external PyPI packages (`pip install` not needed). Every command and output below was executed directly inside a fresh clone:

```sh
git clone https://github.com/adisri19/newsgrid-ai.git
cd newsgrid-ai
python3 -m unittest -v
python3 replay.py
python3 check_puzzle.py artifacts/train/train-*.json
```

Real output observed from a fresh clone (`Python 3.14.6`, zero `.env` or `.cache` present):

```text
test_leak_across_word_boundaries (test_newsgrid.Tests.test_leak_across_word_boundaries) ... ok
test_learn_in_range_and_nudges (test_newsgrid.Tests.test_learn_in_range_and_nudges) ... ok
test_llm_offline_cache_replay (test_newsgrid.Tests.test_llm_offline_cache_replay) ... ok
test_placement (test_newsgrid.Tests.test_placement) ... ok
test_player_config_hash_asserted (test_newsgrid.Tests.test_player_config_hash_asserted) ... ok
test_projection_and_isolation (test_newsgrid.Tests.test_projection_and_isolation) ... ok
test_reject_oman_yoon_grammy_sentences (test_newsgrid.Tests.test_reject_oman_yoon_grammy_sentences) ... ok
test_reset_and_retry_only_after_letter_change (test_newsgrid.Tests.test_reset_and_retry_only_after_letter_change) ... ok
test_stops_and_empty_miss (test_newsgrid.Tests.test_stops_and_empty_miss) ... ok
test_verify_candidate_full_sentence_and_answer_inside (test_newsgrid.Tests.test_verify_candidate_full_sentence_and_answer_inside) ... ok

----------------------------------------------------------------------
Ran 10 tests in 0.003s

OK
train
# Calibration results

Scores follow sports, entertainment, current affairs. Loss sums distances to 5–6. Open counts open-level slots in that same order.

|Date|Scores|Loss|Initial policy scores|Initial loss|Open before|Open after|Lessons|
|---|---|---|---|---|---|---|---|
|2026-12-19|[6, 6, 4]|1|[6, 6, 4]|1|1/1/0|2/1/0|1|
|2026-12-20|[6, 5, 6]|0|[6, 8, 4]|3|2/1/0|2/1/0|1|
|2026-12-21|[5, 5, 4]|1|[3, 5, 5]|2|2/1/0|2/2/0|2|
|2026-12-22|[8, 8, 8]|6|[6, 6, 4]|1|2/2/0|2/1/0|3|
|2026-12-23|[7, 6, 7]|2|[5, 6, 5]|0|2/1/0|1/1/0|4|

Actual total loss 10, in band 8/15.

Baseline total loss 7, in band 10/15.

final: pending (scheduled after 2027-01-02 completes at 05:30 IST Sunday)
eval
# Held-out Evaluation

Dates: 2026-12-17, 2026-12-18 (2 repeats per date, 4 puzzles per policy).

| Policy | Share in 5-6 | Mean distance (spread) | Sports (mean +/- sd) | Entertainment (mean +/- sd) | Current affairs (mean +/- sd) |
| --- | ---: | ---: | ---: | ---: | ---: |
| initial | 4/12 (33.3%) | 0.92 +/- 0.76 | 6.25 +/- 1.48 | 7.00 +/- 1.23 | 6.25 +/- 0.83 |
| final | 3/12 (25.0%) | 0.83 +/- 0.55 | 7.00 +/- 0.00 | 7.00 +/- 0.71 | 6.25 +/- 0.83 |

PASS artifacts/train/train-1.json
PASS artifacts/train/train-2.json
PASS artifacts/train/train-3.json
PASS artifacts/train/train-4.json
PASS artifacts/train/train-5.json
```

*(Also run `python3 scripts/build_readme_tables.py` to regenerate Markdown tables and cached token/cost metrics.)*

### Live Run (Requires `GEMINI_API_KEY`)

Store `GEMINI_API_KEY=...` in a git-ignored `.env` file (never print or commit it). Responses cache automatically by SHA-256 hash into `.cache/llm/` and [`artifacts/llm_cache/`](artifacts/llm_cache/):

```sh
python3 -m newsgrid one --date 2026-12-04 --out runs/dev
python3 -m newsgrid train --out runs/train
python3 -m newsgrid evaluate --dates 2026-12-17 2026-12-18 --checkpoint runs/train/state.json --out runs/eval --repeats 2
python3 -m newsgrid final --checkpoint artifacts/train/state.json --out artifacts/final
python3 check_puzzle.py artifacts/final/final-*.json
```

**Measured API usage (`artifacts/llm_cache/`):** `665` cached calls totaling `947,441` prompt tokens and `300,018` output tokens (`$0.00` spent on Gemini Free Tier; `~$0.69` equivalent at `$0.25/1M` input and `$1.50/1M` output). Notice `final` checks `checkpoint["code"] == current_code`, `5` training rounds, and `SUBMISSION_DATE - 1d in final_dates` before generating.

---

## 6. Architecture

### System Flowchart (Offline vs. Live Paths)

```mermaid
flowchart TD
    subgraph LiveRun["Live Pipeline (Gemini API + Wikimedia APIs)"]
        W["Wikipedia & Pageviews APIs"] -->|"rvstart at or before 23:59:59Z"| N["newsgrid/news.py"]
        N -->|"Headlines + dated body"| C["newsgrid/creator.py"]
        P["artifacts/train/policy.json"] -->|"open_slots & lessons"| C
        C -->|"Candidate answers + draft clues"| J["newsgrid/judge.py"]
        J -->|"Approved clue pool"| G["newsgrid/grid.py"]
        G -->|"8-word 9x9 puzzle"| GM["newsgrid/game.py"]
        GM -->|"Eligible clues + reading packet"| PL["newsgrid/player.py"]
        PL -->|"1 guess per turn"| GM
        GM -->|"Recorded plays"| L["newsgrid/learn.py"]
        L -->|"Updated policy + diff"| P
        C -->|"LLM JSON via cache_key"| LLM["newsgrid/llm.py"]
        J -->|"LLM JSON via cache_key"| LLM
        PL -->|"LLM JSON via cache_key"| LLM
        L -->|"LLM JSON via cache_key"| LLM
    end

    subgraph OfflineAudit["Offline Verification & Replay (NEWSGRID_OFFLINE=1)"]
        LLM -->|"Commit response hashes"| LC["artifacts/llm_cache/"]
        GM -->|"Save puzzles & states"| AR["artifacts/train & artifacts/eval"]
        LC --> RP["replay.py"]
        AR --> RP
        RP -->|"check() & validate_history()"| CHK["check_puzzle.py & __main__.py"]
        PL -->|"assert_player_unchanged()"| H["PLAYER_CONFIG_HASH"]
        AR --> TBL["scripts/build_readme_tables.py"]
    end
```

### Sequence Diagram of One Training Round

```mermaid
sequenceDiagram
    participant Main as newsgrid/__main__.py
    participant News as newsgrid/news.py
    participant Creator as newsgrid/creator.py
    participant Judge as newsgrid/judge.py
    participant Grid as newsgrid/grid.py
    participant Game as newsgrid/game.py
    participant Player as newsgrid/player.py
    participant Learn as newsgrid/learn.py

    Main->>News: load(day) via WikipediaNewsSource
    News-->>Main: Ranked dated docs + max 10-word headlines
    Main->>Creator: candidates(docs, policy)
    Creator->>Creator: propose_candidates() + _verify_candidate()
    Creator->>Creator: write_clues(selected, lessons)
    Creator->>Judge: judge_clues(drafted, news_date)
    Judge-->>Creator: Approved + rejected (replace via reserve)
    Main->>Grid: build(pool, plan(policy))
    Grid-->>Main: Connected 9x9 grid + 8 unique-URL words
    loop For sports_fan, entertainment_fan, current_affairs_fan
        Main->>Game: play(words, docs, persona)
        Game->>Player: packet() + public() only
        Player-->>Game: choose(eligible, reading) returns guess and word_id
        Game->>Game: Reveal letters on hit and track misses vs LIMIT
    end
    Main->>Learn: learn(policy, puzzle)
    Learn-->>Main: measure_round() + nudge_numbers() + next policy version
```

### Agent Visibility & Information Boundaries

```mermaid
flowchart LR
    D["Full Dated News Docs"] -->|"body + headlines"| CR["Creator (creator.py)"]
    D -->|"supporting_sentence + headline + news_date"| JG["Judge (judge.py)"]
    D -->|"All headlines + own-area body only"| PK["Game Packet (game.packet)"]
    PZ["Puzzle Grid & Words"] -->|"id, dir, row, col, length, pattern, clue only"| PB["Public View (game.public)"]
    PK --> PL["Player (player.py)"]
    PB --> PL
    PZ -->|"No answers, topics, levels, URLs, or policy"| NO["Blocked from Player"]
```

| Agent / Module | Can Read | Cannot Read | Enforced / Verified By |
| --- | --- | --- | --- |
| Creator (`creator.py`) | Dated docs (`event_text`, historical `body`, `title`), `policy.json`, `lessons` | Player guesses during generation (never pre-tests), future revisions, held-out/final dates | `_verify_candidate`, `_clue_has_leak`, `run()` date/checkpoint checks in [`newsgrid/__main__.py`](newsgrid/__main__.py) |
| Judge (`judge.py`) | Drafted clue, `answer`, `topic`, `level`, `title`, `supporting_sentence`, `news_date` | Player prompt/attempts, `policy.json` | `test_reject_oman_yoon_grammy_sentences` in [`test_newsgrid.py`](test_newsgrid.py) |
| Player (`player.py`, `game.py`) | `id`, `direction`, `row`, `col`, `length`, confirmed `pattern`, `clue`, all headlines, own topic's `body` | `answer`, `topic`, `level`, `source.url`, `policy.json`, other topics' `body`, prior puzzles | `test_projection_and_isolation`, `test_player_config_hash_asserted`, `test_reset_and_retry_only_after_letter_change` in [`test_newsgrid.py`](test_newsgrid.py) |

---

## 7. How Each Part Works

- **News ([`newsgrid/news.py`](newsgrid/news.py)):** Exposes abstract [`NewsSource`](newsgrid/news.py) implemented by [`WikipediaNewsSource`](newsgrid/news.py). [`_parse_portal_day`](newsgrid/news.py) and [`_parse_topic_page_day`](newsgrid/news.py) pull day-specific events from `Portal:Current_events` and year/season topic pages (`_topic_pages_for_day`, using `<year>_in_professional_wrestling` only when sports has `< 5` entries). [`_fetch_revision_as_of`](newsgrid/news.py) queries Wikipedia `rvstart={day}T23:59:59Z`, strips templates (`_strip_templates`), tables (`_strip_tables`), and `field = value` lines (`_has_field_value`), and keeps only sentences matching the exact month/day and news year (`_is_clean_dated_sentence`, `_is_year_article_mismatch`). [`_fetch_pageviews_before`](newsgrid/news.py) computes 30-day pre-date daily average views (`PAGEVIEW_WINDOW_DAYS = 30`) strictly for sorting (`is_disaster` false first, then higher views), and [`_generate_headlines`](newsgrid/news.py) creates cached 4–10 word headlines per entry.
- **Model Layer ([`newsgrid/llm.py`](newsgrid/llm.py)):** [`generate_json`](newsgrid/llm.py) calls `gemini-3.1-flash-lite` with JSON schemas (`maxOutputTokens=8192`), rate-limits calls (`_throttle` at `LLM_RPM_LIMIT = 12`), retries transient errors up to `LLM_MAX_RETRIES = 3` (`+0.15 * attempt` temperature bump), fast-fails daily quota errors (`PerDay`), and hashes `(model, system, prompt, schema, temperature, repeat)` via [`cache_key`](newsgrid/llm.py) into `.cache/llm/` and [`artifacts/llm_cache/`](artifacts/llm_cache/).
- **Creator ([`newsgrid/creator.py`](newsgrid/creator.py)):** [`propose_candidates`](newsgrid/creator.py) selects up to `12` docs per topic (`_select_docs_for_topic`) and extracts 3–9 letter uppercase answers (`DULL_ANSWERS` rejected) plus an open-only extraction pass if `< 5` open URLs appear. [`_verify_candidate`](newsgrid/creator.py) enforces exact `supporting_sentence` containment in `body`, word-boundary presence of `answer`, and forces `level="inside"` unless `answer` appears in the headline. [`write_clues`](newsgrid/creator.py) drafts max-18-word clues using `lessons` (`_clue_has_leak` strips non-letters to catch boundary leaks). [`candidates`](newsgrid/creator.py) routes up to `48` selected clues (`+16` reserve replacements) through the judge and promotes headline-present `inside` candidates only if a topic has `< 6` open clues.
- **Judge ([`newsgrid/judge.py`](newsgrid/judge.py)):** [`judge_clues`](newsgrid/judge.py) evaluates each clue at `temperature=0.1` against `JUDGE_SCHEMA` (`news_date` supplied). Under `JUDGE_SYSTEM`, it hard-rejects (`approved=false`) only `about_news_date=false`, `single_answer=false`, `factual_support=false`, or `fair=false` (leaks/giveaways/level violations), while outputting `event_dependent`, `recognizable`, and `fun` (`1–5`) for ranking in `candidates()`.
- **Grid Builder ([`newsgrid/grid.py`](newsgrid/grid.py)):** Unchanged bounded backtracking in [`build`](newsgrid/grid.py) using [`placements`](newsgrid/grid.py) and [`cells`](newsgrid/grid.py): seeds word 1 across row 5, allows `3,500` search nodes per starting slot rotation across `8` rotations, enforces single connected component, unique answers, distinct source URLs (`verify()`), no parallel-adjacent crowding, and no cross-clue leaks (`entry["answer"] in w["clue"].upper()`). Across minimal 8-word pools from `train-1..5`, `build()` measured `0.11 ms` to `26.05 ms` (`51.53 ms` total).
- **Player & Game Scorer ([`newsgrid/player.py`](newsgrid/player.py), [`newsgrid/game.py`](newsgrid/game.py)):** [`packet`](newsgrid/game.py) passes all headlines plus full `body` only when `topic + "_fan" == persona`; [`public`](newsgrid/game.py) strips hidden fields. [`play`](newsgrid/game.py) loops while consecutive misses remain below `LIMIT` (`3` sports, `4` entertainment, `6` current affairs), locking missed clues until a solve increments `board_version`. [`choose`](newsgrid/player.py) runs at `PLAYER_TEMPERATURE = 0.0` (`PLAYER_MODEL = "gemini-3.1-flash-lite"`), asserting `current_config_hash() == PLAYER_CONFIG_HASH` (`1fa140ca...`) on every call via [`assert_player_unchanged`](newsgrid/player.py).
- **Learner & Evaluator ([`newsgrid/learn.py`](newsgrid/learn.py), [`newsgrid/evaluate.py`](newsgrid/evaluate.py)):** [`measure_round`](newsgrid/learn.py) extracts attempt order, failed clues, wrong guesses, and give-up turns. If all three personas hit `5–6`, [`nudge_numbers`](newsgrid/learn.py) and [`learn`](newsgrid/learn.py) leave numbers and lessons untouched. Otherwise `nudge_numbers` votes `+/-1` on non-own-area `open_slots` (or shifts `topics` by 1 if saturated), and `learn` calls `LEARNER_MODEL` (`temperature=0.2`) to add/prune at most `1` evidenced lesson (`MAX_LESSONS = 10`). [`run_evaluation`](newsgrid/evaluate.py) compares `INITIAL_POLICY` vs. `final_policy` with [`summarize_policy`](newsgrid/evaluate.py).

---

## 8. What the Numbers Don't Tell You

1. **No measurable calibration improvement:** `v5` dropped in-band rate from `4/12` (`33.3%`) under `v0` to `3/12` (`25.0%`) on held-out days, while its training-time total loss (`10`, `8/15` in-band) was actually worse than the uncalibrated `v0` baseline (`7`, `10/15` in-band) on the same 5 days.
2. **Tiny evaluation sample & missing ablation:** Budgeted against the `500` RPD Free Tier cap to keep headroom for `final`, held-out evaluation ran only `2` dates × `2` repeats (`4` puzzles / `12` plays per policy), omitted `2026-12-10`/`2026-12-11`, and left `final_no_lessons` `not measured` (`final` puzzles also `not measured`).
3. **Simulated player's pretrained world knowledge:** Even with headlines-only out-of-topic access, `gemini-3.1-flash-lite` solved `DRONES`, `SABAH`, and `CBS` as `sports_fan` (`7/8` on `2026-12-17`) from global trivia + crossing patterns — inflating scores above what a true sports-only reader would get.
4. **Single-model creator/judge correlation:** [`config.py`](newsgrid/config.py) uses `gemini-3.1-flash-lite` across `CREATOR_MODEL`, `JUDGE_MODEL`, `PLAYER_MODEL`, and `LEARNER_MODEL`, so clues phrasing facts the same way the model encodes them get judged "fair" and solved easily.
5. **Thin Wikipedia weekday coverage:** Several December weekdays failed `>= 5` verified entries per topic (`Dec 1`, `2`, `5`, `8`, `9`), `2026-12-30` had only `1` verified entertainment entry, `2027-01-01` had `2` sports, and `2027-01-02` needed four added winter-sport pages just to reach `5` sports and still sits at `3` entertainment entries.
6. **Experimental `v2` left unfinished:** On branch `v2-difficulty-control` (`a6b52e6`), adding `inside_difficulty` (`1–3`), a monotonic 1-step controller (`open_slots` down, then `inside_difficulty` up), and directional lessons (`"harder"`/`"easier"`) scored `[6, 8, 7]` (`open_slots` `1/1/0 → 0/1/0`, `L1` `harder`) in Round 1 and `[7, 7, 6]` vs. baseline `[8, 8, 8]` (`0/1/0 → 0/0/0`, `L2` `harder`) in Round 2 before hitting the `500` RPD free quota in Round 3 — proving nothing yet.

---

## 9. Five Real Failure Cases from the Artifacts

| # | Case & Artifact | What Happened | Expected | Why It Happened |
| --- | --- | --- | --- | --- |
| 1 | **`train-4` total overshoot** (`artifacts/train/train-4.json`, `2026-12-22`) | Every persona solved **`8/8`** (`scores=[8, 8, 8]`, `loss=6`), pushing `v0` baseline (`[6, 6, 4]`) ahead on that day. | `5–6` solves per persona (`loss=0`). | Prior `open_slots=2/2/0` plus `L1`–`L2` stripped ambiguity without hardening `inside` clues, letting all three fans sweep `inside` items like `IDF`, `NHL`, and `MOLE`. |
| 2 | **`sports_fan` give-up cascade** (`artifacts/train/train-3.json` & `eval-initial-2026-12-18-r0`) | `sports_fan` gave up (`gave_up=True`) on turn 8 (`5/8`) in `train-3` missing `BAKKKA`, `QUAD`, `SARA`, and gave up on turn 7 (`4/8`) in `2026-12-18-r0` missing `CULT`, `FLG`, `FRISCO`. | Solve `5–6` words cleanly without hitting `LIMIT["sports_fan"]=3`. | Unfamiliar anime studio names (`BAKKKA`, `QUAD`) and 3-letter acronyms (`FLG`) blocked crossings, triggering three consecutive misses in a row. |
| 3 | **Deterministic wrong-guess loop** (`eval-final-2026-12-17-r0` `entertainment_fan` & `train-1` `sports_fan`) | `entertainment_fan` missed `8A` (`JHUMPA`) **6 times** — repeating `LAHIRI` (wrong 6-letter surname!) 4 consecutive times and `""` twice; `sports_fan` returned `""` **5 times** on `7A` (`CONNOR`) in `train-1`. | Disambiguate surname/first name in clue or avoid burning turns on unchanged crossings. | `player.choose` runs at `temperature=0.0` and re-unlocks all unsolved slots on every `board_version` bump even when an unrelated crossing word solved. |
| 4 | **Wrong-year candidates & `2024` clue leakage** (`train-5`, `eval-final-2026-12-18-r0/r1`) | Judge caught 4 `2025` BBL candidates (`THUNDER`, `STRIKERS`, `OVAL`, `SYDNEY`) in `train-5`, 5 `2024` crime clues (`LUIGI`, `CHILEAN`, etc.) on `2026-12-18`, and `MOHUN`/`BAGAN` (`Dec 29` vs `17`), yet approved `4D COURT` (`"sentences for the 2024 Viña del Mar fires"`) on `2026-12-18-r1`. | Reject all non-target-year facts so clues anchor strictly on `news_date` events. | Multi-event entity articles mix historical context (`2024` crime) into `2026` sentencing sentences, slipping past date-in-sentence filtering. |
| 5 | **Out-of-topic `inside` solve overshoot** (`eval-final-2026-12-17-r0`, `eval-final-2026-12-18-r0`) | Under `v5`, `sports_fan` saw only headlines for `current_affairs` & `entertainment` yet solved `1A DRONES`, `6D SABAH`, and `7A CBS` (`7/8`), leaving `sports_fan` at `7.00 ± 0.00` (`0/4` in band on eval). | `inside` clues unsolvable from headlines/general trivia alone without full `body`. | `v5` had no difficulty knob below `open_slots=1/1/0` to force `inside` clues to hinge on article-only details (`SUPPORT` not `HEADLINE`). |

---

## 10. Trace of One Lesson (`L1`): Failure → Policy → Later Clues → Effect

1. **Failed play (`train-1`, `2026-12-19`):** `current_affairs_fan` scored `4/8` (`loss=1`), while `sports_fan` (`6/8`) and `entertainment_fan` (`6/8`) burned 13 and 15 turns respectively. On `2A FOX` (`"White studio that produced the Magical Explorer anime."`), `sports_fan` guessed `JOC`; on `5D SMDE` (`"The animation studio responsible for the 12-episode run of Vertex Force."`), `sports_fan` guessed `SUNS` and `current_affairs_fan` guessed `STUD`; `sports_fan` also passed `5` times on `7A CONNOR`.
2. **Policy edit generated (`policy.json` `L1`):** [`learn()`](newsgrid/learn.py) bumped `open_slots` (`1/1/0 → 2/1/0`) and added lesson `L1`:
   > `"Ensure clues for niche proper nouns like animation studios or specific sports records include a clear, accessible hint or cross-reference to avoid ambiguity."`
3. **Clues before vs. after (same 8 answers on held-out `2026-12-17-r0`):**
   - `2D STRAY` (`open`): `v0` `"Group that just released the second part of their music project."` → `v5` `"Kids group that dropped the second part of their Replay project."`
   - `4D MATTIA` (`inside`): `v0` `"First name of the third-place finisher in the Val Gardena race."` → `v5` `"First name of the Italian skier who rounded out the top three at Val Gardena."`
   - `7A CBS` (`inside`): `v0` `"Network that aired the 75th-anniversary special."` → `v5` `"Network that aired the 75th-anniversary special for a legendary sitcom."`
4. **Measured effect (`artifacts/eval/evaluation.json`):** On `2026-12-17-r0`, `entertainment_fan` rose from `5/8` (`v0`) to `6/8` (`v5`), and across all 4 held-out puzzles low-score collapses disappeared (`min=5` under `v5` vs. `4` under `v0`; overall `SD` fell `0.76 → 0.55`). **However**, because `L1` (along with `L2`–`L4`) had no downward pressure on `> 6` scores, average held-out performance over-shot into `7.00` (`sports_fan`, `0/4` in band; `entertainment_fan`, `1/4` in band), yielding **no net improvement** in `5–6` target share (`4/12 → 3/12`).

---

## 11. Key Decisions

| Decision | Context | Rejected Option | Measured Result |
| --- | --- | --- | --- |
| Replace Guardian with Wikimedia behind [`NewsSource`](newsgrid/news.py) | Step 0 check of [Guardian Open Platform Terms](https://www.theguardian.com/open-platform/terms-and-conditions) (Clause forbidding use `"for any machine learning, machine learning language models and/or artificial intelligence-related purposes"`). | Keep Guardian news scraper or scrape general news sites. | Swapped cleanly in one interface; CC BY-SA text verified to `23:59:59Z` of `news_date` with zero licensing block. |
| Rank by pre-date Pageviews without dropping low-view entries | Hard threshold of `>= 200` daily views starved `2026-12-04` down to `1` entertainment article. | Keep hard `200` views/day filter. | `_fetch_pageviews_before` ranks well-known articles first while preserving buildable candidate pools across all topics. |
| Use `gemini-3.1-flash-lite` + SHA-256 disk cache (`llm.py`) | `gemini-3.5-flash` timed out (`60s`); `gemini-3.5-flash-lite` hit `500` RPD; agent frameworks add coupling. | Multi-model pipeline or external agent frameworks. | Zero external deps, `maxOutputTokens=8192`, `665` calls replayed deterministically offline in `0.013s`. |
| Separate `<= 10`-word headlines from full dated entries | Sending Portal summaries in `title` leaked `inside` answers; using undated Wikipedia leads leaked `2020`/`2024` trivia (`OMAN`, `YOON`, `GRAMMY`). | Use raw Portal text as headline, or omit `news_date` in `judge.py`. | Judge catches out-of-date trivia (`7` rejected on `2026-12-18`, `4` on `train-5`) while preserving `open` vs. `inside` separation. |
| Freeze `PLAYER_CONFIG_HASH` (`assert_player_unchanged`) | Comparing `v0` vs. `v5` requires an invariant player. | Unhashed player prompts or dynamic heuristics. | Any change to `PLAYER_MODEL`, `PLAYER_TEMPERATURE`, `PLAYER_SYSTEM_PROMPT`, or `PLAYER_SCHEMA` immediately raises `RuntimeError`. |

---

## 12. News Sources, Attribution, and Date Splits

- **Content attribution:** All news summaries, event entries, and dated article sentences come from [Wikipedia](https://en.wikipedia.org/) contributors via the MediaWiki Action API, used under the [Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)](https://creativecommons.org/licenses/by-sa/4.0/) license, combined with article view statistics from the [Wikimedia REST Pageviews API](https://wikimedia.org/api/rest_v1/) (`PAGEVIEW_WINDOW_DAYS = 30` ending `day - 1`). Notice no raw full-article text is committed to git (`runs/` and `.cache/` are git-ignored).
- **Source coverage (`newsgrid/news.py`):** Each day pulls `Portal:Current_events/{year}_{Month}_{day}` plus `52` year/season pages across association football (`11` pages), cricket (`3`), multi-sport/winter (`16`, plus `<year>_in_professional_wrestling` fallback only when `sports < 5`), film/anime (`5`), music (`6`), television/games (`3`), world politics (`6`), and science/space (`2`). Full page list is in [`docs/details.md`](docs/details.md).
- **Date splits ([`newsgrid/config.py`](newsgrid/config.py)):**
  - `dev`: `2026-12-03`, `2026-12-04`, `2026-12-06`, `2026-12-14`, `2026-12-16` (replaced thin weekdays `Dec 1`, `2`, `5`).
  - `eval`: configured `2026-12-10`, `2026-12-11`, `2026-12-17`, `2026-12-18` (evaluated on `2026-12-17` and `2026-12-18` only; replaced `Dec 8`, `9`).
  - `train`: `2026-12-19`, `2026-12-20`, `2026-12-21`, `2026-12-22`, `2026-12-23`.
  - `final`: `2026-12-26`, `2026-12-27`, `2027-01-02` (replaced `Dec 30` [`1` ent] and `Jan 1` [`2` sports]; `SUBMISSION_DATE = "2027-01-03"`).

---

## 13. What I'd Build Next

1. **Directional difficulty ladder + bidirectional lessons (`v2-difficulty-control` continuation):** Measured `7.00` sports/entertainment scores in `v5` showed `open_slots=1/1/0` + easing-only lessons cannot lower scores once too easy; finish evaluating explicit `inside_difficulty` tiers (`1` direct → `2` indirect → `3` `SUPPORT`-detail required) and `direction="harder" | "easier"` lesson validation beyond the 2-round free-quota cutoff.
2. **Same-event sentence year guard for embedded historical references:** Measured leak of `4D COURT` (`"2024 Viña del Mar fires"`) on `2026-12-18-r1` shows a sentence mentioning a `2026` sentencing still exposes an earlier-year crime if the clue targets the crime; reject historical-year clues unless the answer targets the `news_date` action itself.
3. **Crossing-aware retry filter in `game.py`:** Observed `4` consecutive identical `LAHIRI` misses by `entertainment_fan` (`eval-final-2026-12-17-r0`) happened because any solve anywhere incremented `board_version`; ideally (outside frozen rules) only unlock an unsolved clue when one of *its own* intersecting cells changes.
4. **Decouple Creator/Judge model family from Player:** Because `gemini-3.1-flash-lite` runs all roles, shared parametric knowledge inflated `DRONES`/`SABAH`/`CBS` solves to `7/8`; evaluate against an independent open-weights player or human solver sample.
5. **Run full `4`-date × `3`-repeat evaluation with `final_no_lessons` ablation + `final-1..3`:** Finish `final` after Sunday `1:30 PM IST` (`2027-01-03`) and run `final_no_lessons` across all configured `eval` dates once daily quota resets or paid tier is enabled.

---

## 14. Repo Tree and License

```text
newsgrid-ai/
├── newsgrid/
│   ├── __init__.py          # Package marker
│   ├── __main__.py          # CLI (one, train, evaluate, final, verify), validation & reports
│   ├── config.py            # Date splits, model IDs, RPM/retry limits, persona miss caps
│   ├── creator.py           # Candidate extraction, verification, leak check, clue drafting
│   ├── evaluate.py          # Held-out evaluation & optional no-lessons ablation
│   ├── game.py              # Persona packet/public projection, play loop, retry rules
│   ├── grid.py              # Bounded backtracking 9x9 crossword builder (unchanged)
│   ├── judge.py             # LLM judge (date grounding, single answer, fairness, ranking)
│   ├── learn.py             # Round telemetry, open_slots nudges, evidenced lesson updates
│   ├── llm.py               # Gemini REST JSON client, RPM throttle, SHA-256 disk cache
│   ├── news.py              # NewsSource interface + Wikipedia historical & Pageviews fetcher
│   └── player.py            # Frozen player prompt/schema + PLAYER_CONFIG_HASH assertion
├── artifacts/
│   ├── archive_starter/     # Starter rule-based puzzles preserved for provenance
│   ├── eval/                # Held-out evaluation.json & evaluation.md
│   ├── llm_cache/           # 665 committed SHA-256 JSON responses for offline replay
│   └── train/               # 5 training rounds, baseline controls, policy.json, state.json
├── docs/
│   └── details.md           # Full 52-source inventory, split audit, eval table, v2 notes
├── scripts/
│   └── build_readme_tables.py # Deterministic table, cost & puzzle taste generator
├── check_puzzle.py          # Standalone puzzle & play verifier (unchanged)
├── replay.py                # Strictly offline audit script (NEWSGRID_OFFLINE=1)
├── test_newsgrid.py         # 10 unit tests covering isolation, leaks, dates, cache, learning
├── sample_puzzle.json       # Reference fixture puzzle for tests
├── DECISIONS.md             # Starter design note preserved
├── REPORT.md                # Standalone one-page assignment report
├── LICENSE                  # MIT License (Aditya Srivastava)
└── README.md                # Case study (this file)
```

Licensed under the [MIT License](LICENSE) © 2027 Aditya Srivastava. Editorial report kept separate in [`REPORT.md`](REPORT.md).
