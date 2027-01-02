# NewsGrid AI — Technical Reference

Detailed tables, date audits, full Wikipedia topic-page inventory, policy schema, and per-puzzle evaluation records backing [`README.md`](../README.md).

## 1. Date Splits and Coverage Audit

Configured in [`newsgrid/config.py`](../newsgrid/config.py) (`SUBMISSION_DATE = "2027-01-03"`):

| Split | Dates | Purpose | Audit & Replacement Notes |
| --- | --- | --- | --- |
| `dev` | `2026-12-03`, `2026-12-04`, `2026-12-06`, `2026-12-14`, `2026-12-16` | News parsing, clue, and judge development | Replaced thin weekdays (`2026-12-01` had 3 sports; `2026-12-02` had 2 sports; `2026-12-05` had 3 entertainment) so dev dates reach `>= 5` per topic. |
| `eval` | Configured: `2026-12-10`, `2026-12-11`, `2026-12-17`, `2026-12-18` (evaluated on `2026-12-17`, `2026-12-18`) | Held-out comparison (`v0` vs. `v5`, never feeds back) | Replaced thin weekdays (`2026-12-08` had 1 sport; `2026-12-09` had 3 entertainment). Quota limited evaluation to `2026-12-17` (`6/8/21` pre-cap) and `2026-12-18` (`6/10/13`) at `2` repeats. |
| `train` | `2026-12-19`, `2026-12-20`, `2026-12-21`, `2026-12-22`, `2026-12-23` | 5-round closed-loop calibration (`v0` → `v5`) | All 5 days verified `>= 5` per topic (`6/7/15`, `10/11/15`, `9/5/15`, `10/8/15`, `6/7/15`). |
| `final` | `2026-12-26`, `2026-12-27`, `2027-01-02` | Frozen `v5` unseen final 3 puzzles (`final-1..3`, verified `PASS`) | Replaced `2026-12-30` (`1` verified entertainment) and `2027-01-01` (`2` verified sports after URL collisions) with unused `2026-12-26` (`8/7/15` verified `<=15`) and `2026-12-27` (`5/9/15`). Added 4 January winter sports sources so `2027-01-02` (snapshot fetched `2027-01-02T20:26Z`) reached `7` sports, `4` entertainment, `14` conflict-tagged current affairs (`wrestling=False`). |

## 2. Full Wikipedia Source Inventory (`_topic_pages_for_day` + Fallbacks)

[`WikipediaNewsSource`](../newsgrid/news.py) queries `Portal:Current_events/{year}_{Month}_{day}` plus `52` year/season pages in `_topic_pages_for_day(day_obj)`, where `{y}` is the news year, `{season}` is `{y}–{y+1}` (Jul–Dec) or `{y-1}–{y}` (Jan–Jun), and `{half}` is `July–December` or `January–June`:

