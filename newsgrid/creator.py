"""LLM-backed crossword creator: candidate extraction, verification, clue writing, and judging."""

import re
from collections import defaultdict

from .config import CREATOR_MODEL, TOPICS
from .judge import judge_clues
from .llm import generate_json
from .news import _has_field_value

INITIAL_POLICY = {
    "version": 0,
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
    topic_docs = sorted(
        [d for d in docs if d["topic"] == topic],
        key=lambda d: (d.get("is_disaster", False), -d.get("avg_daily_views", 0.0)),
    )
    non_disaster = [d for d in topic_docs if not d.get("is_disaster")]
    if len(non_disaster) >= 4:
        return non_disaster[:12]
    # Keep at most 1 disaster doc unless non-disaster has < 2 entries so >= 3 URLs remain reachable.
    needed_disaster = max(1, 3 - len(non_disaster))
    disaster = [d for d in topic_docs if d.get("is_disaster")][:needed_disaster]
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
    if len(sentence) < 15 or _has_field_value(sentence):
        return None
    full_text = "\n".join(doc["body"])
    norm_full = _norm_ws(full_text)
    norm_sent = _norm_ws(sentence)
    if norm_sent not in norm_full:
        return None
    if not re.search(rf"\b{raw_ans.lower()}\b", norm_sent):
        return None
    level = cand.get("level", "inside")
    if level not in ("open", "inside"):
        level = "inside"
    in_headline = bool(re.search(rf"\b{raw_ans.lower()}\b", _norm_ws(doc["title"])))
    if level == "open" and not in_headline:
        level = "inside"
    return {
        "answer": raw_ans,
        "topic": doc["topic"],
        "level": level,
        "supporting_sentence": sentence,
        "is_disaster": bool(doc.get("is_disaster")),
        "avg_daily_views": float(doc.get("avg_daily_views", 0.0)),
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
            body_preview = " ".join(d["body"])[:1800]
            doc_blocks.append(
                f"URL: {d['url']}\nTOPIC: {d['topic']}\nHEADLINE: {d['title']}\nFULL_DATED_TEXT: {body_preview}"
            )
        day_str = chosen_docs[0]["published_date"]
        prompt = (
            f"From the {day_str} {topic} entries below, propose 22 distinct crossword answer candidates "
            f"strictly about {day_str}'s news event:\n"
            f"- Propose AT LEAST 9 'open' candidates where the exact answer word (3-9 A-Z letters) appears literally in HEADLINE AND in FULL_DATED_TEXT.\n"
            f"- Propose AT LEAST 11 'inside' candidates where the answer comes from FULL_DATED_TEXT and is NOT in HEADLINE.\n"
            f"Rules:\n"
            f"- Every candidate and supporting_sentence MUST come from FULL_DATED_TEXT and describe an event on {day_str}.\n"
            f"- Spread candidates across DIFFERENT source URLs (at most 3 candidates per URL).\n"
            f"- answer: single uppercase A-Z word, 3 to 9 letters (prefer 3 to 6 letters — easier to cross in a 9x9 grid).\n"
            f"- Pick recognizable words, well-known places/teams/titles, or familiar public figures; skip obscure names an ordinary reader wouldn't know, and avoid dull generic words (months, weekdays, PLAYERS, AGREEMENT, CONTRACTS, OFFICE, SEASON).\n"
            f"- topic: must be '{topic}'.\n"
            f"- source_url: exact URL from the article.\n"
            f"- supporting_sentence: exact verbatim sentence/entry copied from FULL_DATED_TEXT containing the answer.\n\n"
            + "\n\n---\n\n".join(doc_blocks)
        )
        res = generate_json(
            prompt,
            CANDIDATE_SCHEMA,
            model=CREATOR_MODEL,
            temperature=0.3,
            repeat=repeat,
        )
        topic_verified = []
        for cand in res.get("candidates", []):
            v = _verify_candidate(cand, docs_by_url)
            if v and (v["answer"], v["source"]["url"]) not in seen_pairs:
                seen_pairs.add((v["answer"], v["source"]["url"]))
                topic_verified.append(v)

        # If fewer than 6 open candidates across distinct URLs, run one focused open-only extraction pass.
        open_urls = {v["source"]["url"] for v in topic_verified if v["level"] == "open"}
        if len(open_urls) < 5:
            open_prompt = (
                f"From the {day_str} {topic} entries below, extract 12 'open' crossword candidates.\n"
                f"CRITICAL: Each answer MUST be a single 3-9 letter A-Z word that appears LITERALLY inside HEADLINE "
                f"AND inside supporting_sentence (verbatim from FULL_DATED_TEXT). Spread across DIFFERENT URLs.\n\n"
                + "\n\n---\n\n".join(doc_blocks)
            )
            open_res = generate_json(
                open_prompt,
                CANDIDATE_SCHEMA,
                model=CREATOR_MODEL,
                temperature=0.2,
                repeat=repeat,
            )
            for cand in open_res.get("candidates", []):
                cand["level"] = "open"
                v = _verify_candidate(cand, docs_by_url)
                if v and v["level"] == "open" and (v["answer"], v["source"]["url"]) not in seen_pairs:
                    seen_pairs.add((v["answer"], v["source"]["url"]))
                    topic_verified.append(v)

        # If fewer than 3 distinct source URLs are covered, extract from uncovered docs and
        # prepend them so single-URL dominance does not exhaust distinct-URL grid constraints.
        covered_urls = {v["source"]["url"] for v in topic_verified}
        if len(covered_urls) < 3:
            uncovered_docs = [d for d in chosen_docs if d["url"] not in covered_urls]
            if uncovered_docs:
                supp_blocks = [
                    f"URL: {d['url']}\nTOPIC: {d['topic']}\nHEADLINE: {d['title']}\nFULL_DATED_TEXT: {' '.join(d['body'])[:1800]}"
                    for d in uncovered_docs
                ]
                supp_prompt = (
                    f"From ONLY these uncovered {day_str} {topic} entries, propose 16 distinct crossword candidates "
                    f"(3-9 A-Z letters, mix of 'open' and 'inside') strictly about {day_str}'s news.\n"
                    f"Spread candidates across ALL different URLs below (at most 3 per URL) with verbatim supporting_sentence from FULL_DATED_TEXT.\n\n"
                    + "\n\n---\n\n".join(supp_blocks)
                )
                supp_res = generate_json(
                    supp_prompt,
                    CANDIDATE_SCHEMA,
                    model=CREATOR_MODEL,
                    temperature=0.3,
                    repeat=repeat,
                )
                supp_verified = []
                per_url = defaultdict(int)
                for cand in supp_res.get("candidates", []):
                    v = _verify_candidate(cand, docs_by_url)
                    if v and (v["answer"], v["source"]["url"]) not in seen_pairs and per_url[v["source"]["url"]] < 3:
                        seen_pairs.add((v["answer"], v["source"]["url"]))
                        per_url[v["source"]["url"]] += 1
                        supp_verified.append(v)
                topic_verified = supp_verified + topic_verified

        verified.extend(topic_verified)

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
        "2. Every clue MUST depend on THAT DAY'S news event (who/what/where/outcome). NEVER write pure general-knowledge clues (e.g. 'state of a city') or synonym giveaways (e.g. 'concluding stage' for FINALS).\n"
        "3. 'open' clues should be solvable by someone who read the HEADLINE; 'inside' clues should require a detail from SUPPORT that is NOT in HEADLINE.\n"
        "4. Make clues witty, natural, and unambiguous.\n"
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

    news_date = docs[0]["published_date"]
    drafted = write_clues(selected, lessons, repeat=repeat)
    approved, rejected = judge_clues(drafted, news_date=news_date, repeat=repeat)

    # Replace rejected clues using reserve candidates.
    replacements_pool = reserve[:16]
    if replacements_pool:
        redrafted = write_clues(replacements_pool, lessons, repeat=repeat + 100)
        reapproved, rerejected = judge_clues(redrafted, news_date=news_date, repeat=repeat + 100)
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
        pool[k].sort(
            key=lambda x: (
                x.get("is_disaster", False),
                -int(x.get("judge", {}).get("event_dependent", True)),
                -int(x.get("judge", {}).get("recognizable", True)),
                -x.get("judge", {}).get("fun", 3),
                -x.get("avg_daily_views", 0.0),
            )
        )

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
