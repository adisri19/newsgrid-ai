"""Clue judge: second LLM call verifying date grounding, recognizability, fairness, and fun."""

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
                    "about_news_date": {"type": "boolean"},
                    "event_dependent": {"type": "boolean"},
                    "recognizable": {"type": "boolean"},
                    "single_answer": {"type": "boolean"},
                    "factual_support": {"type": "boolean"},
                    "fair": {"type": "boolean"},
                    "matches_difficulty": {"type": "boolean"},
                    "fun": {"type": "integer"},
                    "approved": {"type": "boolean"},
                    "reason": {"type": "string"},
                },
                "required": [
                    "answer",
                    "about_news_date",
                    "event_dependent",
                    "recognizable",
                    "single_answer",
                    "factual_support",
                    "fair",
                    "matches_difficulty",
                    "fun",
                    "approved",
                    "reason",
                ],
            },
        }
    },
    "required": ["judgments"],
}

INSIDE_DIFFICULTY_CHECK = {
    1: "level='inside' difficulty 1: names the subject clearly using obvious context from SUPPORT.",
    2: "level='inside' difficulty 2: describes the subject indirectly (does NOT name the key proper noun/subject directly).",
    3: "level='inside' difficulty 3: describes the subject indirectly AND requires a detail from SUPPORT absent from HEADLINE.",
}

JUDGE_SYSTEM = (
    "You are a crossword editor judging and ranking daily news clues. "
    "Hard-reject (approved=false) ONLY for factual errors, wrong date/year, ambiguity, or answer leaks/giveaways:\n"
    "1. about_news_date=false: Clue or support is NOT about an event in the NEWS_DATE year on NEWS_DATE (undated background or earlier-year event).\n"
    "2. single_answer=false or factual_support=false: Ambiguous multi-answer clue or unsupported by SUPPORT.\n"
    "3. fair=false: Contains/leaks the answer, is a pure synonym giveaway (like 'concluding stage' -> FINALS), or violates level ('open' vs 'inside').\n"
    "Also set matches_difficulty=true/false according to INSIDE_DIFFICULTY (for 'open' clues, matches_difficulty is true iff solvable from HEADLINE alone). "
    "For dull (fun <= 2), niche (recognizable=false), general-knowledge (event_dependent=false), or matches_difficulty=false clues: "
    "score/flag them so better clues rank higher, do NOT hard-reject unless they violate rules 1-3."
)


def judge_clues(
    items: list[dict],
    news_date: str = "",
    inside_difficulty: int = 1,
    repeat: int = 0,
) -> tuple[list[dict], list[dict]]:
    """Judge a batch of drafted clues for `news_date` and `inside_difficulty`. Hard-rejects errors/wrong date/ambiguity/leaks."""
    if not items:
        return [], []
    eff_date = news_date or items[0]["source"]["published_date"]
    diff = max(1, min(3, int(inside_difficulty)))
    diff_desc = INSIDE_DIFFICULTY_CHECK[diff]
    lines = []
    for it in items:
        lines.append(
            f"- ANSWER={it['answer']} (len={len(it['answer'])}, topic={it['topic']}, level={it['level']})\n"
            f"  CLUE={it['clue']}\n"
            f"  HEADLINE={it['source']['title']}\n"
            f"  SUPPORT={it['supporting_sentence']}"
        )
    prompt = (
        f"NEWS_DATE: {eff_date}\n"
        f"INSIDE_DIFFICULTY: {diff} ({diff_desc})\n\n"
        "Judge each clue below:\n\n" + "\n".join(lines)
    )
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
            and j.get("about_news_date")
            and j.get("single_answer")
            and j.get("factual_support")
            and j.get("fair")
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
