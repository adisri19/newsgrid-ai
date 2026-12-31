"""Stateless retrieval agent. No imports from creator or evaluator."""

import re


def index(packet):
    return [re.findall("[A-Z]+", line.upper()) for line in packet]


def guess(clue, pattern, reading):
    left, right = [re.findall("[A-Z]+", part.upper()) for part in clue.split("___")]
    scores = {}
    for tokens in reading:
        for i, token in enumerate(tokens):
            if len(token) != len(pattern) or not re.fullmatch(pattern, token):
                continue
            score = 0
            for context, nearby in (
                (left[::-1], tokens[max(0, i - 6) : i][::-1]),
                (right, tokens[i + 1 : i + 7]),
            ):
                for a, b in zip(context, nearby):
                    if a != b:
                        break
                    score += 1
            scores[token] = max(scores.get(token, 0), score)
    if "." not in pattern:
        return 100, pattern
    score, token = max(((v, k) for k, v in scores.items()), default=(0, ""))
    return (score, token) if score >= 2 else (0, "")


def choose(remaining, reading):
    return max(
        ((*guess(w["clue"], w["pattern"], reading), w["id"]) for w in remaining),
        key=lambda t: t[0],
    )[1:]
