"""Generate reproducible Markdown tables, puzzle taste, and cost metrics from artifacts."""

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ROOT / "artifacts"

# Published Gemini 3.1 Flash-Lite paid-tier rates ($ per 1M tokens) for cost estimation.
INPUT_USD_PER_M = 0.25
OUTPUT_USD_PER_M = 1.50


def _mean_std(vals: list[float]) -> tuple[float, float]:
    if not vals:
        return 0.0, 0.0
    m = sum(vals) / len(vals)
    v = sum((x - m) ** 2 for x in vals) / len(vals)
    return m, math.sqrt(v)


def eval_table() -> str:
    ev_path = ARTIFACTS / "eval" / "evaluation.json"
    if not ev_path.exists():
        return "_Evaluation not yet run._\n"
    ev = json.loads(ev_path.read_text(encoding="utf-8"))
    summary = ev["summary"]
    dates = ", ".join(ev["dates"])
    repeats = ev["repeats"]
    lines = [
        f"Held-out dates: `{dates}` ({repeats} repeats per date, {len(ev['dates']) * repeats} puzzles per policy).",
        "",
        "| Policy | Share in 5–6 | Mean distance ± SD | Sports (mean ± SD) | Entertainment (mean ± SD) | Current affairs (mean ± SD) |",
        "| --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    labels = {"initial": "Initial (`v0`)", "final": "Final (`v5`)", "final_no_lessons": "Final without lessons"}
    for key in ("initial", "final", "final_no_lessons"):
        if key not in summary:
            continue
        s = summary[key]
        pp = s["per_persona"]
        share = f"{s['in_band']}/{s['total_plays']} ({s['share_in_band'] * 100:.1f}%)"
        dist = f"{s['mean_distance']:.2f} ± {s['std_distance']:.2f}"
        cols = [
            f"{pp[p]['mean_solved']:.2f} ± {pp[p]['std_solved']:.2f}"
            for p in ("sports_fan", "entertainment_fan", "current_affairs_fan")
        ]
        lines.append(f"| {labels[key]} | {share} | {dist} | {' | '.join(cols)} |")
    return "\n".join(lines) + "\n"


def train_table() -> str:
    st_path = ARTIFACTS / "train" / "state.json"
    if not st_path.exists():
        return "_Training not yet run._\n"
    st = json.loads(st_path.read_text(encoding="utf-8"))
    lines = [
        "| Round | Date | Actual `[S, E, CA]` | Loss | Baseline `[S, E, CA]` | Baseline Loss | `open_slots` (before → after) | Lesson Added |",
        "| ---: | --- | --- | ---: | --- | ---: | --- | --- |",
    ]
    for i, r in enumerate(st["rounds"], 1):
        a, b, d = r["actual"], r["baseline"], r["diff"]
        ob = "/".join(str(d["open_slots_before"][t]) for t in ("sports", "entertainment", "current_affairs"))
        oa = "/".join(str(d["open_slots_after"][t]) for t in ("sports", "entertainment", "current_affairs"))
        added = ", ".join(x["id"] for x in d.get("lessons_added", [])) or "—"
        lines.append(
            f"| {i} | `{r['day']}` | `{a['scores']}` | {a['loss']} | `{b['scores']}` | {b['loss']} | `{ob}` → `{oa}` | {added} |"
        )
    a_tot = sum(r["actual"]["loss"] for r in st["rounds"])
    b_tot = sum(r["baseline"]["loss"] for r in st["rounds"])
    a_in = sum(r["actual"]["in_band"] for r in st["rounds"])
    b_in = sum(r["baseline"]["in_band"] for r in st["rounds"])
    n_plays = 3 * len(st["rounds"])
    lines.append("")
    lines.append(f"Totals across 5 training rounds: Actual loss **{a_tot}** ({a_in}/{n_plays} in 5–6); Baseline loss **{b_tot}** ({b_in}/{n_plays} in 5–6).")
    return "\n".join(lines) + "\n"


def final_table() -> str:
    st_path = ARTIFACTS / "final" / "state.json"
    if not st_path.exists():
        return "_Final run pending completion of `2027-01-02` (`05:30 IST` Sunday)._\n"
    st = json.loads(st_path.read_text(encoding="utf-8"))
    lines = [
        "| Puzzle | Date | Frozen `v5` `[S, E, CA]` | Loss | Initial `v0` Baseline `[S, E, CA]` | Baseline Loss |",
        "| --- | --- | --- | ---: | --- | ---: |",
    ]
    for i, r in enumerate(st["rounds"], 1):
        a, b = r["actual"], r["baseline"]
        lines.append(f"| `final-{i}` | `{r['day']}` | `{a['scores']}` | {a['loss']} | `{b['scores']}` | {b['loss']} |")
    return "\n".join(lines) + "\n"


def cache_stats() -> str:
    files = list((ARTIFACTS / "llm_cache").glob("*.json"))
    pt = ot = 0
    for f in files:
        u = json.loads(f.read_text(encoding="utf-8")).get("usage", {})
        pt += u.get("promptTokenCount", 0)
        ot += u.get("candidatesTokenCount", 0)
    usd = (pt / 1_000_000) * INPUT_USD_PER_M + (ot / 1_000_000) * OUTPUT_USD_PER_M
    return (
        f"Cached calls in `artifacts/llm_cache/`: **{len(files)}** "
        f"(`{pt:,}` input tokens, `{ot:,}` output tokens; Free Tier actual spend `$0.00`, "
        f"equivalent Paid Tier cost `~${usd:.2f}` at `$0.25/1M` input and `$1.50/1M` output)."
    )


def taste_puzzle() -> str:
    final1 = ARTIFACTS / "final" / "final-1.json"
    if final1.exists():
        p = json.loads(final1.read_text(encoding="utf-8"))
        label = f"Final puzzle (`{p['puzzle_id']}`, `{p['news_date']}`)"
    else:
        ev = json.loads((ARTIFACTS / "eval" / "evaluation.json").read_text(encoding="utf-8"))
        p = ev["records"]["final"][0]
        label = f"Frozen `v5` puzzle on held-out `{p['news_date']}` (`{p['puzzle_id']}`; `final-1..3` scheduled after `2027-01-02` completes at `05:30 IST` Sunday)"
    empty_grid = "\n".join(" ".join("_" if ch != "#" else "#" for ch in row) for row in p["grid"])
    clues = "\n".join(f"- **{w['id']}** ({len(w['answer'])}): {w['clue']}" for w in p["words"])
    answers = "\n".join(
        f"- **{w['id']}** `{w['answer']}` (`{w['topic']}`, `{w.get('level', 'inside')}`): [{w['source']['title']}]({w['source']['url']})"
        for w in p["words"]
    )
    scores = ", ".join(f"`{x['persona']}`: **{x['words_solved']}/8**" for x in p["plays"])
    return (
        f"{label}\n\n"
        f"```text\n{empty_grid}\n```\n\n"
        f"{clues}\n\n"
        f"<details>\n<summary>Reveal answers, topics, levels, sources, and plays</summary>\n\n"
        f"{answers}\n\n"
        f"Plays: {scores}\n\n"
        f"</details>\n"
    )


def main() -> None:
    print("## EVALUATION\n")
    print(eval_table())
    print("## TRAINING\n")
    print(train_table())
    print("## FINAL\n")
    print(final_table())
    print("## CACHE & COST\n")
    print(cache_stats())
    print("\n## TASTE\n")
    print(taste_puzzle())


if __name__ == "__main__":
    main()
