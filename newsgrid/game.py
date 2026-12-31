from . import player
from .grid import cells

LIMIT = {"sports_fan": 3, "entertainment_fan": 4, "current_affairs_fan": 6}


def packet(docs, persona):
    return [
        line
        for d in docs
        for line in [d["title"]] + (d["body"] if d["topic"] + "_fan" == persona else [])
    ]


def public(words):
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


def play(words, docs, persona):
    reading = player.index(packet(docs, persona))
    remaining = public(words)
    key = {w["id"]: w["answer"] for w in words}
    board, attempts = {}, []
    solved = misses = 0
    while remaining and misses < LIMIT[persona]:
        for w in remaining:
            w["pattern"] = "".join(board.get(p, ".") for p in cells(w))
        guess, number = player.choose(remaining, reading)
        word = next(w for w in remaining if w["id"] == number)
        remaining.remove(word)
        attempts.append({"word": number, "guess": guess})
        if guess == key[number]:
            board.update(zip(cells(word), guess))
            solved += 1
            misses = 0
        else:
            misses += 1
    return {
        "persona": persona,
        "attempts": attempts,
        "gave_up": misses == LIMIT[persona],
        "words_solved": solved,
    }