| Topic | Subtopic | Pages Queried |
| --- | --- | --- |
| `sports` | `football` | `{y}_in_association_football`, `{season}_Premier_League`, `{season}_La_Liga`, `{season}_Serie_A`, `{season}_Ligue_1`, `{season}_EFL_Cup`, `{season}_Eredivisie`, `{season}_Scottish_Premiership`, `{season}_EFL_Championship`, `{season}_UEFA_Champions_League`, `{season}_Indian_Super_League` |
| `sports` | `cricket` | `International_cricket_in_{season}`, `{season}_Big_Bash_League_season`, `{season}_Vijay_Hazare_Trophy` |
| `sports` | `sport` | `{y}_in_sports`, `{season}_NBA_season`, `{season}_NHL_season`, `{season}_EuroLeague`, `{season}_FIS_Alpine_Ski_World_Cup`, `{season}_FIS_Cross-Country_World_Cup`, `{season}_FIS_Ski_Jumping_World_Cup`, `{season}_Biathlon_World_Cup`, `{season}_Four_Hills_Tournament`, `{y}_Tour_de_Ski`, `{y}_BWF_World_Tour`, `{y}_NFL_season`, `{y}_PDC_World_Darts_Championship`, `{y}_World_Junior_Ice_Hockey_Championships`, `{y}_United_Cup`, `{y}_Dakar_Rally`, plus fallback `{y}_in_professional_wrestling` (only when `sports < 5` unique events) |
| `entertainment` | `film` | `{y}_in_film`, `List_of_American_films_of_{y}`, `List_of_Hindi_films_of_{y}`, `List_of_Tamil_films_of_{y}`, `{y}_in_anime` |
| `entertainment` | `music` | `List_of_{y}_albums_({half})`, `{y}_in_American_music`, `{y}_in_British_music`, `{y}_in_South_Korean_music`, `{y}_in_Japanese_music`, `{y}_in_country_music` |
| `entertainment` | `celebrity` | `{y}_in_American_television`, `{y}_in_British_television`, `{y}_in_video_games` |
| `current_affairs` | `politics` | `{y}_in_India`, `{y}_in_the_United_States`, `{y}_in_the_United_Kingdom`, `{y}_in_Canada`, `{y}_in_Australia`, `{y}_in_Japan`, plus Portal sections (`Politics and elections`, `International relations`, `Law and crime`, `Health and environment`, and disaster-flagged `Armed conflicts and attacks`, `Disasters and accidents`) |
| `current_affairs` | `business` | Portal section `Business and economy` + keyword inference (`market`, `stock`, `bank`, `tariff`, etc.) |
| `current_affairs` | `technology` | `{y}_in_science`, `{y}_in_spaceflight`, plus Portal `Science and technology` |

## 3. Policy Progression & Evidenced Lessons (`v0` → `v5`)

[`artifacts/train/policy.json`](../artifacts/train/policy.json) (`v5`) vs. `INITIAL_POLICY` (`v0`):

```json
{
  "version": 5,
  "topics": {"sports": 3, "entertainment": 3, "current_affairs": 2},
  "open_slots": {"sports": 1, "entertainment": 1, "current_affairs": 0},
  "lessons": [
    {
      "id": "L1",
      "text": "Ensure clues for niche proper nouns like animation studios or specific sports records include a clear, accessible hint or cross-reference to avoid ambiguity.",
      "evidence": "Multiple personas failed on clues for 'White studio' (2A) and 'Vertex Force' studio (5D), as well as the specific Oilers milestone (7A).",
      "added_round": "train-1"
    },
    {
      "id": "L2",
      "text": "Avoid relying on extremely recent or niche pop-culture events (like specific anime studio production credits or obscure mid-December sports results) that lack broad recognition or permanent historical context.",
      "evidence": "Multiple personas failed on anime studio clues (8A, 7D) and specific alpine skiing results (1D) due to the high specificity and transient nature of the information.",
      "added_round": "train-3"
    },
    {
      "id": "L3",
      "text": "Avoid using hyper-specific, transient sports statistics or niche player milestones that require real-time knowledge of a single match, as these are too difficult to solve without broad context.",
      "evidence": "All personas struggled significantly with the clue regarding a specific Renegades batter's T20 century record, leading to multiple failed attempts and empty guesses.",
      "added_round": "train-4"
    },
    {
      "id": "L4",
      "text": "Avoid referencing niche, localized professional wrestling tag team pairings or specific match rosters that lack broad cultural recognition.",
      "evidence": "Multiple personas failed on the clue regarding the 'Bird' and 'Bomber Tatsuya' JTO tag team showdown (1A), as it required highly specific knowledge of a niche wrestling promotion.",
      "added_round": "train-5"
    }
  ]
}
```

## 4. Per-Puzzle Held-Out Evaluation Records

From [`artifacts/eval/evaluation.json`](../artifacts/eval/evaluation.json):

