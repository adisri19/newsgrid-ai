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

## Lesson changes per round

### Round 1 (2026-12-19)
- Added `L1`: Ensure clues for niche proper nouns like animation studios or specific sports records include a clear, accessible hint or cross-reference to avoid ambiguity. (Evidence: Multiple personas failed on clues for 'White studio' (2A) and 'Vertex Force' studio (5D), as well as the specific Oilers milestone (7A).)
- Reason: The current_affairs_fan underperformed (4 solves) due to difficulty with niche entertainment and sports clues, while others struggled with specific proper noun identification.

### Round 2 (2026-12-20)
- None (All personas in 5-6 band; no lesson edit needed.)

### Round 3 (2026-12-21)
- Added `L2`: Avoid relying on extremely recent or niche pop-culture events (like specific anime studio production credits or obscure mid-December sports results) that lack broad recognition or permanent historical context. (Evidence: Multiple personas failed on anime studio clues (8A, 7D) and specific alpine skiing results (1D) due to the high specificity and transient nature of the information.)
- Reason: The current affairs fan fell below the target threshold, and multiple personas struggled with highly specific, transient trivia regarding anime studios and niche sports results, indicating a need for broader, more accessible clue topics.

### Round 4 (2026-12-22)
- Added `L3`: Avoid using hyper-specific, transient sports statistics or niche player milestones that require real-time knowledge of a single match, as these are too difficult to solve without broad context. (Evidence: All personas struggled significantly with the clue regarding a specific Renegades batter's T20 century record, leading to multiple failed attempts and empty guesses.)
- Reason: While all personas eventually solved the puzzle, they all struggled with the same hyper-specific sports clue, indicating that the current difficulty level for 'open' slots is too high for consistent performance.

### Round 5 (2026-12-23)
- Added `L4`: Avoid referencing niche, localized professional wrestling tag team pairings or specific match rosters that lack broad cultural recognition. (Evidence: Multiple personas failed on the clue regarding the 'Bird' and 'Bomber Tatsuya' JTO tag team showdown (1A), as it required highly specific knowledge of a niche wrestling promotion.)
- Reason: While the entertainment clue (7A) was difficult, the sports clue (1A) caused consistent failure across all personas due to its extreme specificity, necessitating a new lesson to improve accessibility.
