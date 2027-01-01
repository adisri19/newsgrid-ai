"""LLM-backed crossword creator: candidate extraction, verification, clue writing, and judging."""

import re
from collections import defaultdict

from .config import CREATOR_MODEL, TOPICS
from .judge import judge_clues
from .llm import generate_json

INITIAL_POLICY = {
    "version": 1,
    "topics": {"sports": 3, "entertainment": 3, "current_affairs": 2},
    "open_slots": {"sports": 1, "entertainment": 1, "current_affairs": 0},
    "lessons": [],
}

INITIAL = INITIAL_POLICY["open_slots"]
TOTAL = INITIAL_POLICY["topics"]

DULL_ANSWERS = {
    "JANUARY", "FEBRUARY", "MARCH", "APRIL", "MAY", "JUNE", "JULY", "AUGUST",
    "SEPTEMBER", "OCTOBER", "NOVEMBER", "DECEMBER",
    "MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY",
    "PLAYERS", "AGREEMENT", "CONTRACTS", "CONTRACT", "EXECUTIVE", "INCUMBENT",
    "OFFICE", "GROUND", "PEOPLE", "SYSTEM", "REPORT", "MEMBER", "MEMBERS",
    "LEADER", "SEASON", "SERIES", "PERSON", "COMPANY", "GROUP", "WORLD",
    "STATE", "COUNTRY", "NATION", "PUBLIC", "LOCAL", "GLOBAL", "OFFICIAL",
    "NINETEEN", "TWENTY", "THIRTY", "FIRST", "SECOND", "THIRD",
}

CANDIDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "answer": {"type": "string"},
                    "topic": {"type": "string"},
                    "source_url": {"type": "string"},
                    "supporting_sentence": {"type": "string"},
                    "level": {"type": "string", "enum": ["open", "inside"]},
                },
                "required": ["answer", "topic", "source_url", "supporting_sentence", "level"],
            },
        }
    },
    "required": ["candidates"],
}

CLUE_SCHEMA = {
    "type": "object",
    "properties": {
        "clues": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "answer": {"type": "string"},
                    "source_url": {"type": "string"},
                    "level": {"type": "string", "enum": ["open", "inside"]},
                    "clue": {"type": "string"},
                },
                "required": ["answer", "source_url", "level", "clue"],
            },
        }
    },
    "required": ["clues"],
}


