# NewsGrid AI — Technical Reference

## 1. Date Splits and Coverage Audit

Configured in [`newsgrid/config.py`](../newsgrid/config.py):

| Split | Dates | Purpose | Coverage Note |
| --- | --- | --- | --- |
| `dev` | `2026-12-03`, `2026-12-04`, `2026-12-06`, `2026-12-14`, `2026-12-16` | Prompt & extraction development | Replaced thin weekdays (`2026-12-01` had 3 sports, `2026-12-02` had 2, `2026-12-05` had 3 entertainment) so all dev dates reach >= 5 per topic. |
| `eval` | `2026-12-10`, `2026-12-11`, `2026-12-17`, `2026-12-18` | Held-out evaluation (never feeds back) | Replaced thin weekdays (`2026-12-08` had 1 sport, `2026-12-09` had 3 entertainment). Evaluation ran on `2026-12-17` (`6/8/21`) and `2026-12-18` (`6/10/13`). |
| `train` | `2026-12-19` – `2026-12-23` | 5-round self-improvement loop | All 5 dates verified (`>= 5` per topic: `6/7/15`, `10/11/15`, `9/5/15`, `10/8/15`, `6/7/15`). |
| `final` | `2026-12-26`, `2026-12-27`, `2027-01-02` | Frozen final 3 puzzles | Replaced `2026-12-30` (`1` verified entertainment) and `2027-01-01` (`2` verified sports after URL collisions) with unused `2026-12-26` (`4/7/22`) and `2026-12-27` (`5/9/25`). Kept `2027-01-02` (day before `2027-01-03` submission) and added 6 January 2027 sports pages. |

## 2. News Extraction & Pageviews Ranking

[`newsgrid/news.py`](../newsgrid/news.py) fetches from Wikimedia APIs behind the swappable `NewsSource` interface:

1. **Dated entries:** `Portal:Current_events/{year}_{Month}_{day}` plus dated entries in Wikipedia year/season topic pages (`_topic_pages_for_day`). `2026_in_professional_wrestling` is excluded unless `sports` has `< 5` unique entries.
2. **Historical revisions:** Every linked Wikipedia article is queried via `rvstart={day}T23:59:59Z&rvdir=older&rvlimit=1`, ensuring no post-date edits leak into training or evaluation.
3. **Strict text hygiene:** Balanced-brace template stripping (`{{...}}`), wikitable stripping (`{|...|}`), HTML/ref removal, and `field = value` rejection (`_has_field_value`) keep infoboxes out. Sentences from historical revisions are kept only if they contain the exact news month/day AND the news year (`2026` or `2027`), rejecting articles prefixed by another year (e.g. `2024_*`).
4. **Pre-date Pageviews ranking:** Queries `wikimedia.org/api/rest_v1/metrics/pageviews/per-article/...` over the 30 days ending `day - 1` (`PAGEVIEW_WINDOW_DAYS = 30`). `avg_daily_views` is used to rank better-known topics first (preferred reference `200` views/day) without dropping entries solely for low views.
5. **Short headlines:** Generates one 4–10 word journalistic headline per entry from `event_text` alone. Everyone reads all headlines; only the matching persona reads `body` (`[event_text] + dated_sentences`).

## 3. Policy Schema & Training Evidence

`policy.json` (versioned `v0` -> `v5` in [`artifacts/train/policy.json`](../artifacts/train/policy.json)):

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
    }
  ]
}
```

Round-by-round diffs and traces are preserved verbatim in [`artifacts/train/state.json`](../artifacts/train/state.json).

## 4. Legacy Artifact Archive

Pre-upgrade rule-based artifacts from the starter repository are archived untouched under [`artifacts/archive_starter/`](../artifacts/archive_starter/).
