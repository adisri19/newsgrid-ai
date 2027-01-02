"""Held-out evaluation: initial vs final vs final-without-lessons across repeats."""

import json
import math
from pathlib import Path

from .config import LIMIT
from .creator import INITIAL_POLICY, candidates, distance, plan
from .game import play
from .grid import build
from .news import load


def _mean_std(vals: list[float]) -> tuple[float, float]:
    if not vals:
        return 0.0, 0.0
    m = sum(vals) / len(vals)
    var = sum((x - m) ** 2 for x in vals) / len(vals)
    return m, math.sqrt(var)


def _eval_one(name: str, day: str, docs: list[dict], policy: dict, repeat: int) -> dict:
    pool, trace = candidates(docs, policy, repeat=repeat)
    grid, words = build(pool, plan(policy))
    plays = [play(words, docs, persona, repeat=repeat) for persona in LIMIT]
    return {
        "puzzle_id": name,
        "news_date": day,
        "repeat": repeat,
        "grid": grid,
        "words": words,
        "plays": plays,
        "trace": trace,
    }


def summarize_policy(records: list[dict]) -> dict:
    all_scores = [p["words_solved"] for r in records for p in r["plays"]]
    all_dists = [distance(s) for s in all_scores]
    in_band = sum(5 <= s <= 6 for s in all_scores)
    mean_d, std_d = _mean_std(all_dists)

    per_persona = {}
    for persona in LIMIT:
        scores = [
            p["words_solved"]
            for r in records
            for p in r["plays"]
            if p["persona"] == persona
        ]
        dists = [distance(s) for s in scores]
        m_s, sd_s = _mean_std(scores)
        m_d, sd_d = _mean_std(dists)
        per_persona[persona] = {
            "n": len(scores),
            "in_band": sum(5 <= s <= 6 for s in scores),
            "share_in_band": sum(5 <= s <= 6 for s in scores) / max(1, len(scores)),
            "mean_solved": round(m_s, 3),
            "std_solved": round(sd_s, 3),
            "mean_distance": round(m_d, 3),
            "std_distance": round(sd_d, 3),
        }

    return {
        "total_plays": len(all_scores),
        "in_band": in_band,
        "share_in_band": round(in_band / max(1, len(all_scores)), 4),
        "mean_distance": round(mean_d, 3),
        "std_distance": round(std_d, 3),
        "per_persona": per_persona,
    }


def run_evaluation(
    dates: list[str],
    final_policy: dict,
    out_dir: Path,
    repeats: int = 2,
    include_ablation: bool = False,
) -> dict:
    """Compare initial and final (plus optional no-lessons ablation) on held-out `dates`."""
    if repeats < 1:
        raise ValueError("Evaluation requires at least 1 repeat")
    out_dir.mkdir(parents=True, exist_ok=True)
    all_policies = {
        "initial": INITIAL_POLICY,
        "final": final_policy,
    }
    if include_ablation:
        all_policies["final_no_lessons"] = {
            "version": final_policy.get("version", 0),
            "topics": dict(final_policy["topics"]),
            "open_slots": dict(final_policy["open_slots"]),
            "inside_difficulty": final_policy.get("inside_difficulty", 1),
            "lessons": [],
        }

    eval_path = out_dir / "evaluation.json"
    existing_records: dict[str, list[dict]] = {}
    if eval_path.exists():
        existing = json.loads(eval_path.read_text(encoding="utf-8"))
        if existing.get("dates") == dates and existing.get("repeats") == repeats:
            existing_records = existing.get("records", {})

    raw: dict[str, list[dict]] = {k: list(existing_records.get(k, [])) for k in all_policies}
    for label, pol in all_policies.items():
        done_ids = {r["puzzle_id"] for r in raw[label]}
        for day in dates:
            docs = load(day)
            for rep in range(repeats):
                name = f"eval-{label}-{day}-r{rep}"
                if name in done_ids:
                    continue
                rec = _eval_one(name, day, docs, pol, repeat=rep)
                raw[label].append(rec)
                eval_path.write_text(
                    json.dumps({"dates": dates, "repeats": repeats, "records": raw}, indent=2),
                    encoding="utf-8",
                )

    summary = {label: summarize_policy(recs) for label, recs in raw.items()}
    result = {
        "dates": dates,
        "repeats": repeats,
        "summary": summary,
        "records": raw,
    }
    eval_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    (out_dir / "evaluation.md").write_text(format_report(summary, dates, repeats), encoding="utf-8")
    return result


def format_report(summary: dict, dates: list[str], repeats: int) -> str:
    lines = [
        "# Held-out Evaluation",
        "",
        f"Dates: {', '.join(dates)} ({repeats} repeats per date, {len(dates) * repeats} puzzles per policy).",
        "",
        "| Policy | Share in 5-6 | Mean distance (spread) | Sports (mean +/- sd) | Entertainment (mean +/- sd) | Current affairs (mean +/- sd) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label in ("initial", "final", "final_no_lessons"):
        if label not in summary:
            continue
        s = summary[label]
        pp = s["per_persona"]
        share = f"{s['in_band']}/{s['total_plays']} ({s['share_in_band']*100:.1f}%)"
        dist = f"{s['mean_distance']:.2f} +/- {s['std_distance']:.2f}"
        cols = [
            f"{pp[p]['mean_solved']:.2f} +/- {pp[p]['std_solved']:.2f}"
            for p in ("sports_fan", "entertainment_fan", "current_affairs_fan")
        ]
        lines.append(f"| {label} | {share} | {dist} | {' | '.join(cols)} |")
    return "\n".join(lines) + "\n"
