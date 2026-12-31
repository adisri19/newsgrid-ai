import json
import unittest
from pathlib import Path
from unittest.mock import patch

from newsgrid.__main__ import verify, validate_history
from newsgrid.creator import learn, INITIAL, distance, TOTAL
from newsgrid.game import LIMIT, packet, public, play
from newsgrid.player import guess, index
from newsgrid.grid import placements
from newsgrid.news import article


class Tests(unittest.TestCase):
    def setUp(self):
        self.p = json.loads(Path("artifacts/train/train-1.json").read_text())

    def test_projection(self):
        for w in public(self.p["words"]):
            self.assertEqual(
                set(w), {"id", "direction", "length", "row", "col", "clue"}
            )
        docs = [dict(title=t, topic=t, body=[t + " secret"]) for t in TOTAL]
        for persona in LIMIT:
            readings = packet(docs, persona)
            self.assertEqual(len(readings), 4)
            self.assertIn(persona[:-4] + " secret", readings)

    def test_stops(self):
        for person, limit in LIMIT.items():
            result = play(self.p["words"], [], person)
            self.assertEqual(len(result["attempts"]), limit)
            self.assertTrue(result["gave_up"])

    def test_reset(self):
        w = self.p["words"][2]
        with patch(
            "newsgrid.player.choose",
            side_effect=[
                (v, x["id"])
                for x, v in zip(self.p["words"], ["", "", w["answer"], "", "", ""])
            ],
        ):
            r = play(self.p["words"], [], "sports_fan")
        self.assertEqual(len(r["attempts"]), 6)
        self.assertEqual(r["words_solved"], 1)

    def test_crossings(self):
        reading = index(["New star wins", "New team wins"])
        self.assertEqual(guess("New ___ wins", "S...", reading)[1], "STAR")
        self.assertEqual(guess("New ___ wins", "P...", reading)[1], "")

    def test_placement(self):
        board = {(5, 4): "C", (5, 5): "A", (5, 6): "T"}
        used = {(r, c, "across") for r, c in board}
        self.assertFalse(list(placements(board, used, {"answer": "DOG"})))
        self.assertTrue(list(placements(board, used, {"answer": "RAM"})))
        board[4, 4] = "R"
        self.assertFalse(list(placements(board, used, {"answer": "BAD"})))

    def test_update(self):
        after, _ = learn(INITIAL, self.p)
        self.assertEqual(sum(after.values()), sum(INITIAL.values()) + 1)
        self.assertEqual([distance(i) for i in range(4, 9)], [1, 0, 0, 1, 2])
        for p in self.p["plays"]:
            p["words_solved"] = 8
            p["attempts"] = [
                dict(word=w["id"], guess=w["answer"]) for w in self.p["words"]
            ]
        self.assertEqual(sum(learn(after, self.p)[0].values()), sum(after.values()) - 1)
        for p in self.p["plays"]:
            p["attempts"] = []
            p["words_solved"] = 0
        self.assertEqual(learn(after, self.p)[0], after)

    def test_leak(self):
        w = self.p["words"][0]
        w["clue"] = "-".join(w["answer"])
        with self.assertRaises(ValueError):
            verify(self.p)

    def test_original_date(self):
        page = (
            '<link rel="canonical" href="test"><meta property="og:title" content="Headline">"datePublished":"2026-06-15T23:30:00Z","dateModified":"2026-06-18T12:00:00Z" article-body-viewer-selector'
            + ("<p>" + "words " * 32 + "</p>") * 3
            + "</article>"
        )
        with patch("newsgrid.news.fetch", return_value=page):
            self.assertEqual(
                article(("test", "sports"))["published_date"], "2026-06-16"
            )

    def test_history(self):
        for path in Path("artifacts").glob("*/state.json"):
            config = json.loads(path.read_text())
            rows = config["rounds"]
            start = (
                INITIAL
                if config["mode"] == "train"
                else json.loads(Path("artifacts/train/state.json").read_text())[
                    "rounds"
                ][-1]["after"]
            )
            validate_history(rows, config, path.parent, start)
            rows[0]["after"]["sports"] = -1
            with self.assertRaises(ValueError):
                validate_history(rows, config, path.parent, start)
