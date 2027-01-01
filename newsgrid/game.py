"""Game controller: enforces information boundaries, scores guesses, tracks streaks."""

from . import player
from .config import LIMIT
from .grid import cells


def packet(docs: list[dict], persona: str) -> list[str]:
    """All headlines for the day, plus full article body ONLY for the persona's area."""
    return [
        line
        for d in docs
        for line in [d["title"]] + (d["body"] if d["topic"] + "_fan" == persona else [])
    ]


def public(words: list[dict]) -> list[dict]:
    """Project words to only what the player is allowed to see (no answer, topic, level, source, policy)."""
    return [
        {
            "id": w["id"],
            "direction": w["direction"],
            "row": w["row"],
            "col": w["col"],
            "length": len(w["answer"]),
            "clue": w["clue"],
        }
        for w in words
    ]


def play(words: list[dict], docs: list[dict], persona: str, repeat: int = 0) -> dict:
    """Play one puzzle as `persona` with strict isolation and retry-only-on-letter-change."""
    reading = player.index(packet(docs, persona))
    remaining = public(words)
    key = {w["id"]: w["answer"] for w in words}
    board: dict[tuple[int, int], str] = {}
    board_version = 0
    last_missed_at: dict[str, int] = {}
    attempts = []
    solved = misses = 0

    while remaining and misses < LIMIT[persona]:
        eligible = [w for w in remaining if last_missed_at.get(w["id"], -1) < board_version]
        if not eligible:
            break
        for w in eligible:
            w["pattern"] = "".join(board.get(p, ".") for p in cells(w))
        guess, word_id = player.choose(eligible, reading, persona=persona, repeat=repeat)
        word = next(w for w in remaining if w["id"] == word_id)
        attempts.append({"word": word_id, "guess": guess})
        if guess == key[word_id]:
            board.update(zip(cells(word), guess))
            board_version += 1
            remaining.remove(word)
            solved += 1
            misses = 0
        else:
            last_missed_at[word_id] = board_version
            misses += 1

    return {
        "persona": persona,
        "attempts": attempts,
        "gave_up": misses >= LIMIT[persona],
        "words_solved": solved,
    }
