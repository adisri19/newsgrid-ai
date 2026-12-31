import re
from collections import Counter, defaultdict

from .news import SECTIONS

TOPICS = tuple(SECTIONS)
INITIAL = dict(zip(TOPICS, (1, 1, 0)))
TOTAL = dict(zip(TOPICS, (3, 3, 2)))
STOP = set(
    "WHILE PLEASE MONDAY TUESDAY WEDNESDAY THURSDAY FRIDAY SATURDAY SUNDAY HOWEVER THEN LATER WHEN DECEMBER JANUARY FEBRUARY MARCH APRIL JUNE JULY AUGUST SEPTEMBER OCTOBER NOVEMBER THE AND WITH FOR FROM INTO THAT THIS HAVE HAD ARE WAS WERE HAS NOT HER HIM HIS ITS SHE THEY WHO HOW WHY WHAT ALL NEW ONE TWO BUT OUT MAY WILL CAN WOULD COULD THEIR AFTER MORE OVER THAN FIRST LAST YEAR SAID SAYS ALSO WHEN BEEN ABOUT THERE WHICH SOME ONLY MOST OTHER NOW JUST BEST DAY TIME BACK LIKE THEM OUR YOU YOUR THESE THOSE VERY EVEN OFF GET GOT BEFORE SINCE WHERE THEN STILL AGAINST WELL SUCH THROUGH MAKE MADE BEING UNDER TAKE DOWN REVIEW".split()
)


def candidates(docs):
    pool = defaultdict(list)
    for doc in docs:
        source = {k: doc[k] for k in ("title", "url", "published_date")}
        title = doc["title"]
        counts = Counter(re.findall("[A-Z]+", " ".join(doc["body"]).upper()))
        for depth, line in enumerate([title] + doc["body"][:6]):
            if re.search(
                r"please |tell us|share your|sign up|fill in|this form|your response|contact us",
                line,
                re.IGNORECASE,
            ):
                continue
            tokens = list(re.finditer(r"\S+", line))
            for i, match in enumerate(tokens[:45]):
                part = re.fullmatch(r"[^\w]*([a-zA-Z]{3,9})(?:[’']s)?[^\w]*", match[0])
                if not part:
                    continue
                raw = part[1]
                a = raw.upper()
                if (
                    a in STOP
                    or (depth and a in title.upper())
                    or (not depth and not counts[a])
                ):
                    continue
                if depth and (not raw[0].isupper() or counts[a] < 2):
                    continue
                start = match.start() + part.start(1)
                lo, hi = max(0, i - 5), min(len(tokens), i + 6)
                if hi - lo < 6:
                    continue
                clue = ("… " if lo else "") + line[tokens[lo].start() : start] + "___"
                clue += line[start + len(a) : tokens[hi - 1].end()] + (
                    " …" if hi < len(tokens) else ""
                )
                if a in re.sub("[^A-Z]", "", clue.upper()):
                    continue
                score = (
                    3 * raw[0].isupper()
                    + min(counts[a], 6)
                    - abs(len(a) - 5)
                    - depth / 2
                    + min(i, len(tokens) - 1 - i, 3) / 2
                )
                item = {
                    "answer": a,
                    "clue": clue,
                    "topic": doc["topic"],
                    "source": source,
                }
                pool[doc["topic"], depth == 0].append((score, item))
    return {
        k: [w for _, w in sorted(v, key=lambda x: -x[0])[:100]] for k, v in pool.items()
    }


def plan(state):
    return [(t, i < state[t]) for i in range(3) for t in TOPICS if i < TOTAL[t]]


def distance(n):
    return max(0, 5 - n, n - 6)


def learn(state, puzzle):
    # One swap per round. Favor changes benefiting readers outside the topic.
    votes = Counter()
    words = {w["id"]: w for w in puzzle["words"]}
    for play in puzzle["plays"]:
        n = play["words_solved"]
        for attempt in play["attempts"]:
            w = words[attempt["word"]]
            t = w["topic"]
            if t + "_fan" == play["persona"]:
                continue
            correct = attempt["guess"] == w["answer"]
            headline = w["answer"] in w["source"]["title"].upper()
            if n < 5 and not correct and not headline and state[t] < TOTAL[t]:
                votes[t] += 5 - n
            if n > 6 and correct and headline and state[t] > 0:
                votes[t] -= n - 6
    updated = state.copy()
    if votes and any(votes.values()):
        t = max(votes, key=lambda k: abs(votes[k]))
        updated[t] += 1 if votes[t] > 0 else -1
    return updated, dict(votes)
