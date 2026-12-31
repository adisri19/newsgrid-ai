"""Grow a connected component from matching letters, using immutable branches."""

DIRECTIONS = {"across": (0, 1), "down": (1, 0)}


def cells(word):
    dy, dx = DIRECTIONS[word["direction"]]
    return [(word["row"] + i * dy, word["col"] + i * dx) for i in range(word["length"])]


def placements(board, used, entry):
    answer = entry["answer"]
    for direction, (dy, dx) in DIRECTIONS.items():
        starts = {
            (r - i * dy, c - i * dx)
            for (r, c), letter in board.items()
            for i, ch in enumerate(answer)
            if ch == letter
        }
        if not board:
            starts = {(5, 5 - len(answer) // 2)} if dx else set()
        for r, c in sorted(starts):
            n = len(answer)
            if min(r, c) < 1 or max(r + (n - 1) * dy, c + (n - 1) * dx) > 9:
                continue
            if (r - dy, c - dx) in board or (r + n * dy, c + n * dx) in board:
                continue
            line = {(r + i * dy, c + i * dx): ch for i, ch in enumerate(answer)}
            for (y, x), ch in line.items():
                if (y, x) in board:
                    if board[y, x] != ch or (y, x, direction) in used:
                        break
                elif (y - dx, x - dy) in board or (y + dx, x + dy) in board:
                    break
            else:
                yield (
                    board | line,
                    used | {(y, x, direction) for y, x in line},
                    dict(entry, row=r, col=c, direction=direction),
                )


def build(pool, plan):
    nodes = 0

    def visit(board, used, words, slots):
        nonlocal nodes
        nodes += 1
        if not slots:
            return board, words
        answers = {w["answer"] for w in words}
        urls = {w["source"]["url"] for w in words}
        for slot in dict.fromkeys(slots):
            remaining = slots.copy()
            remaining.remove(slot)
            for entry in pool[slot]:
                if nodes > 3500:
                    return
                if entry["answer"] in answers or entry["source"]["url"] in urls:
                    continue
                if any(
                    entry["answer"] in w["clue"].upper()
                    or w["answer"] in entry["clue"].upper()
                    for w in words
                ):
                    continue
                for b, u, w in placements(board, used, entry):
                    result = visit(b, u, words + [w], remaining)
                    if result:
                        return result

    # Distribute the search budget across alternative central anchors.
    for i in range(len(plan)):
        nodes = 0
        result = visit({}, set(), [], plan[i:] + plan[:i])
        if result:
            break
    else:
        raise ValueError(f"Layout search exhausted for {plan}")
    board, words = result
    grid = ["".join(board.get((r, c), "#") for c in range(1, 10)) for r in range(1, 10)]
    starts = sorted({(w["row"], w["col"]) for w in words})
    for w in words:
        number = starts.index((w["row"], w["col"])) + 1
        w["id"] = str(number) + w["direction"][0].upper()
    return grid, sorted(words, key=lambda w: w["id"])
