"""Unit tests for NewsGrid AI: isolation, player rules, creator checks, learning, and cache."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from newsgrid.__main__ import verify
from newsgrid.config import LIMIT, TOPICS
from newsgrid.creator import INITIAL_POLICY, _clue_has_leak, _select_docs_for_topic, _verify_candidate, distance, propose_candidates
from newsgrid.game import packet, play, public
from newsgrid.grid import placements
from newsgrid.judge import judge_clues
from newsgrid.learn import MAX_LESSONS, learn
from newsgrid.llm import generate_json
from newsgrid.news import (
    _has_field_value,
    _is_bare_listing,
    _is_clean_dated_sentence,
    _is_year_article_mismatch,
)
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

    def test_reject_oman_yoon_grammy_sentences(self):
        oman_sent = "firstodidate = 5 February | firstodiyear = 2020 | firstodihome = Nepal | firstodiaway = Oman"
        yoon_sent = (
            "On 3 December 2024, at 22:27 Korea Standard Time (KST), Yoon Suk Yeol, "
            "the then-president of South Korea, attempted a self-coup by declaring martial law during a televised address."
        )
        grammy_sent = (
            "During her career, she has received eleven Grammy Awards and two Emmy Awards, "
            "in addition to being nominated for an Academy Award."
        )

        # 1. News extraction / cleaning must reject all three for 2026-12-04.
        self.assertTrue(_has_field_value(oman_sent))
        for sent in (oman_sent, yoon_sent, grammy_sent):
            self.assertFalse(_is_clean_dated_sentence(sent, "2026-12-04"), msg=sent)

        # 2. Candidate verification must reject infobox field=value text even if present.
        docs_by_url = {
            "https://en.wikipedia.org/wiki/OmanTest": {
                "title": "Cricket ground hosts December ODI",
                "url": "https://en.wikipedia.org/wiki/OmanTest",
                "published_date": "2026-12-04",
                "topic": "sports",
                "body": [oman_sent],
            }
        }
        self.assertIsNone(
            _verify_candidate(
                {
                    "answer": "OMAN",
                    "topic": "sports",
                    "source_url": "https://en.wikipedia.org/wiki/OmanTest",
                    "supporting_sentence": oman_sent,
                    "level": "inside",
                },
                docs_by_url,
            )
        )

        # 3. Judge must reject items marked not about news_date (OMAN 2020, YOON 2024, GRAMMY undated).
        items = [
            {
                "answer": ans,
                "topic": topic,
                "level": "inside",
                "clue": f"Clue for {ans}",
                "supporting_sentence": sent,
                "source": {"title": "Dec 4 news", "url": f"https://en.wikipedia.org/wiki/{ans}", "published_date": "2026-12-04"},
            }
            for ans, topic, sent in (
                ("OMAN", "sports", oman_sent),
                ("YOON", "current_affairs", yoon_sent),
                ("GRAMMY", "entertainment", grammy_sent),
            )
        ]
        mock_judgments = {
            "judgments": [
                {
                    "answer": it["answer"],
                    "about_news_date": False,
                    "recognizable": True,
                    "single_answer": True,
                    "factual_support": True,
                    "fair": True,
                    "fun": 4,
                    "approved": True,
                    "reason": "Historical/undated background, not 2026-12-04.",
                }
                for it in items
            ]
        }
        with patch("newsgrid.judge.generate_json", return_value=mock_judgments):
            approved, rejected = judge_clues(items, news_date="2026-12-04")
        self.assertEqual(approved, [])
        self.assertEqual(len(rejected), 3)

        # 4. Reject 2024_* article titles, undated-year sentences, and obituary stubs (allow dated releases).
        self.assertTrue(_is_year_article_mismatch("2024_South_Korean_martial_law_crisis", date(2026, 12, 4)))
        self.assertFalse(_is_year_article_mismatch("2026_Cricket_World_Cup_Qualifier_Play-off", date(2026, 12, 4)))
        self.assertFalse(_is_clean_dated_sentence("The National Assembly commenced the emergency session at 00:48 on 4 December.", "2026-12-04"))
        self.assertFalse(_is_bare_listing("December 4, 2026: Don Toliver — Nitrous — Hip-hop", "entertainment"))
        self.assertTrue(_is_bare_listing("December 4 — Peggy McKercher, conservationist (b. 1929)", "current_affairs"))

        # 5. Judge must hard-reject answer giveaway/unfair clues (fair=False) and rank dull/niche clues lower without rejecting.
        giveaway_mock = {
            "judgments": [
                {
                    "answer": "FINALS",
                    "about_news_date": True,
                    "event_dependent": False,
                    "recognizable": True,
                    "single_answer": True,
                    "factual_support": True,
                    "fair": False,
                    "fun": 2,
                    "approved": False,
                    "reason": "Synonym giveaway ('concluding stage' -> FINALS).",
                },
                {
                    "answer": "NICHE",
                    "about_news_date": True,
                    "event_dependent": False,
                    "recognizable": False,
                    "single_answer": True,
                    "factual_support": True,
                    "fair": True,
                    "fun": 2,
                    "approved": True,
                    "reason": "Dull/niche but factually valid and unambiguous.",
                },
            ]
        }
        mixed_items = [
            {
                "answer": "FINALS",
                "topic": "sports",
                "level": "open",
                "clue": "Concluding stage of a tournament",
                "supporting_sentence": "26-4 December 2026 — World Boxing Cup Finals",
                "source": {"title": "World Boxing Cup Finals conclude", "url": "https://en.wikipedia.org/wiki/Boxing", "published_date": "2026-12-04"},
            },
            {
                "answer": "NICHE",
                "topic": "sports",
                "level": "inside",
                "clue": "Minor club mentioned in December 4 report",
                "supporting_sentence": "December 4, 2026: Niche club won.",
                "source": {"title": "Niche club wins", "url": "https://en.wikipedia.org/wiki/Niche", "published_date": "2026-12-04"},
            },
        ]
        with patch("newsgrid.judge.generate_json", return_value=giveaway_mock):
            approved_w, rejected_w = judge_clues(mixed_items, news_date="2026-12-04")
        self.assertEqual([x["answer"] for x in approved_w], ["NICHE"])
        self.assertEqual([x["candidate"]["answer"] for x in rejected_w], ["FINALS"])

    def test_select_docs_disaster_fallback_reaches_three(self):
        dis_docs = [
            {
                "title": f"Conflict {i}",
                "url": f"https://en.wikipedia.org/wiki/Dis{i}",
                "published_date": "2027-01-02",
                "topic": "current_affairs",
                "is_disaster": True,
                "avg_daily_views": float(100 - i),
                "body": [f"Conflict sentence {i}."],
            }
            for i in range(5)
        ]
        # When non_disaster is empty, allow up to 3 disaster docs so 2+ distinct URLs remain reachable.
        self.assertEqual(len(_select_docs_for_topic(dis_docs, "current_affairs")), 3)

        # When 2 non-disaster docs exist (as on train-1 2026-12-19), keep at most 1 disaster doc (total 3).
        mixed_2 = dis_docs + [
            {"title": f"Pol {i}", "url": f"https://en.wikipedia.org/wiki/Pol{i}", "published_date": "2026-12-19", "topic": "current_affairs", "is_disaster": False, "avg_daily_views": 50.0, "body": ["Pol."]}
            for i in range(2)
        ]
        picked_mixed = _select_docs_for_topic(mixed_2, "current_affairs")
        self.assertEqual(len(picked_mixed), 3)
        self.assertEqual(sum(1 for d in picked_mixed if d["is_disaster"]), 1)

    def test_supplemental_url_spread_only_below_three_urls(self):
        docs = [
            {
                "title": f"Team{i} wins match {i}",
                "url": f"https://en.wikipedia.org/wiki/Doc{i}",
                "published_date": "2027-01-02",
                "topic": "sports",
                "body": [f"Team{i} Alpha{i} Beta{i} Gamma{i} scored on January 2, 2027."],
            }
            for i in (1, 2, 3)
        ]

        # When initial extraction hits only 1 URL (< 3), supplemental pass queries ONLY uncovered docs (Doc2, Doc3).
        prompts_seen = []

        # Use strictly A-Z words present in body
        docs[0]["body"] = ["Redteam won cleanly in London on January 2, 2027."]
        docs[1]["body"] = ["Blueten scored twice in Paris on January 2, 2027."]
        docs[2]["body"] = ["Greenday won gold in Oslo on January 2, 2027."]

        def mock_calls(prompt, *args, **kwargs):
            prompts_seen.append(prompt)
            if "ONLY these uncovered" in prompt:
                return {
                    "candidates": [
                        {"answer": "PARIS", "topic": "sports", "source_url": docs[1]["url"], "supporting_sentence": docs[1]["body"][0], "level": "inside"},
                        {"answer": "OSLO", "topic": "sports", "source_url": docs[2]["url"], "supporting_sentence": docs[2]["body"][0], "level": "inside"},
                    ]
                }
            return {
                "candidates": [
                    {"answer": "LONDON", "topic": "sports", "source_url": docs[0]["url"], "supporting_sentence": docs[0]["body"][0], "level": "inside"},
                ]
            }

        with patch("newsgrid.creator.generate_json", side_effect=mock_calls):
            out = propose_candidates(docs, repeat=0)
        supp_prompts = [p for p in prompts_seen if "ONLY these uncovered" in p]
        self.assertEqual(len(supp_prompts), 1)
        self.assertNotIn(docs[0]["url"], supp_prompts[0])
        self.assertIn(docs[1]["url"], supp_prompts[0])
        # Uncovered URLs are placed ahead of Doc1 so candidates() spreads URLs.
        self.assertEqual([c["answer"] for c in out], ["PARIS", "OSLO", "LONDON"])

        # When >= 3 URLs are already covered, supplemental pass must NOT run.
        prompts_3 = []

        def mock_three_urls(prompt, *args, **kwargs):
            prompts_3.append(prompt)
            return {
                "candidates": [
                    {"answer": "LONDON", "topic": "sports", "source_url": docs[0]["url"], "supporting_sentence": docs[0]["body"][0], "level": "inside"},
                    {"answer": "PARIS", "topic": "sports", "source_url": docs[1]["url"], "supporting_sentence": docs[1]["body"][0], "level": "inside"},
                    {"answer": "OSLO", "topic": "sports", "source_url": docs[2]["url"], "supporting_sentence": docs[2]["body"][0], "level": "inside"},
                ]
            }

        with patch("newsgrid.creator.generate_json", side_effect=mock_three_urls):
            out3 = propose_candidates(docs, repeat=0)
        self.assertEqual(len(out3), 3)
        self.assertFalse(any("ONLY these uncovered" in p for p in prompts_3))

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
