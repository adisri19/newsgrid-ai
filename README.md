# NewsGrid AI

A deterministic news crossword creator learns how much headline knowledge to reward. Three independent retrieval agents solve the same connected 9×9 puzzle. The [training log](artifacts/train/results.md), [held-out results](artifacts/final/results.md) and [decision note](DECISIONS.md) explain the experiment.

## Quick review

Run from the project root with Python 3.11+ and an IANA timezone database. Tested with Python 3.14 on macOS. No Python packages, keys or hosted inference required. Live retrieval uses curl and public Guardian archives.

```sh
python3 -m unittest -v
python3 replay.py
python3 check_puzzle.py artifacts/final/final-*.json
```

Replay checks the saved puzzle and control hashes, official format, recorded updates, scores, checkpoint linkage and reports offline. It does not re-fetch articles or regenerate guesses. The supplied checker and sample are unchanged.

## Generate from news

Use a fresh output directory for each run. The following reproduces the date plan of the included experiment.

```sh
python3 -m newsgrid train --dates 2026-12-14 2026-12-15 2026-12-16 2026-12-17 2026-12-18 --out runs/train
python3 -m newsgrid final --dates 2026-12-28 2026-12-29 2026-12-31 --submission-date 2027-01-01 --checkpoint runs/train/state.json --out runs/final
python3 -m newsgrid verify runs/final/final-*.json
python3 check_puzzle.py runs/final/final-*.json
```

For a later submission, use three fresh dates outside training and include the previous calendar day in India. Avoid reusing dates seen in other experiments. The CLI can detect overlap with the supplied checkpoint only. The source day follows Europe/London. Dates must be distinct and available. Coverage for today may be incomplete.

Append `--resume` to the same command after interruption. Keep state.json, the adjacent puzzle and baseline files, and the local cache together. The atomic state file commits a round last. A changed code hash, committed corpus or puzzle requires investigation. Keep one writer per directory. Hashes detect accidental changes and provide no authentication.

## How a round works

1. **news.py** alternates sport/football, film/music and business/technology links, up to nine per topic. It checks canonical URLs, original publication timestamps and minimum body coverage. Two curl attempts per URL, each capped at 18 seconds, run with five workers. Article paragraphs live in ignored `.cache/YYYY-MM-DD.json` files. Archives can change. A new download can yield different results. Only use trusted caches.
2. **creator.py** masks one token in a short source passage. Headline words must appear in the body. Body choices favor repeated capitalized names absent from the headline. Frequency, length and context rank up to 100 candidates per topic and difficulty. The policy sets headline slots within three sports, three entertainment and two current affairs entries.
3. **grid.py** anchors a word centrally and tries perpendicular matches with depth-first backtracking. Each branch owns its board and cell directions. Endpoint and side checks prevent extra runs. Search rotates anchors with a 3,500-node budget per order and reports failure if exhausted. A shared start gets one row-major number.
4. **game.py** projects public clues, lengths, coordinates and directions. These define the block mask. It gives **player.py** every headline and the full extracted paragraphs for the favored section only. The player ranks possible fills by adjacent matching tokens, up to six on each side, subject to confirmed crossings. It attempts the strongest match first, breaking clue ties in grid order and equal word scores lexicographically. Below two matching tokens it abstains unless crossings fully specify the word. No retries. Only the scorer sees solutions and reveals correct letters. Miss limits are 3, 4 and 6. Each session starts empty.
5. **creator.learn** counts off-topic body misses below five and headline successes above six. Each vote weighs the distance to the band. The largest absolute net vote changes one headline slot by one within its topic bounds. Ties follow first observed topic. Unattempted clues cast no vote. In-band results hold the policy fixed. The initial policy runs separately on the same corpus as a control. Its results never enter the update.
6. **__main__.py** verifies source fragments during generation and runs the official checker plus coverage, source uniqueness and visit checks. Standalone verify checks JSON without contacting publishers. Each output includes per-date JSON, matched baselines, state and a generated report.

Retrieval depends on publisher markup. If coverage falls short, inspect the affected URLs and retry. For a fresh experiment use a new directory and preserve existing cache files separately. A sparse pool may fail to produce a legal layout. No synthetic data is substituted.

AI assistance was used to implement and test this project. The runtime uses rules, retrieval and online feedback. No external model service participates.
