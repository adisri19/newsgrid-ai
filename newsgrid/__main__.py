"""CLI runner for NewsGrid AI: one, train, evaluate, final, verify."""

import argparse
import hashlib
import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import check_puzzle

from .config import COMMITTED_LLM_CACHE_DIR, DATES, LIMIT, SUBMISSION_DATE
from .creator import INITIAL_POLICY, candidates, distance, plan
from .evaluate import run_evaluation
from .game import play, public
from .grid import build, cells
from .learn import learn
from .news import load


def digest(data) -> str:
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        data if isinstance(data, str) else json.dumps(data, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    os.replace(tmp, path)


def verify(p: dict, docs: list[dict] | None = None) -> None:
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

    docs_by_url = {d["url"]: d for d in docs} if docs is not None else None
    for w in p["words"]:
        if w["answer"].lower() in re.sub(r"[^a-z]", "", w["clue"].lower()):
            raise ValueError(f"Clue leak in {w['id']}")
        if docs_by_url is not None:
            doc = docs_by_url.get(w["source"]["url"])
            if not doc:
                raise ValueError(f"Missing source doc for {w['id']}")
            full = " ".join([doc["title"]] + doc["body"]).lower()
            if not re.search(rf"\b{w['answer'].lower()}\b", full):
                raise ValueError(f"Answer {w['answer']} missing from source {doc['url']}")

    words_by_id = {w["id"]: w for w in p["words"]}
    for x in p["plays"]:
        board_ver = 0
        last_missed = {}
        for a in x["attempts"]:
            wid = a["word"]
            if last_missed.get(wid, -1) >= board_ver:
                raise ValueError(f"{x['persona']} retried {wid} before letters changed")
            if a["guess"] == words_by_id[wid]["answer"]:
                board_ver += 1
            else:
                last_missed[wid] = board_ver


def generate(name: str, day: str, docs: list[dict], pool: dict, policy: dict, repeat: int = 0) -> dict:
    grid, words = build(pool, plan(policy))
    p = {
        "puzzle_id": name,
        "news_date": day,
        "grid": grid,
        "words": words,
        "plays": [play(words, docs, who, repeat=repeat) for who in LIMIT],
    }
    verify(p, docs)
    return p


def metrics(p: dict) -> dict:
    scores = [x["words_solved"] for x in p["plays"]]
    return {
        "scores": scores,
        "loss": sum(map(distance, scores)),
        "in_band": sum(5 <= s <= 6 for s in scores),
    }


def report(rows: list[dict]) -> str:
    lines = [
        "# Calibration results",
        "",
        "Scores follow sports, entertainment, current affairs. Loss sums distances to 5–6. Open counts open-level slots in that same order.",
        "",
        "|Date|Scores|Loss|Initial policy scores|Initial loss|Open before|Open after|Lessons|",
        "|---|---|---|---|---|---|---|---|",
    ]

    def values(d):
        return "/".join(str(d.get(t, 0)) for t in INITIAL_POLICY["open_slots"])

    for r in rows:
        a, b = r["actual"], r["baseline"]
        nb = values(r["before"]["open_slots"])
        na = values(r["after"]["open_slots"])
        n_les = len(r["after"].get("lessons", []))
        lines.append(
            f"|{r['day']}|{a['scores']}|{a['loss']}|{b['scores']}|{b['loss']}|{nb}|{na}|{n_les}|"
        )
    for key in ["actual", "baseline"]:
        lines.append(
            f"\n{key.capitalize()} total loss {sum(r[key]['loss'] for r in rows)}, "
            f"in band {sum(r[key]['in_band'] for r in rows)}/{3 * len(rows)}."
        )

    if any(r.get("diff") or r["before"].get("lessons") != r["after"].get("lessons") for r in rows):
        lines.extend(["", "## Lesson changes per round", ""])
        for i, r in enumerate(rows, 1):
            d = r.get("diff", {})
            before_by_id = {l["id"]: l for l in r["before"].get("lessons", []) if "id" in l}
            after_by_id = {l["id"]: l for l in r["after"].get("lessons", []) if "id" in l}
            added_by_id = {l["id"]: l for l in d.get("lessons_added", []) if "id" in l}
            for lid, l in after_by_id.items():
                if lid not in before_by_id and lid not in added_by_id:
                    added_by_id[lid] = l
            removed_ids = list(dict.fromkeys(d.get("lessons_removed", [])))
            for lid in before_by_id:
                if lid not in after_by_id and lid not in removed_ids:
                    removed_ids.append(lid)
            edited_ids = [
                lid for lid in after_by_id
                if lid in before_by_id and (
                    after_by_id[lid].get("text") != before_by_id[lid].get("text")
                    or after_by_id[lid].get("evidence") != before_by_id[lid].get("evidence")
                )
            ]

            lines.append(f"### Round {i} ({r['day']})")
            if not added_by_id and not edited_ids and not removed_ids:
                reason = d.get("lesson_reason", "no lesson changes")
                lines.append(f"- None ({reason})")
            else:
                for lid, l in added_by_id.items():
                    lines.append(f"- Added `{lid}`: {l['text']} (Evidence: {l['evidence']})")
                for lid in edited_ids:
                    lines.append(
                        f"- Edited `{lid}`: `{before_by_id[lid]['text']}` -> `{after_by_id[lid]['text']}`"
                    )
                for lid in removed_ids:
                    old_txt = before_by_id.get(lid, {}).get("text", "(text not recorded)")
                    lines.append(f"- Removed `{lid}`: {old_txt}")
                if d.get("lesson_reason"):
                    lines.append(f"- Reason: {d['lesson_reason']}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def validate_history(rows: list[dict], config: dict, out: Path, start_policy: dict = INITIAL_POLICY) -> dict:
    if len(rows) > len(config["dates"]):
        raise ValueError("Extra rounds")
    policy = start_policy
    for i, r in enumerate(rows, 1):
        name = f"{config['mode']}-{i}"
        puzzle = json.loads((out / (name + ".json")).read_text(encoding="utf-8"))
        control = json.loads((out / f"baseline-{i}.json").read_text(encoding="utf-8"))
        for p in (puzzle, control):
            verify(p)
            if p["news_date"] != config["dates"][i - 1]:
                raise ValueError("Unexpected date")
        if (
            r["day"] != puzzle["news_date"]
            or r["before"] != policy
            or r["puzzle"] != digest(puzzle)
            or r["control"] != digest(control)
            or r["actual"] != metrics(puzzle)
            or r["baseline"] != metrics(control)
        ):
            raise ValueError("Inconsistent checkpoint")
        policy = r["after"]
    return policy


def run(args) -> None:
    today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
    days = [date.fromisoformat(d) for d in args.dates]
    if len(set(days)) != len(days) or max(days) > today:
        raise ValueError("Use distinct nonfuture dates")
    code = digest({f.name: f.read_text(encoding="utf-8") for f in sorted(Path(__file__).parent.glob("*.py"))})
    policy = INITIAL_POLICY
    parent = None
    if args.mode == "final":
        if date.fromisoformat(args.submission_date) - timedelta(days=1) not in days:
            raise ValueError("Missing day before submission")
        checkpoint = json.loads(args.checkpoint.read_text(encoding="utf-8"))
        parent = digest(checkpoint)
        if (
            checkpoint["mode"] != "train"
            or checkpoint["code"] != code
            or len(checkpoint["rounds"]) != 5
            or set(checkpoint["dates"]) & set(args.dates)
        ):
            raise ValueError("Need complete matching training checkpoint and unseen dates")
        if len(set(checkpoint["dates"])) != 5:
            raise ValueError("Invalid training dates")
        policy = validate_history(checkpoint["rounds"], checkpoint, args.checkpoint.parent)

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
        saved = json.loads(path.read_text(encoding="utf-8"))
        rows = saved.pop("rounds")
        policy = validate_history(rows, config, out, policy)
        if saved != config:
            raise ValueError("Run configuration changed")
    else:
        write(path, dict(config, rounds=[]))
        write(out / "policy.json", policy)

    for i, day in enumerate(args.dates, 1):
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError("Expected YYYY-MM-DD")
        name = f"{args.mode}-{i}"
        file = out / (name + ".json")
        base = out / f"baseline-{i}.json"
        docs = load(day)
        if i <= len(rows):
            r = rows[i - 1]
            if (
                r["corpus"] != digest(docs)
                or r["puzzle"] != digest(json.loads(file.read_text(encoding="utf-8")))
                or r["control"] != digest(json.loads(base.read_text(encoding="utf-8")))
            ):
                raise ValueError("Changed round data")
            policy = r["after"]
            continue

        pool, trace = candidates(docs, policy, repeat=0)
        puzzle = generate(name, day, docs, pool, policy, repeat=0)
        if args.mode == "train":
            updated, diff = learn(policy, puzzle, repeat=0)
        else:
            updated, diff = policy, {}
        base_pool, _ = candidates(docs, INITIAL_POLICY, repeat=0)
        control = generate(base.stem, day, docs, base_pool, INITIAL_POLICY, repeat=0)
        write(file, puzzle)
        write(base, control)
        rows.append(
            {
                "day": day,
                "actual": metrics(puzzle),
                "baseline": metrics(control),
                "before": policy,
                "after": updated,
                "diff": diff,
                "trace": trace,
                "corpus": digest(docs),
                "puzzle": digest(puzzle),
                "control": digest(control),
            }
        )
        print(day, metrics(puzzle), f"v{updated['version']}", flush=True)
        write(path, dict(config, rounds=rows))
        write(out / "policy.json", updated)
        policy = updated

    write(out / "results.md", report(rows))


def main() -> None:
    parser = argparse.ArgumentParser(prog="newsgrid")
    cmds = parser.add_subparsers(dest="mode", required=True)

    for mode, n in [("train", 5), ("final", 3)]:
        cmd = cmds.add_parser(mode)
        cmd.add_argument("--dates", nargs=n, default=DATES[mode])
        cmd.add_argument("--out", type=Path, required=True)
        cmd.add_argument("--resume", action="store_true")
        if mode == "final":
            cmd.add_argument("--submission-date", default=SUBMISSION_DATE)
            cmd.add_argument("--checkpoint", type=Path, required=True)

    ev = cmds.add_parser("evaluate")
    ev.add_argument("--dates", nargs="+", default=DATES["eval"][:2])
    ev.add_argument("--checkpoint", type=Path, required=True)
    ev.add_argument("--out", type=Path, required=True)
    ev.add_argument("--repeats", type=int, default=2)
    ev.add_argument("--ablation", action="store_true")

    one = cmds.add_parser("one")
    one.add_argument("--date", default=DATES["dev"][0])
    one.add_argument("--out", type=Path, required=True)

    ver = cmds.add_parser("verify")
    ver.add_argument("files", type=Path, nargs="+")

    args = parser.parse_args()
    try:
        if args.mode == "verify":
            for file in args.files:
                verify(json.loads(file.read_text(encoding="utf-8")))
                print("PASS", file)
        elif args.mode == "evaluate":
            os.environ.setdefault("NEWSGRID_RECORD_DIR", str(COMMITTED_LLM_CACHE_DIR))
            ckpt = json.loads(args.checkpoint.read_text(encoding="utf-8"))
            final_policy = ckpt["rounds"][-1]["after"]
            res = run_evaluation(
                args.dates,
                final_policy,
                args.out,
                repeats=args.repeats,
                include_ablation=args.ablation,
            )
            print((args.out / "evaluation.md").read_text(encoding="utf-8"))
            _ = res
        elif args.mode == "one":
            docs = load(args.date)
            doc_counts = {t: sum(1 for d in docs if d["topic"] == t) for t in ("sports", "entertainment", "current_affairs")}
            pool, trace = candidates(docs, INITIAL_POLICY, repeat=0)
            clue_counts = {t: len(pool.get((t, True), [])) + len(pool.get((t, False), [])) for t in ("sports", "entertainment", "current_affairs")}
            try:
                grid, words = build(pool, plan(INITIAL_POLICY))
            except ValueError as err:
                raise ValueError(f"{err} | docs_per_topic={doc_counts} | approved_clues_per_topic={clue_counts}") from err
            puzzle = {
                "puzzle_id": f"dev-{args.date}",
                "news_date": args.date,
                "grid": grid,
                "words": words,
                "plays": [play(words, docs, who, repeat=0) for who in LIMIT],
            }
            verify(puzzle, docs)
            write(args.out / "puzzle.json", puzzle)
            write(args.out / "trace.json", trace)
            print("Generated", args.out / "puzzle.json", "trace:", {k: v for k, v in trace.items() if k != "sample_rejected"})
        else:
            os.environ.setdefault("NEWSGRID_RECORD_DIR", str(COMMITTED_LLM_CACHE_DIR))
            run(args)
    except (ValueError, KeyError, OSError, TypeError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
