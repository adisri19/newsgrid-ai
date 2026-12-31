# NewsGrid AI

**Can a crossword learn how difficult it should be?** NewsGrid turns one day of news into a connected 9×9 crossword. Three simulated readers tackle the same eight clues. Their guesses guide the next puzzle, with a target of **five or six solves per reader**.

[Try a clue](#try-a-clue) · [Architecture](#architecture) · [Results](#results) · [Quick review](#quick-review) · [Design decisions](DECISIONS.md)

## Try a clue

From the [December 31 puzzle](artifacts/final/final-3.json), **1 Down** has five letters.

> The price of ___ crude, the international oil benchmark, …

<details>
<summary>Reveal the answer and its source</summary>

**BRENT** comes from the body of [a Guardian report on oil prices](https://www.theguardian.com/business/2026/dec/31/oil-price-donald-trump-weighing-up-fresh-strikes-iran). The current affairs reader gets the article. The other two see only its headline. A correct crossing can still give them a letter.

</details>

## Architecture

The creator controls which clues come from headlines and which require article details. The player follows the same rules throughout training and evaluation. A separate scorer holds the answer key.

```mermaid
flowchart TD
    A[Guardian archives] --> B[Articles verified by date and URL]
    B --> C[Rank headline and article clues]
    P[Headline slots by topic] --> D[Build a connected grid]
    C --> D
    D -->|Clues and positions| E[Public puzzle]
    D -->|Answer key| S[Scorer]
    B -->|All headlines and selected full articles| R[Reading packet per persona]
    E --> F[Three independent player sessions]
    R --> F
    F -->|Guesses| S
    S -->|Confirmed crossings| F
    S --> G[Play histories and scores]
    G --> H[Validate and export puzzle JSON]
    G -->|Training only| L[Update one topic at most]
    L -->|Next date| P
```

| Component | Responsibility |
| --- | --- |
| [News reader](newsgrid/news.py) | Fetch up to 27 stories, check original publication dates and cache article paragraphs locally. |
| [Creator](newsgrid/creator.py) | Mask a word in a source passage, rank candidates and adjust the mix of headline and body clues. |
| [Grid builder](newsgrid/grid.py) | Place eight distinct answers from eight sources using bounded backtracking. Reject conflicting letters, stray runs and illegal adjacency. |
| [Game controller](newsgrid/game.py) | Restrict reading access, score guesses and reveal letters from correct answers. |
| [Player](newsgrid/player.py) | Match clue context against permitted text and confirmed letters. Start fresh on each puzzle. |
| [Runner](newsgrid/__main__.py) | Run the experiment, compare against a fixed baseline, validate outputs and save checkpoints. |

### What each reader knows

Everyone sees every headline. Each reader also gets full extracted articles in one area. The player receives no filled grid, answer list or clue-to-source mapping.

| Reader | Full articles | Stops after consecutive misses |
| --- | --- | ---: |
| Sports fan | Sport and football | 3 |
| Entertainment fan | Film and music | 4 |
| Current affairs fan | Business and technology | 6 |

The player attempts its strongest match first. It needs at least two matching context words unless crossings already supply the whole answer. An empty guess counts as a miss. A correct guess resets the streak. Each clue gets one attempt.

## How the creator learns

Every puzzle has three sports entries, three entertainment entries and two current affairs entries. The adjustable setting is **how many entries in each topic come from headlines**.

```mermaid
flowchart LR
    A["Round 1<br/>2 headline clues"] -->|Add entertainment| B["Round 2<br/>3 headline clues"]
    B -->|Add current affairs| C["Rounds 3–5<br/>4 headline clues"]
    C -->|Freeze settings| D["3 unseen dates<br/>4 headline clues"]
```

At the end of each training round, the creator considers only attempted clues outside each reader’s specialty.

- **Below five solves**, a missed body clue votes for another headline clue in that topic.
- **Above six solves**, a solved headline clue votes for another body clue.
- **At five or six**, the reader casts no votes.

Each vote is weighted by the reader’s distance from the target. The topic with the strongest net vote changes by one slot, within its quota. Unattempted clues contribute nothing. The baseline runs independently on the same articles and never votes.

## Results

The creator reached the target for all three readers by round three. It kept the same settings through the remaining training rounds and all three unseen dates.

| December 2026 | Sports | Entertainment | Current affairs | Headline clues used |
| --- | ---: | ---: | ---: | ---: |
| Training · 14 | 4 | 4 | 4 | 2 |
| Training · 15 | 5 | 4 | 5 | 3 |
| Training · 16–18, each day | 6 | 5 | 5 | 4 |
| [Final · 28](artifacts/final/final-1.json) | 6 | 5 | 5 | 4 |
| [Final · 29](artifacts/final/final-2.json) | 6 | 5 | 5 | 4 |
| [Final · 31](artifacts/final/final-3.json) | 6 | 5 | 5 | 4 |

| Reader scores in the target range | Initial policy | Adaptive creator |
| --- | ---: | ---: |
| [Five training dates](artifacts/train/results.md) | 0/15 | 11/15 |
| [Three held-out dates](artifacts/final/results.md) | 0/9 | **9/9** |

**Why the scores repeat.** All readers could retrieve four headline answers. The remaining article clues split into two sports, one entertainment and one current affairs answer. Exact phrase matching makes that split a strong predictor of the scores. These results measure calibration for a deterministic reader. Human difficulty and enjoyment remain untested.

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

## Reproducibility and limits

- **Live generation** checks that each clue reconstructs a passage in its dated source. Standalone verification checks the saved JSON offline. The original [checker](check_puzzle.py) and [sample](sample_puzzle.json) are included.
- **Source availability** depends on Guardian archive coverage and page markup. The reader uses five workers and up to two 18-second requests per URL. A fresh download can change the candidate pool. Full articles stay in the ignored `.cache/` directory.
- **Search limits** keep generation bounded. The creator ranks up to 100 candidates per topic and difficulty level. The grid builder tries up to 3,500 search nodes per anchor order. Insufficient coverage or an exhausted search produces an error.
- **Runtime** uses Python rules, text retrieval and feedback from recorded attempts. AI assistance was used during development and testing. No hosted inference service is required.