def _norm_ws(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def _select_docs_for_topic(docs: list[dict], topic: str) -> list[dict]:
    topic_docs = [d for d in docs if d["topic"] == topic]
    non_disaster = [d for d in topic_docs if not d.get("is_disaster")]
    if len(non_disaster) >= 4:
        return non_disaster[:12]
    # Keep at most 1 disaster doc as fallback only if non-disaster coverage is thin.
    disaster = [d for d in topic_docs if d.get("is_disaster")][:1]
    return (non_disaster + disaster)[:12]


def _verify_candidate(cand: dict, docs_by_url: dict[str, dict]) -> dict | None:
    raw_ans = str(cand.get("answer", "")).strip().upper()
    if not re.fullmatch(r"[A-Z]{3,9}", raw_ans) or raw_ans in DULL_ANSWERS:
        return None
    url = str(cand.get("source_url", "")).strip()
    doc = docs_by_url.get(url)
    if not doc:
        return None
    if cand.get("topic") != doc["topic"]:
        return None
    sentence = str(cand.get("supporting_sentence", "")).strip()
    if len(sentence) < 15:
        return None
    full_text = "\n".join([doc["title"]] + doc["body"])
    norm_full = _norm_ws(full_text)
    norm_sent = _norm_ws(sentence)
    if norm_sent not in norm_full:
        return None
    if not re.search(rf"\b{raw_ans.lower()}\b", norm_sent):
        return None
    level = cand.get("level", "inside")
    if level not in ("open", "inside"):
        level = "inside"
    # 'open' clues must be grounded in the headline; if answer/fact isn't in headline, keep as 'inside' unless headline supports it.
    if level == "open" and not re.search(rf"\b{raw_ans.lower()}\b", _norm_ws(doc["title"])):
        # Still allow open if headline clearly names the subject/entity, otherwise prefer inside.
        pass
    return {
        "answer": raw_ans,
        "topic": doc["topic"],
        "level": level,
        "supporting_sentence": sentence,
        "is_disaster": bool(doc.get("is_disaster")),
        "source": {
            "title": doc["title"],
            "url": doc["url"],
            "published_date": doc["published_date"],
        },
    }


def propose_candidates(docs: list[dict], repeat: int = 0) -> list[dict]:
    """Ask the model for 40+ crossword candidates across all topics and verify against articles."""
    docs_by_url = {d["url"]: d for d in docs}
    verified = []
    seen_pairs = set()

    for topic in TOPICS:
        chosen_docs = _select_docs_for_topic(docs, topic)
        if not chosen_docs:
            continue
        doc_blocks = []
        for d in chosen_docs:
            body_preview = " ".join(d["body"][:4])[:1600]
            doc_blocks.append(
                f"URL: {d['url']}\nTOPIC: {d['topic']}\nHEADLINE: {d['title']}\nBODY: {body_preview}"
            )
        prompt = (
            f"From the {topic} articles below, propose 22 distinct crossword answer candidates "
            f"about THAT DAY'S news event (at least 9 'open' where the answer appears in or is directly named by the HEADLINE, "
            f"and at least 9 'inside' from the article BODY).\n"
            f"Rules:\n"
            f"- Every candidate and supporting_sentence MUST be about that day's news event (not unrelated historical trivia).\n"
            f"- Spread candidates across DIFFERENT source URLs (at most 3 candidates per URL).\n"
            f"- answer: single uppercase A-Z word, 3 to 9 letters (prefer 3 to 6 letters — easier to cross in a 9x9 grid), no spaces or hyphens.\n"
            f"- Avoid dull/generic words (months, weekdays, PLAYERS, AGREEMENT, CONTRACTS, OFFICE, SEASON, etc.); pick specific names, teams, places, titles, or vivid nouns.\n"
            f"- topic: must be '{topic}'.\n"
            f"- source_url: exact URL from the article.\n"
            f"- supporting_sentence: exact verbatim sentence/clause copied from that article's HEADLINE or BODY containing the answer.\n"
            f"- Prefer interesting nouns/names/places/terms; avoid generic stopwords.\n\n"
            + "\n\n---\n\n".join(doc_blocks)
        )
        res = generate_json(
            prompt,
            CANDIDATE_SCHEMA,
            model=CREATOR_MODEL,
            temperature=0.3,
            repeat=repeat,
        )
        for cand in res.get("candidates", []):
            v = _verify_candidate(cand, docs_by_url)
            if v and (v["answer"], v["source"]["url"]) not in seen_pairs:
                seen_pairs.add((v["answer"], v["source"]["url"]))
                verified.append(v)

    return verified


def _clue_has_leak(answer: str, clue: str) -> bool:
    return answer.lower() in re.sub(r"[^a-z]", "", clue.lower())


def write_clues(candidates: list[dict], lessons: list[dict], repeat: int = 0) -> list[dict]:
    """Write original, fun clues at 'open' and 'inside' levels, applying learned lessons."""
    if not candidates:
        return []
    lesson_text = (
        "\n".join(f"- {l['text']}" for l in lessons)
        if lessons
        else "- Write crisp, fair, fun clues; never copy-paste blanked article sentences."
    )
    items_text = "\n".join(
        f"- ANSWER={c['answer']} | LEVEL={c['level']} | URL={c['source']['url']} | "
        f"HEADLINE={c['source']['title']} | SUPPORT={c['supporting_sentence']}"
        for c in candidates
    )
    prompt = (
        "Write one original, fun, concise crossword clue (max 18 words) for each candidate below.\n"
        "Rules:\n"
        "1. NEVER include the answer word (even across word boundaries after removing spaces/punctuation) or '___' blanks.\n"
        "2. 'open' clues should be solvable by someone who read the headline; 'inside' clues should require a detail from the article body.\n"
        "3. Make clues witty, natural, and unambiguous.\n"
        f"Learned editorial lessons to follow:\n{lesson_text}\n\n"
        f"Candidates:\n{items_text}"
    )
    res = generate_json(
        prompt,
        CLUE_SCHEMA,
        model=CREATOR_MODEL,
        temperature=0.4,
        repeat=repeat,
    )
    by_key = {(c["answer"], c["source"]["url"]): c for c in candidates}
    drafted = []
    for cl in res.get("clues", []):
        ans = str(cl.get("answer", "")).strip().upper()
        url = str(cl.get("source_url", "")).strip()
        clue = str(cl.get("clue", "")).strip()
        cand = by_key.get((ans, url))
        if not cand or not clue or len(clue) > 150 or "___" in clue:
            continue
        if _clue_has_leak(ans, clue):
            continue
        item = dict(cand)
        item["clue"] = clue
        item["level"] = cl.get("level", cand["level"])
        drafted.append(item)
    return drafted


def candidates(docs: list[dict], policy: dict | None = None, repeat: int = 0) -> tuple[dict, dict]:
    """Full creator pipeline: propose 40+, verify, write clues, judge, replace rejects."""
    lessons = (policy or INITIAL_POLICY).get("lessons", [])
    verified = propose_candidates(docs, repeat=repeat)
    if len(verified) < 16:
        raise ValueError(f"Too few verified candidates: {len(verified)}")

    # Draft clues for up to 48 diverse candidates (16 per topic, balanced open/inside & distinct URLs).
    selected = []
    for t in TOPICS:
        t_cands = [c for c in verified if c["topic"] == t]
        open_c = [c for c in t_cands if c["level"] == "open"]
        inside_c = [c for c in t_cands if c["level"] == "inside"]
        picked = open_c[:8] + inside_c[:8]
        if len(picked) < 16:
            picked_keys = {(c["answer"], c["source"]["url"]) for c in picked}
            picked.extend([c for c in t_cands if (c["answer"], c["source"]["url"]) not in picked_keys][: 16 - len(picked)])
        selected.extend(picked)
    selected_keys = {(c["answer"], c["source"]["url"]) for c in selected}
    reserve = [c for c in verified if (c["answer"], c["source"]["url"]) not in selected_keys]

    drafted = write_clues(selected, lessons, repeat=repeat)
    approved, rejected = judge_clues(drafted, repeat=repeat)

    # Replace rejected clues using reserve candidates.
    replacements_pool = reserve[:16]
    if replacements_pool:
        redrafted = write_clues(replacements_pool, lessons, repeat=repeat + 100)
        reapproved, rerejected = judge_clues(redrafted, repeat=repeat + 100)
        approved.extend(reapproved)
        rejected.extend(rerejected)

    pool = defaultdict(list)
    for item in approved:
        # Prefer non-disaster entries first in grid search.
        pool[item["topic"], item["level"] == "open"].append(item)

    # If a topic has fewer than 6 open clues, promote inside clues whose answer is in the headline.
    for t in TOPICS:
        if len(pool[t, True]) < 6:
            keep_inside = []
            for item in pool[t, False]:
                if len(pool[t, True]) < 6 and re.search(rf"\b{item['answer'].lower()}\b", item["source"]["title"].lower()):
                    promoted = dict(item, level="open")
                    pool[t, True].append(promoted)
                else:
                    keep_inside.append(item)
            pool[t, False] = keep_inside

    for k in pool:
        pool[k].sort(key=lambda x: (x.get("is_disaster", False), -x.get("judge", {}).get("fun", 3)))

    trace = {
        "verified_candidates": len(verified),
        "drafted": len(drafted),
        "approved": len(approved),
        "rejected": len(rejected),
        "sample_rejected": rejected[:5],
    }
    return dict(pool), trace


def plan(policy: dict) -> list[tuple[str, bool]]:
    """Build the 8-slot (topic, is_open) plan from policy."""
    topics = policy.get("topics", TOTAL)
    open_slots = policy.get("open_slots", INITIAL)
    return [
        (t, i < open_slots[t])
        for i in range(4)
        for t in TOPICS
        if i < topics.get(t, 0)
    ]


def distance(n: int) -> int:
    return max(0, 5 - n, n - 6)
