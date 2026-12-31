"""Offline audit of recorded results. Does not fetch news or simulate new plays."""
import json
from pathlib import Path

from newsgrid.__main__ import digest, validate_history, report
from newsgrid.creator import INITIAL

if __name__ == "__main__":
    state = INITIAL
    parent = None
    for mode in ("train", "final"):
        folder = Path("artifacts") / mode
        config = json.loads((folder / "state.json").read_text())
        rows = config["rounds"]
        if config["parent"] != parent or len(rows) != (5 if mode == "train" else 3):
            raise ValueError("Missing or unrelated checkpoint")
        state = validate_history(rows, config, folder, state)
        if report(rows) != (folder / "results.md").read_text():
            raise ValueError("Report differs from replay")
        parent = digest(config)
        print(mode, report(rows), sep="\n")
