"""Self-improvement loop: code metrics + number nudges + LLM-proposed lesson edits."""

from collections import Counter

from .config import LEARNER_MODEL, TOPICS
from .creator import distance
from .llm import generate_json

MAX_LESSONS = 10

LESSON_EDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "add": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "evidence": {"type": "string"},
                },
                "required": ["text", "evidence"],
            },
        },
        "remove_ids": {"type": "array", "items": {"type": "string"}},
        "reason": {"type": "string"},
    },
    "required": ["add", "remove_ids", "reason"],
}

LESSON_SYSTEM = (
    "You are calibrating crossword clue-writing lessons from play results. "
    "Target for every persona is 5 or 6 words solved out of 8. "
    "If all personas solved 5 or 6, propose NO changes (add=[], remove_ids=[]). "
    "Otherwise, propose at most 1 concise, actionable clue-writing lesson (or replace an ineffective one) "
    "grounded strictly in the observed failed clues, wrong guesses, and give-up points."
)


def measure_round(puzzle: dict) -> dict:
    """Measure solves, failed clues, wrong guesses, attempt order, and give-up points."""
    words = {w["id"]: w for w in puzzle["words"]}
    per_persona = {}
    for play in puzzle["plays"]:
        persona = play["persona"]
        order = []
        failed = []
        for idx, att in enumerate(play["attempts"], 1):
            w = words[att["word"]]
            correct = att["guess"] == w["answer"]
            order.append(
                {
                    "turn": idx,
                    "word": att["word"],
                    "topic": w["topic"],
                    "level": w.get("level", "inside"),
                    "correct": correct,
                    "guess": att["guess"],
                }
            )
            if not correct:
                failed.append(
                    {
                        "word": att["word"],
                        "topic": w["topic"],
                        "level": w.get("level", "inside"),
                        "clue": w["clue"],
                        "wrong_guess": att["guess"],
                    }
                )
        s = play["words_solved"]
        per_persona[persona] = {
            "words_solved": s,
            "in_band": 5 <= s <= 6,
            "distance": distance(s),
            "gave_up": play["gave_up"],
            "give_up_turn": len(play["attempts"]) if play["gave_up"] else None,
            "attempt_order": order,
            "failed_clues": failed,
        }
    scores = [p["words_solved"] for p in puzzle["plays"]]
    return {
        "puzzle_id": puzzle["puzzle_id"],
        "news_date": puzzle["news_date"],
        "scores": scores,
        "total_loss": sum(map(distance, scores)),
        "in_band": sum(5 <= s <= 6 for s in scores),
        "per_persona": per_persona,
    }


def nudge_numbers(policy: dict, puzzle: dict) -> tuple[dict, dict, dict, str]:
    """Adjust open_slots (and topics if saturated) only when personas are outside 5-6."""
    topics = dict(policy["topics"])
    open_slots = dict(policy["open_slots"])
    scores = [p["words_solved"] for p in puzzle["plays"]]
    if all(5 <= s <= 6 for s in scores):
        return topics, open_slots, {}, "All personas in target 5-6 band; numbers unchanged."

    votes = Counter()
    words = {w["id"]: w for w in puzzle["words"]}
    for play in puzzle["plays"]:
        n = play["words_solved"]
        if 5 <= n <= 6:
            continue
        for att in play["attempts"]:
            w = words[att["word"]]
            t = w["topic"]
            if t + "_fan" == play["persona"]:
                continue
            correct = att["guess"] == w["answer"]
            is_open = w.get("level") == "open"
            if n < 5 and not correct and not is_open and open_slots[t] < topics[t]:
                votes[t] += 5 - n
            elif n > 6 and correct and is_open and open_slots[t] > 0:
                votes[t] -= n - 6

    if votes and any(votes.values()):
        t = max(votes, key=lambda k: abs(votes[k]))
        delta = 1 if votes[t] > 0 else -1
        open_slots[t] += delta
        reason = f"Adjusted open_slots[{t}] by {delta:+d} (votes={dict(votes)})."
        return topics, open_slots, dict(votes), reason

    # If open_slots are saturated, nudge topic count by 1 toward the struggling area.
    struggling = [p["persona"].removesuffix("_fan") for p in puzzle["plays"] if p["words_solved"] < 5]
    easy = [p["persona"].removesuffix("_fan") for p in puzzle["plays"] if p["words_solved"] > 6]
    if struggling and easy:
        inc, dec = struggling[0], easy[0]
        if inc != dec and topics[inc] < 4 and topics[dec] > 1:
            topics[inc] += 1
            topics[dec] -= 1
            open_slots[dec] = min(open_slots[dec], topics[dec])
            return topics, open_slots, dict(votes), f"Shifted 1 slot from {dec} to {inc}."

    return topics, open_slots, dict(votes), "No actionable number change."


def learn(policy: dict, puzzle: dict, repeat: int = 0) -> tuple[dict, dict]:
    """Run one learning step: measure, nudge numbers, propose & apply lesson edits, return (new_policy, diff_log)."""
    meas = measure_round(puzzle)
    new_topics, new_open, votes, num_reason = nudge_numbers(policy, puzzle)

    lessons = [dict(l) for l in policy.get("lessons", [])]
    if meas["in_band"] == 3:
        edit_res = {"add": [], "remove_ids": [], "reason": "All personas in 5-6 band; no lesson edit needed."}
    else:
        prompt = (
            f"Current policy:\n"
            f"- topics: {policy['topics']}\n"
            f"- open_slots: {policy['open_slots']}\n"
            f"- lessons: {lessons}\n\n"
            f"Round measurements:\n{meas}\n\n"
            f"Propose concise lesson edits (max 1 addition) to help struggling personas reach 5-6 solves."
        )
        edit_res = generate_json(
            prompt,
            LESSON_EDIT_SCHEMA,
            model=LEARNER_MODEL,
            temperature=0.2,
            repeat=repeat,
            system=LESSON_SYSTEM,
        )

    remove_ids = set(edit_res.get("remove_ids", []))
    kept = [l for l in lessons if l["id"] not in remove_ids]
    next_num = max([int(l["id"][1:]) for l in lessons if l["id"].startswith("L") and l["id"][1:].isdigit()] or [0]) + 1
    added = []
    for item in edit_res.get("add", [])[:1]:
        text = item.get("text", "").strip()
        ev = item.get("evidence", "").strip()
        if text and ev:
            entry = {
                "id": f"L{next_num}",
                "text": text,
                "evidence": ev,
                "added_round": puzzle["puzzle_id"],
            }
            next_num += 1
            kept.append(entry)
            added.append(entry)
    kept = kept[-MAX_LESSONS:]

    new_policy = {
        "version": policy.get("version", 0) + 1,
        "topics": new_topics,
        "open_slots": new_open,
        "lessons": kept,
    }
    diff = {
        "version_before": policy.get("version", 0),
        "version_after": new_policy["version"],
        "topics_before": policy["topics"],
        "topics_after": new_topics,
        "open_slots_before": policy["open_slots"],
        "open_slots_after": new_open,
        "votes": votes,
        "number_reason": num_reason,
        "lessons_added": added,
        "lessons_removed": sorted(remove_ids),
        "lesson_reason": edit_res.get("reason", ""),
        "measurements": meas,
    }
    return new_policy, diff
