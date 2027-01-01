"""Clue judge: second LLM call checking single answer, factual support, fairness, and fun."""

from .config import JUDGE_MODEL
from .llm import generate_json

JUDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "judgments": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "answer": {"type": "string"},
                    "single_answer": {"type": "boolean"},
                    "factual_support": {"type": "boolean"},
                    "fair": {"type": "boolean"},
                    "fun": {"type": "integer"},
                    "approved": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": [
                    "answer",
                    "single_answer",
                    "factual_support",
                    "fair",
                    "fun",
                    "approved",
                    "reason",
                ],
            },
        }
    },
    "required": ["judgments"],
}

JUDGE_SYSTEM = (
    "You are a strict crossword editor judging clues. "
    "Approve a clue ONLY if: (1) it points to a single clear answer of the given length (reject vague, generic, or multi-answer clues), "
    "(2) it is factually supported by the provided sentence/article and grounded in that day's event, "
    "(3) it is fair for its level ('open' should be solvable from headlines; 'inside' must require article body details, not general trivia) "
    "and never contains or trivially gives away the answer, and (4) it is genuinely engaging/fun (score 1-5; REJECT dull, dry, or textbook-like clues with fun <= 2)."
)


def judge_clues(items: list[dict], repeat: int = 0) -> tuple[list[dict], list[dict]]:
    """Judge a batch of drafted clues. Returns (approved_items, rejected_with_reasons)."""
    if not items:
        return [], []
    lines = []
    for it in items:
        lines.append(
            f"- ANSWER={it['answer']} (len={len(it['answer'])}, topic={it['topic']}, level={it['level']})\n"
            f"  CLUE={it['clue']}\n"
            f"  HEADLINE={it['source']['title']}\n"
            f"  SUPPORT={it['supporting_sentence']}"
        )
    prompt = "Judge each clue below:\n\n" + "\n".join(lines)
    res = generate_json(
        prompt,
        JUDGE_SCHEMA,
        model=JUDGE_MODEL,
        temperature=0.1,
        repeat=repeat,
        system=JUDGE_SYSTEM,
    )
    by_ans = {j["answer"].upper(): j for j in res.get("judgments", [])}
    approved, rejected = [], []
    for it in items:
        j = by_ans.get(it["answer"].upper())
        ok = bool(
            j
            and j.get("approved")
            and j.get("single_answer")
            and j.get("factual_support")
            and j.get("fair")
            and j.get("fun", 0) >= 3
        )
        if ok:
            item = dict(it)
            item["judge"] = j
            approved.append(item)
        else:
            rejected.append(
                {
                    "candidate": it,
                    "judgment": j or {"approved": False, "reason": "Missing from judge output"},
                }
            )
    return approved, rejected
