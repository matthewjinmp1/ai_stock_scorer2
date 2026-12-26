import unittest

import main_prompt
import server
from test_server import MODEL, ServerTestCase


class MainPromptTest(ServerTestCase):
    def add_run(self, prompt, name="A run", run_type="scoring", deleted_at=None):
        with server.db_connect() as connection:
            run_id = connection.execute(
                "INSERT INTO scoring_runs (name, prompt, model, status, company_count, created_at, run_type, deleted_at) VALUES (?, ?, ?, 'completed', 1, 5, ?, ?)",
                (name, prompt, MODEL, run_type, deleted_at)).lastrowid
            connection.commit()
        return run_id

    def test_starts_with_the_newest_runs_prompt(self):
        with server.db_connect() as connection:
            self.assertIsNone(main_prompt.current(connection))
        self.add_run("Old COMPANY")
        self.add_run("New COMPANY\n")
        self.add_run("Confidence COMPANY", run_type="confidence")
        self.add_run("Archived COMPANY", deleted_at=9)
        with server.db_connect() as connection:
            main = main_prompt.current(connection)
            self.assertEqual((main["version"], main["prompt"]), (1, "New COMPANY"))

    def test_saving_keeps_every_version_and_its_runs(self):
        run_id = self.add_run("One COMPANY")
        with server.db_connect() as connection:
            main_prompt.save(connection, "Two COMPANY", "  Shorter\nconclusion ")
            versions = main_prompt.history(connection)
            self.assertEqual([(v["version"], v["prompt"], v["note"]) for v in versions],
                             [(2, "Two COMPANY", "Shorter conclusion"), (1, "One COMPANY", f"From run #{run_id}")])
            self.assertEqual([[run["id"] for run in v["runs"]] for v in versions], [[], [run_id]])
            with self.assertRaises(ValueError):
                main_prompt.save(connection, "Two COMPANY")
            main_prompt.save(connection, "One COMPANY", "Back to version 1")  # an old one can return
            self.assertEqual(main_prompt.current(connection)["version"], 3)


if __name__ == "__main__":
    unittest.main()
