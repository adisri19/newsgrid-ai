import argparse
import hashlib
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import check_puzzle

from .creator import INITIAL, candidates, distance, learn, plan
from .game import LIMIT, play, public
from .grid import build, cells
from .news import load


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def write(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(data if isinstance(data, str) else json.dumps(data, indent=2) + "\n")
    os.replace(tmp, path)


def verify(p, docs=None):
    errors = check_puzzle.check(p)
    if errors:
        raise ValueError(errors)
    occupied = set()
    for w in public(p["words"]):
        occupied.update(cells(w))
    if occupied != {
        (r, c)
        for r, line in enumerate(p["grid"], 1)
        for c, ch in enumerate(line, 1)
        if ch != "#"
    }:
        raise ValueError("Unowned cells")
    if len({w["source"]["url"] for w in p["words"]}) != 8:
        raise ValueError("Repeated source")
    for w in p["words"]:
        if docs is not None:
            doc = next(d for d in docs if d["url"] == w["source"]["url"])
            fragment = (
                w["clue"]
                .removeprefix("… ")
                .removesuffix(" …")
                .replace("___", w["answer"])
            )
            if not any(
                fragment.lower() in line.lower()
                for line in [doc["title"]] + doc["body"]
            ):
                raise ValueError("Missing evidence: " + fragment)
    for x in p["plays"]:
        ids = [a["word"] for a in x["attempts"]]
        if len(ids) != len(set(ids)) or (len(ids) < 8 and not x["gave_up"]):
            raise ValueError("Invalid visit sequence")


def generate(name, day, docs, pool, state):
    grid, words = build(pool, plan(state))
    p = {
        "puzzle_id": name,
        "news_date": day,
        "grid": grid,
        "words": words,
        "plays": [play(words, docs, who) for who in LIMIT],
    }
    verify(p, docs)
    return p


def metrics(p):
    scores = [x["words_solved"] for x in p["plays"]]
    return {
        "scores": scores,
        "loss": sum(map(distance, scores)),
        "in_band": sum(5 <= s <= 6 for s in scores),
    }


def report(rows):
    lines = [
        "# Calibration results",
        "",
        "Scores follow sports, entertainment, current affairs. Loss sums distances to 5–6. H counts headline slots in that same order. Positive votes favor easier clues.",
        "",
        "|Date|Scores|Loss|Initial policy scores|Initial loss|H before|Votes|H after|",
        "|---|---|---|---|---|---|---|---|",
    ]

    def values(d):
        return "/".join(str(d.get(t, 0)) for t in INITIAL)

    for r in rows:
        a, b = r["actual"], r["baseline"]
        lines.append(
            f"|{r['day']}|{a['scores']}|{a['loss']}|{b['scores']}|{b['loss']}|{values(r['before'])}|{values(r['votes'])}|{values(r['after'])}|"
        )
    for key in ["actual", "baseline"]:
        lines.append(
            f"\n{key.capitalize()} total loss {sum(r[key]['loss'] for r in rows)}, in band {sum(r[key]['in_band'] for r in rows)}/{3 * len(rows)}."
        )
    return "\n".join(lines) + "\n"


def validate_history(rows, config, out, state=INITIAL):
    if len(rows) > len(config["dates"]):
        raise ValueError("Extra rounds")
    for i, r in enumerate(rows, 1):
        name = f"{config['mode']}-{i}"
        puzzle = json.loads((out / (name + ".json")).read_text())
        control = json.loads((out / f"baseline-{i}.json").read_text())
        for p in (puzzle, control):
            verify(p)
            if p["news_date"] != config["dates"][i - 1]:
                raise ValueError("Unexpected date")
        updated, votes = (
            learn(state, puzzle) if config["mode"] == "train" else (state, {})
        )
        if (
            r["day"] != puzzle["news_date"]
            or r["before"] != state
            or r["after"] != updated
            or r["votes"] != votes
            or r["puzzle"] != digest(puzzle)
            or r["control"] != digest(control)
            or r["actual"] != metrics(puzzle)
            or r["baseline"] != metrics(control)
        ):
            raise ValueError("Inconsistent checkpoint")
        state = updated
    return state


def run(args):
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    days = [date.fromisoformat(d) for d in args.dates]
    if len(set(days)) != len(days) or max(days) > today:
        raise ValueError("Use distinct nonfuture dates")
    code = digest({f.name: f.read_text() for f in Path(__file__).parent.glob("*.py")})
    state = INITIAL
    parent = None
    if args.mode == "final":
        if date.fromisoformat(args.submission_date) - timedelta(days=1) not in days:
            raise ValueError("Missing day before submission")
        checkpoint = json.loads(args.checkpoint.read_text())
        parent = digest(checkpoint)
        if (
            checkpoint["mode"] != "train"
            or checkpoint["code"] != code
            or len(checkpoint["rounds"]) != 5
            or set(checkpoint["dates"]) & set(args.dates)
        ):
            raise ValueError(
                "Need complete matching training checkpoint and unseen dates"
            )
        if len(set(checkpoint["dates"])) != 5:
            raise ValueError("Invalid training dates")
        state = validate_history(
            checkpoint["rounds"], checkpoint, args.checkpoint.parent
        )
    out = args.out
    config = {
        "mode": args.mode,
        "dates": args.dates,
        "code": code,
        "parent": parent,
        "submission_date": getattr(args, "submission_date", None),
    }
    out.mkdir(parents=True, exist_ok=True)
    path = out / "state.json"
    rows = []
    if any(out.iterdir()):
        if not args.resume or not path.exists():
            raise ValueError("Use a fresh directory or --resume")
        saved = json.loads(path.read_text())
        rows = saved.pop("rounds")
        validate_history(rows, config, out, state)
        if saved != config:
            raise ValueError("Run configuration changed")
    else:
        write(path, dict(config, rounds=[]))
    for i, day in enumerate(args.dates, 1):
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("Expected YYYY-MM-DD")
        name = f"{args.mode}-{i}"
        file = out / (name + ".json")
        base = out / ("baseline-" + str(i) + ".json")
        docs = load(day)
        if i <= len(rows):
            r = rows[i - 1]
            if (
                r["corpus"] != digest(docs)
                or r["before"] != state
                or r["puzzle"] != digest(json.loads(file.read_text()))
                or r["control"] != digest(json.loads(base.read_text()))
            ):
                raise ValueError("Changed round data")
            state = r["after"]
            continue
        pool = candidates(docs)
        puzzle = generate(name, day, docs, pool, state)
        updated, votes = learn(state, puzzle) if args.mode == "train" else (state, {})
        control = generate(base.stem, day, docs, pool, INITIAL)
        write(file, puzzle)
        write(base, control)
        rows.append(
            {
                "day": day,
                "actual": metrics(puzzle),
                "baseline": metrics(control),
                "before": state,
                "votes": votes,
                "after": updated,
                "corpus": digest(docs),
                "puzzle": digest(puzzle),
                "control": digest(control),
            }
        )
        print(day, metrics(puzzle), updated, flush=True)
        write(path, dict(config, rounds=rows))
        state = updated
    write(out / "results.md", report(rows))


def main():
    parser = argparse.ArgumentParser()
    cmds = parser.add_subparsers(dest="mode", required=True)
    for mode, n in [("train", 5), ("final", 3)]:
        cmd = cmds.add_parser(mode)
        cmd.add_argument("--dates", nargs=n, required=True)
        cmd.add_argument("--out", type=Path, required=True)
        cmd.add_argument("--resume", action="store_true")
        if mode == "final":
            cmd.add_argument("--submission-date", required=True)
            cmd.add_argument("--checkpoint", type=Path, required=True)
    cmd = cmds.add_parser("verify")
    cmd.add_argument("files", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        if args.mode == "verify":
            for file in args.files:
                verify(json.loads(file.read_text()))
                print("PASS", file)
        else:
            run(args)
    except (ValueError, KeyError, OSError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