| Puzzle ID | Policy | Date | Repeat | Sports | Entertainment | Current Affairs | Gave Up | Judge Rejected |
| --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: |
| `eval-initial-2026-12-17-r0` | `initial` (`v0`) | `2026-12-17` | 0 | 7/8 | 5/8 | 5/8 | None | 2 |
| `eval-initial-2026-12-17-r1` | `initial` (`v0`) | `2026-12-17` | 1 | 6/8 | 8/8 | 6/8 | None | 2 |
| `eval-initial-2026-12-18-r0` | `initial` (`v0`) | `2026-12-18` | 0 | 4/8 | 8/8 | 7/8 | `sports_fan` (turn 7) | 7 |
| `eval-initial-2026-12-18-r1` | `initial` (`v0`) | `2026-12-18` | 1 | 8/8 | 7/8 | 7/8 | None | 1 |
| `eval-final-2026-12-17-r0` | `final` (`v5`) | `2026-12-17` | 0 | 7/8 | 6/8 | 5/8 | None | 2 |
| `eval-final-2026-12-17-r1` | `final` (`v5`) | `2026-12-17` | 1 | 7/8 | 7/8 | 6/8 | None | 2 |
| `eval-final-2026-12-18-r0` | `final` (`v5`) | `2026-12-18` | 0 | 7/8 | 7/8 | 7/8 | None | 7 |
| `eval-final-2026-12-18-r1` | `final` (`v5`) | `2026-12-18` | 1 | 7/8 | 8/8 | 7/8 | None | 1 |

`final_no_lessons` ablation: not measured (omitted under the Gemini Free Tier `500` RPD cap).

## 5. Frozen Final Puzzles (`final-1..3`) & Mid-Run Fixes

From [`artifacts/final/state.json`](../artifacts/final/state.json) (`final-1..3.json` all pass [`check_puzzle.py`](../check_puzzle.py)):

| Puzzle | Date | Frozen `v5` `[S, E, CA]` | Loss | Initial `v0` Baseline `[S, E, CA]` | Baseline Loss | Notes |
| --- | --- | --- | ---: | --- | ---: | --- |
| `final-1` | `2026-12-26` | `[6, 7, 6]` | 1 | `[6, 7, 4]` | 2 | Includes `7A BATTLE` from wrestling fallback (`To_be_announced` URL) |
| `final-2` | `2026-12-27` | `[7, 8, 7]` | 4 | `[6, 6, 7]` | 1 | Includes `7D SAN` partial county fragment |
| `final-3` | `2027-01-02` | `[8, 8, 6]` | 4 | `[6, 6, 7]` | 1 | `2027-01-02T20:26Z` snapshot; `KHAMENEI` & `TEHRAN` from conflict news (`is_disaster=True`) |

- **Mid-run fixes in `newsgrid/creator.py` during `final-3` (`2027-01-02`):** Initial `final-3` exhausted `build()` because all `14` `current_affairs` entries on `2027-01-02` were flagged `is_disaster=True` (so `_select_docs_for_topic` kept only `1` doc: `Donald_Trump`) and `propose_candidates` returned `21/21` candidates from `Donald_Trump` alone. Updating `_select_docs_for_topic` to keep `max(1, 3 - len(non_disaster))` disaster docs and adding a `< 3` distinct-URL supplemental extraction pass fixed `final-3` without altering `train-1..5`, `eval`, `final-1`, or `final-2` (all verified byte-identical via `NEWSGRID_OFFLINE=1`).

## 6. Stopped `v2` Experiment & Archived Starter Outputs

- **Experimental `v2-difficulty-control` branch (`a6b52e6`):** Added `inside_difficulty` (`1–3`), one-step `open_slots` / `inside_difficulty` controller, and directional (`harder` / `easier`) lessons. Stopped after 2 training rounds when the API hit `generativelanguage.googleapis.com/generate_content_free_tier_requests` (`limit: 500`): Round 1 (`2026-12-19`) scored `[6, 8, 7]` (loss 3 vs. baseline `[6, 8, 7]` loss 3, `open_slots` `1/1/0 → 0/1/0`, `L1` `harder`); Round 2 (`2026-12-20`) scored `[7, 7, 6]` (loss 2 vs. baseline `[8, 8, 8]` loss 6, `open_slots` `0/1/0 → 0/0/0`, `L2` `harder`). Sample size (`n=2`) is incomplete and proves nothing yet.
- **Starter archive:** Pre-upgrade rule-based artifacts from the starter repository are preserved untouched under [`artifacts/archive_starter/`](../artifacts/archive_starter/).
