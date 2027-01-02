"""Offline audit of recorded results. Does not fetch news or call live models."""

import json
import os
from pathlib import Path

import check_puzzle
from newsgrid.__main__ import digest, report, validate_history
from newsgrid.creator import INITIAL_POLICY
from newsgrid.evaluate import format_report, summarize_policy
from newsgrid.player import assert_player_unchanged


def main() -> None:
    os.environ["NEWSGRID_OFFLINE"] = "1"
    assert_player_unchanged()

    policy = INITIAL_POLICY
    parent = None
    for mode, expected_rounds in (("train", 5), ("final", 3)):
        folder = Path("artifacts") / mode
        state_path = folder / "state.json"
        if not state_path.exists():
            if mode == "final":
                print("final: pending (scheduled after 2027-01-02 completes at 05:30 IST Sunday)")
                continue
            raise FileNotFoundError(f"Missing {state_path}")
        config = json.loads(state_path.read_text(encoding="utf-8"))
        rows = config["rounds"]
        if config["parent"] != parent or len(rows) != expected_rounds:
            raise ValueError(f"Missing or unrelated checkpoint in {folder}")
        policy = validate_history(rows, config, folder, policy)
        for i in range(1, expected_rounds + 1):
            errs = check_puzzle.check(json.loads((folder / f"{mode}-{i}.json").read_text(encoding="utf-8")))
            if errs:
                raise ValueError(f"{mode}-{i}.json failed check_puzzle: {errs}")
        if report(rows) != (folder / "results.md").read_text(encoding="utf-8"):
            raise ValueError(f"Report differs from replay in {folder}")
        parent = digest(config)
        print(mode, report(rows), sep="\n")

    eval_path = Path("artifacts") / "eval" / "evaluation.json"
    if eval_path.exists():
        ev = json.loads(eval_path.read_text(encoding="utf-8"))
        recomputed = {k: summarize_policy(recs) for k, recs in ev["records"].items()}
        if recomputed != ev["summary"]:
            raise ValueError("Evaluation summary differs from recorded plays")
        print("eval", format_report(recomputed, ev["dates"], ev["repeats"]), sep="\n")


if __name__ == "__main__":
    main()
