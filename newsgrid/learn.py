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
                    "direction": {"type": "string", "enum": ["harder", "easier"]},
                    "evidence": {"type": "string"},
                },
                "required": ["text", "direction", "evidence"],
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
    "grounded strictly in the observed failed clues, wrong guesses, and give-up points. "
    "Every new lesson MUST explicitly declare direction='harder' (when personas scored >6) or direction='easier' (when personas scored <5)."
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


def _pick_topic(candidates: list[str], votes: Counter, open_slots: dict[str, int], prefer_high: bool) -> str:
    return max(
        candidates,
        key=lambda t: (
            votes[t],
            open_slots[t] if prefer_high else -open_slots[t],
            -TOPICS.index(t),
        ),
    )


def nudge_numbers(policy: dict, puzzle: dict) -> tuple[dict, dict, int, dict, str]:
    """One-step difficulty controller using play results: reduce open_slots -> raise inside_difficulty, or reverse."""
    topics = dict(policy["topics"])
    open_slots = dict(policy["open_slots"])
    inside_difficulty = max(1, min(3, int(policy.get("inside_difficulty", 1))))
    scores = [p["words_solved"] for p in puzzle["plays"]]
    if all(5 <= s <= 6 for s in scores):
        return topics, open_slots, inside_difficulty, {}, "All personas in target 5-6 band; numbers unchanged."

    words = {w["id"]: w for w in puzzle["words"]}
    harder_votes: Counter[str] = Counter()
    easier_votes: Counter[str] = Counter()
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
            if n > 6 and correct and is_open:
                harder_votes[t] += n - 6
            elif n < 5 and not correct and not is_open:
                easier_votes[t] += 5 - n

    too_easy = sum(max(0, s - 6) for s in scores)
    too_hard = sum(max(0, 5 - s) for s in scores)
    step_harder = too_easy >= too_hard if (too_easy and too_hard) else bool(too_easy)

    if step_harder:
        reducible = [t for t in TOPICS if open_slots[t] > 0]
        if reducible:
            t = _pick_topic(reducible, harder_votes, open_slots, prefer_high=True)
            open_slots[t] -= 1
            return (
                topics,
                open_slots,
                inside_difficulty,
                dict(harder_votes),
                f"Persona above 6 (excess={too_easy}, deficit={too_hard}): reduced open_slots[{t}] by -1.",
            )
        if inside_difficulty < 3:
            inside_difficulty += 1
            return (
                topics,
                open_slots,
                inside_difficulty,
                {},
                f"Persona above 6 and open_slots=0: raised inside_difficulty to {inside_difficulty}.",
            )
        return topics, open_slots, inside_difficulty, {}, "Already at minimum open_slots and maximum inside_difficulty (3)."

    # Reverse step: lower inside_difficulty first, then raise open_slots.
    if inside_difficulty > 1:
        inside_difficulty -= 1
        return (
            topics,
            open_slots,
            inside_difficulty,
            {},
            f"Persona below 5 (deficit={too_hard}, excess={too_easy}): lowered inside_difficulty to {inside_difficulty}.",
        )
    raisable = [t for t in TOPICS if open_slots[t] < topics[t]]
    if raisable:
        t = _pick_topic(raisable, easier_votes, open_slots, prefer_high=False)
        open_slots[t] += 1
        return (
            topics,
            open_slots,
            inside_difficulty,
            dict(easier_votes),
            f"Persona below 5 and inside_difficulty=1: raised open_slots[{t}] by +1.",
        )
    return topics, open_slots, inside_difficulty, {}, "Already at inside_difficulty=1 and maximum open_slots."


def learn(policy: dict, puzzle: dict, repeat: int = 0) -> tuple[dict, dict]:
    """Run one learning step: measure, nudge numbers, propose & apply directional lesson edits."""
    meas = measure_round(puzzle)
    old_diff = max(1, min(3, int(policy.get("inside_difficulty", 1))))
    new_topics, new_open, new_diff, votes, num_reason = nudge_numbers(policy, puzzle)

    scores = meas["scores"]
    allowed_dirs = set()
    if any(s > 6 for s in scores):
        allowed_dirs.add("harder")
    if any(s < 5 for s in scores):
        allowed_dirs.add("easier")

    lessons = [dict(l) for l in policy.get("lessons", [])]
    if not allowed_dirs:
        edit_res = {"add": [], "remove_ids": [], "reason": "All personas in 5-6 band; no lesson edit needed."}
    else:
        prompt = (
            f"Current policy:\n"
            f"- topics: {policy['topics']}\n"
            f"- open_slots: {policy['open_slots']}\n"
            f"- inside_difficulty: {old_diff} (1=direct, 2=indirect, 3=indirect+article-detail)\n"
            f"- lessons: {lessons}\n\n"
            f"Allowed new lesson direction(s) from this round's scores {scores}: {sorted(allowed_dirs)}\n\n"
            f"Round measurements:\n{meas}\n\n"
            "Propose concise lesson edits (max 1 addition) strictly matching one of the allowed directions."
        )
        edit_res = generate_json(
            prompt,
            LESSON_EDIT_SCHEMA,
            model=LEARNER_MODEL,
            temperature=0.2,
            repeat=repeat,
            system=LESSON_SYSTEM,
        )

    remove_ids = set(edit_res.get("remove_ids", [])) if allowed_dirs else set()
    kept = [l for l in lessons if l["id"] not in remove_ids]
    next_num = max([int(l["id"][1:]) for l in lessons if l["id"].startswith("L") and l["id"][1:].isdigit()] or [0]) + 1
    added = []
    rejected_lessons = []
    for item in (edit_res.get("add", [])[:1] if allowed_dirs else []):
        text = item.get("text", "").strip()
        direction = str(item.get("direction", "")).strip().lower()
        ev = item.get("evidence", "").strip()
        if not text or not ev or direction not in ("harder", "easier"):
            rejected_lessons.append({"item": item, "reason": "Missing text, evidence, or valid direction"})
            continue
        if direction not in allowed_dirs:
            rejected_lessons.append({"item": item, "reason": f"Direction '{direction}' incompatible with scores {scores}"})
            continue
        entry = {
            "id": f"L{next_num}",
            "text": text,
            "direction": direction,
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
        "inside_difficulty": new_diff,
        "lessons": kept,
    }
    diff = {
        "version_before": policy.get("version", 0),
        "version_after": new_policy["version"],
        "topics_before": policy["topics"],
        "topics_after": new_topics,
        "open_slots_before": policy["open_slots"],
        "open_slots_after": new_open,
        "inside_difficulty_before": old_diff,
        "inside_difficulty_after": new_diff,
        "votes": votes,
        "number_reason": num_reason,
        "lessons_added": added,
        "lessons_removed": sorted(remove_ids),
        "rejected_lessons": rejected_lessons,
        "lesson_reason": edit_res.get("reason", ""),
        "measurements": meas,
    }
    return new_policy, diff
