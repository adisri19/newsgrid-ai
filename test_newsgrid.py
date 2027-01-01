"""Unit tests for NewsGrid AI: isolation, player rules, creator checks, learning, and cache."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from newsgrid.__main__ import verify
from newsgrid.config import LIMIT, TOPICS
from newsgrid.creator import INITIAL_POLICY, _clue_has_leak, _verify_candidate, distance
from newsgrid.game import packet, play, public
from newsgrid.grid import placements
from newsgrid.learn import MAX_LESSONS, learn
from newsgrid.llm import generate_json
from newsgrid.player import PLAYER_CONFIG_HASH, assert_player_unchanged, current_config_hash


class Tests(unittest.TestCase):
    def setUp(self):
        self.p = json.loads(Path("sample_puzzle.json").read_text(encoding="utf-8"))

    def test_projection_and_isolation(self):
        # Player never sees answer, topic, level, source, or policy.
        for w in public(self.p["words"]):
            self.assertEqual(set(w), {"id", "direction", "length", "row", "col", "clue"})
            for forbidden in ("answer", "topic", "level", "source", "policy"):
                self.assertNotIn(forbidden, w)

        docs = [dict(title=f"{t} headline", topic=t, body=[f"{t} secret detail"]) for t in TOPICS]
        for persona in LIMIT:
            readings = packet(docs, persona)
            self.assertEqual(len(readings), 4)
            own = persona.removesuffix("_fan") + " secret detail"
            self.assertIn(own, readings)
            for other in TOPICS:
                if other + "_fan" != persona:
                    self.assertNotIn(other + " secret detail", readings)

    def test_player_config_hash_asserted(self):
        assert_player_unchanged()
        self.assertEqual(current_config_hash(), PLAYER_CONFIG_HASH)
        self.assertEqual(len(PLAYER_CONFIG_HASH), 64)
        for attr, val in (
            ("PLAYER_TEMPERATURE", 0.9),
            ("PLAYER_MODEL", "other-model"),
            ("PLAYER_SYSTEM_PROMPT", "changed"),
        ):
            with patch(f"newsgrid.player.{attr}", val):
                with self.assertRaises(RuntimeError):
                    assert_player_unchanged()

    def test_verify_candidate_full_sentence_and_answer_inside(self):
        docs_by_url = {
            "https://en.wikipedia.org/wiki/Test": {
                "title": "Headline mentions Alpha today",
                "url": "https://en.wikipedia.org/wiki/Test",
                "published_date": "2026-12-04",
                "topic": "sports",
                "body": ["Beta won the trophy in Mumbai. Gamma scored twice."],
            }
        }
        # Exact full sentence with answer inside -> valid
        ok = _verify_candidate(
            {
                "answer": "MUMBAI",
                "topic": "sports",
                "source_url": "https://en.wikipedia.org/wiki/Test",
                "supporting_sentence": "Beta won the trophy in Mumbai.",
                "level": "inside",
            },
            docs_by_url,
        )
        self.assertIsNotNone(ok)
        # Answer in article but NOT in supporting_sentence -> rejected
        self.assertIsNone(
            _verify_candidate(
                {
                    "answer": "GAMMA",
                    "topic": "sports",
                    "source_url": "https://en.wikipedia.org/wiki/Test",
                    "supporting_sentence": "Beta won the trophy in Mumbai.",
                    "level": "inside",
                },
                docs_by_url,
            )
        )
        # Sentence not matching full text -> rejected
        self.assertIsNone(
            _verify_candidate(
                {
                    "answer": "MUMBAI",
                    "topic": "sports",
                    "source_url": "https://en.wikipedia.org/wiki/Test",
                    "supporting_sentence": "Beta won the trophy in Mumbai yesterday.",
                    "level": "inside",
                },
                docs_by_url,
            )
        )

    def test_stops_and_empty_miss(self):
        for person, limit in LIMIT.items():
            with patch("newsgrid.player.choose", side_effect=[("", w["id"]) for w in self.p["words"]]):
                result = play(self.p["words"], [], person)
            self.assertEqual(len(result["attempts"]), limit)
            self.assertTrue(result["gave_up"])
            self.assertEqual(result["words_solved"], 0)

    def test_reset_and_retry_only_after_letter_change(self):
        w = self.p["words"][0]
        # Misses 2, solves 1 (resets streak & increments board_version), then misses 3 -> 6 attempts total.
        seq = [
            ("", self.p["words"][1]["id"]),
            ("", self.p["words"][2]["id"]),
            (w["answer"], w["id"]),
            ("", self.p["words"][1]["id"]),  # retried only after board_version changed!
            ("", self.p["words"][3]["id"]),
            ("", self.p["words"][4]["id"]),
        ]
        with patch("newsgrid.player.choose", side_effect=seq):
            r = play(self.p["words"], [], "sports_fan")
        self.assertEqual(len(r["attempts"]), 6)
        self.assertEqual(r["words_solved"], 1)
        self.assertTrue(r["gave_up"])

        # Attempting to retry a word without any intervening solve must fail verify().
        bad = json.loads(json.dumps(self.p))
        bad["plays"][0]["attempts"] = [
            {"word": w["id"], "guess": "WRONG"},
            {"word": w["id"], "guess": "WRONG"},
            {"word": self.p["words"][1]["id"], "guess": "WRONG"},
        ]
        with self.assertRaises(ValueError):
            verify(bad)

    def test_placement(self):
        board = {(5, 4): "C", (5, 5): "A", (5, 6): "T"}
        used = {(r, c, "across") for r, c in board}
        self.assertFalse(list(placements(board, used, {"answer": "DOG"})))
        self.assertTrue(list(placements(board, used, {"answer": "RAM"})))
        board[4, 4] = "R"
        self.assertFalse(list(placements(board, used, {"answer": "BAD"})))

    def test_leak_across_word_boundaries(self):
        self.assertTrue(_clue_has_leak("CAT", "A black c at on a mat"))
        self.assertTrue(_clue_has_leak("CRICKET", "A c-r.i c k e t match"))
        self.assertFalse(_clue_has_leak("WICKET", "Final dismissal on the pitch"))
        bad = json.loads(json.dumps(self.p))
        bad["words"][0]["clue"] = " ".join(bad["words"][0]["answer"])
        with self.assertRaises(ValueError):
            verify(bad)

    def test_learn_in_range_and_nudges(self):
        self.assertEqual([distance(i) for i in range(4, 9)], [1, 0, 0, 1, 2])
        # sample_puzzle.json has scores 5, 6, 5 -> all in 5-6 band -> policy numbers & lessons unchanged.
        pol_after, diff = learn(INITIAL_POLICY, self.p)
        self.assertEqual(pol_after["topics"], INITIAL_POLICY["topics"])
        self.assertEqual(pol_after["open_slots"], INITIAL_POLICY["open_slots"])
        self.assertEqual(pol_after["lessons"], [])

        # Out-of-range (<5) should nudge open_slots and apply mocked lesson edit, capped at MAX_LESSONS.
        low = json.loads(json.dumps(self.p))
        for w in low["words"]:
            w["level"] = "inside"
        low["plays"][0]["words_solved"] = 2
        low["plays"][0]["attempts"] = [{"word": w["id"], "guess": "BAD"} for w in low["words"][:3]]
        mock_edit = {
            "add": [{"text": "Avoid obscure inside clues", "evidence": "sports_fan solved 2/8"}],
            "remove_ids": [],
            "reason": "Sports fan missed 3 inside clues.",
        }
        with patch("newsgrid.learn.generate_json", return_value=mock_edit):
            pol2, diff2 = learn(INITIAL_POLICY, low)
        self.assertEqual(sum(pol2["open_slots"].values()), sum(INITIAL_POLICY["open_slots"].values()) + 1)
        self.assertEqual(len(pol2["lessons"]), 1)
        self.assertLessEqual(len(pol2["lessons"]), MAX_LESSONS)
        self.assertEqual(diff2["lessons_added"][0]["id"], "L1")

    def test_llm_offline_cache_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            schema = {"type": "object", "properties": {"a": {"type": "integer"}}, "required": ["a"]}
            # Pre-populate cache entry using exact key
            from newsgrid.llm import cache_key

            key = cache_key("m", "p", schema, 0.0, 0, "")
            (cache_dir / f"{key}.json").write_text(json.dumps({"response": {"a": 42}}), encoding="utf-8")
            res = generate_json("p", schema, model="m", temperature=0.0, repeat=0, cache_dir=cache_dir, offline=True)
            self.assertEqual(res, {"a": 42})


if __name__ == "__main__":
    unittest.main()
