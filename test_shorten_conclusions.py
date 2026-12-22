import json
import unittest
from unittest import mock

import server
import shorten_conclusions as shorten
from test_server import ServerTestCase

LONG = " ".join(["Alpha is a durable business with 40% margins and room to grow."] * 8)
SHORT = ("Alpha is a durable business with 40% margins and room to grow, which supports a modest "
         "overweight for a holder of fifty years.")


class ParseReplyTest(unittest.TestCase):
    def check(self, text):
        batch = [("AAA", "Alpha", LONG)]
        return shorten.parse_reply(json.dumps({"aaa": text}), batch)

    def test_keeps_good_text_and_says_why_the_rest_is_refused(self):
        self.assertEqual(self.check(f"**{SHORT}**"), ({"AAA": SHORT}, {}, {}))
        self.assertEqual(self.check(" ".join(["word"] * 51) + ".")[1], {"AAA": "too long"})
        self.assertEqual(self.check(SHORT.rstrip("."))[1], {"AAA": "cut off"})
        self.assertEqual(self.check(SHORT.replace("40%", "45%"))[1], {"AAA": "has a number the original lacks"})
        self.assertEqual(shorten.parse_reply("sorry, no", [("AAA", "Alpha", LONG)]), ({}, {"AAA": "missing"}, {}))


class ShortConclusionsTest(ServerTestCase):
    def setUp(self):
        super().setUp()
        with mock.patch.object(server, "start_scoring_worker_process"):
            self.run_id = server.create_scoring_run(
                "Short test", "Evaluate COMPANY and output score: xx", "subagents", company_count=2)
            server.record_subagent_results(self.run_id, [
                {"ticker": "AAA", "score": 70, "raw_response": f"Analysis\n\n## Conclusion\n{LONG}\n\nscore: 70"},
                {"ticker": "BBB", "score": 50, "raw_response": "## Conclusion\nAlready short.\n\nscore: 50"},
            ], default_model="claude-haiku-5-5")

    def conclusions(self):
        return {row["ticker"]: row["conclusion"] for row in server.paginated_run(self.run_id)["results"]}

    def shorten(self, reply):
        with mock.patch.object(shorten, "load_key", return_value="key"), \
                mock.patch.object(shorten, "ask_prompt", side_effect=reply) as ask, \
                mock.patch.object(shorten.time, "sleep"):
            left = shorten.run(server.DB_PATH, self.run_id, log=lambda *_args, **_kwargs: None)
        return left, ask

    def test_the_table_shows_the_short_version_and_the_answer_is_untouched(self):
        self.assertEqual(self.conclusions(), {"AAA": LONG, "BBB": "Already short."})
        # The first reply is too long, so that draft is sent back to be trimmed.
        draft = " ".join(["Alpha has 40% margins."] * 14)
        left, ask = self.shorten([json.dumps({"AAA": draft}), json.dumps({"AAA": SHORT})])
        self.assertEqual((left, ask.call_count), (0, 2))
        self.assertNotIn("Already short", ask.call_args[0][0])
        self.assertIn(draft, ask.call_args[0][0])
        self.assertEqual(self.conclusions(), {"AAA": SHORT, "BBB": "Already short."})
        with server.db_connect() as connection:
            raw, score = connection.execute(
                "SELECT raw_response, score FROM scoring_results WHERE run_id = ? AND ticker = 'AAA'", (self.run_id,)
            ).fetchone()
        self.assertIn(LONG, raw)
        self.assertEqual(score, 70)
        self.assertEqual(self.shorten([])[1].call_count, 0)  # nothing left to ask

    def test_a_new_answer_goes_back_to_its_own_conclusion(self):
        self.shorten([json.dumps({"AAA": SHORT})])
        newer = LONG.replace("Alpha", "Beta")
        with server.db_connect() as connection:
            connection.execute("UPDATE scoring_results SET raw_response = ? WHERE run_id = ? AND ticker = 'AAA'",
                               (f"## Conclusion\n{newer}\n\nscore: 60", self.run_id))
        self.assertEqual(self.conclusions()["AAA"], newer)

    def test_claude_sessions_save_the_same_way_and_stop_at_a_limit(self):
        def claude(reply):
            with mock.patch.object(shorten.score_with_claude, "find_claude", return_value="claude"), \
                    mock.patch.object(shorten.score_with_claude, "ask", side_effect=reply) as ask:
                left = shorten.run_with_claude(server.DB_PATH, self.run_id, log=lambda *_args, **_kwargs: None)
            return left, ask.call_count

        self.assertEqual(claude(shorten.score_with_claude.Fatal("usage limit")), (1, 1))
        self.assertEqual(self.conclusions()["AAA"], LONG)
        self.assertEqual(claude([{"result": json.dumps({"AAA": SHORT})}]), (0, 1))
        self.assertEqual(self.conclusions()["AAA"], SHORT)


del ServerTestCase  # imported for its setup; its own module runs it

if __name__ == "__main__":
    unittest.main()
