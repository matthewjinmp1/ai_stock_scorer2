import csv
import io
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import server
from fetch_companies_to_db import sync_us_stock_list


MODEL = "deepseek/deepseek-v4-flash"


class ServerTestCase(unittest.TestCase):
    def setUp(self):
        cutoff_patch = mock.patch.object(server, "openrouter_knowledge_cutoff", return_value=None)
        cutoff_patch.start()
        self.addCleanup(cutoff_patch.stop)
        provider_patch = mock.patch.object(server, "connection_providers", return_value=[None])
        self.connection_providers_mock = provider_patch.start()
        self.addCleanup(provider_patch.stop)
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.originals = {
            "DB_PATH": server.DB_PATH,
            "AI_REQUEST_LOG_PATH": server.AI_REQUEST_LOG_PATH,
            "PROVIDER_BLOCKLIST_PATH": server.PROVIDER_BLOCKLIST_PATH,
            "SCORING_WORKER_LOG_PATH": server.SCORING_WORKER_LOG_PATH,
            "call_openrouter": server.call_openrouter,
            "scoring_concurrency": server.scoring_concurrency,
            "start_scoring_worker_process": server.start_scoring_worker_process,
            "OPENROUTER_KEY": os.environ.get("OPENROUTER_KEY"),
        }
        server.DB_PATH = self.root / "test_companies.db"
        # No SEC ticker file unless a test saves one (the real one would hide AAA, BBB...).
        sec_patch = mock.patch.object(server.sec_listings, "CACHE_PATH", self.root / "sec_listings.json")
        sec_patch.start()
        self.addCleanup(sec_patch.stop)
        server.AI_REQUEST_LOG_PATH = self.root / "ai_requests.json"
        server.PROVIDER_BLOCKLIST_PATH = self.root / "provider_blocklist.json"
        server.SCORING_WORKER_LOG_PATH = self.root / "scoring_worker.log"
        os.environ["OPENROUTER_KEY"] = "test-key"
        self.create_companies_table()
        server.ensure_scoring_schema()

    def tearDown(self):
        server.DB_PATH = self.originals["DB_PATH"]
        server.AI_REQUEST_LOG_PATH = self.originals["AI_REQUEST_LOG_PATH"]
        server.PROVIDER_BLOCKLIST_PATH = self.originals["PROVIDER_BLOCKLIST_PATH"]
        server.SCORING_WORKER_LOG_PATH = self.originals["SCORING_WORKER_LOG_PATH"]
        server.call_openrouter = self.originals["call_openrouter"]
        server.scoring_concurrency = self.originals["scoring_concurrency"]
        server.start_scoring_worker_process = self.originals["start_scoring_worker_process"]
        if self.originals["OPENROUTER_KEY"] is None:
            os.environ.pop("OPENROUTER_KEY", None)
        else:
            os.environ["OPENROUTER_KEY"] = self.originals["OPENROUTER_KEY"]
        self.temp_dir.cleanup()

    def connect(self):
        connection = sqlite3.connect(server.DB_PATH)
        connection.row_factory = sqlite3.Row
        return connection

    def create_companies_table(self):
        with self.connect() as connection:
            connection.executescript(
                """
                CREATE TABLE companies (
                    ticker TEXT PRIMARY KEY,
                    rank INTEGER NOT NULL,
                    name TEXT NOT NULL,
                    market_cap TEXT NOT NULL,
                    market_cap_value INTEGER NOT NULL,
                    price TEXT NOT NULL,
                    today TEXT NOT NULL,
                    country TEXT NOT NULL,
                    logo TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    fetched_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );
                """
            )
            now = int(time.time())
            rows = [
                ("AAA", 1, "Alpha", "$ 3.00 T", 3_000_000_000_000, "$300", "1.0%", "USA", "https://logos/aaa.png"),
                ("BBB", 2, "Beta", "$ 2.00 T", 2_000_000_000_000, "$200", "0.0%", "USA", "https://logos/bbb.png"),
                ("CCC", 3, "Gamma", "$ 1.00 T", 1_000_000_000_000, "$100", "-1.0%", "UK", "https://logos/ccc.png"),
            ]
            connection.executemany(
                """
                INSERT INTO companies (
                    ticker, rank, name, market_cap, market_cap_value, price, today,
                    country, logo, source_url, fetched_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [row + (str(server.SOURCE_URL), now, now) for row in rows],
            )

    def create_run(self, company_count=3):
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO scoring_runs (name, prompt, model, status, company_count, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                ("Test Run", "Score COMPANY", MODEL, "queued", company_count, int(time.time())),
            )
            connection.commit()
            return cursor.lastrowid


class AppPreferenceTests(ServerTestCase):
    def test_provider_table_columns_and_order_persist_in_database(self):
        columns = server.save_provider_table_columns_preference(
            ["provider", "costPerMillion", "provider"]
        )
        order = server.save_provider_table_column_order_preference(
            ["costPerMillion", "provider", "costPerMillion"]
        )

        self.assertEqual(columns, ["provider", "costPerMillion"])
        self.assertEqual(columns, server.get_provider_table_columns_preference())
        self.assertEqual(order[:2], ["costPerMillion", "provider"])
        self.assertEqual(order, server.get_provider_table_column_order_preference())
        self.assertEqual(set(order), set(server.PROVIDER_TABLE_COLUMN_KEYS))

    def test_provider_table_columns_reject_invalid_selections(self):
        with self.assertRaisesRegex(ValueError, "Unknown provider table column"):
            server.save_provider_table_columns_preference(["provider", "not-a-column"])

        with self.assertRaisesRegex(ValueError, "Keep at least one provider table column"):
            server.save_provider_table_columns_preference([])

    def test_portfolio_table_columns_persist_in_database(self):
        saved = server.save_portfolio_table_columns_preference(
            ["company", "weight", "weightUplift", "company"]
        )

        self.assertEqual(saved, ["company", "weight", "weightUplift"])
        self.assertEqual(
            server.get_portfolio_table_columns_preference(),
            ["company", "weight", "weightUplift"],
        )

    def test_portfolio_table_columns_reject_invalid_selections(self):
        with self.assertRaisesRegex(ValueError, "Unknown portfolio table column"):
            server.save_portfolio_table_columns_preference(["company", "not-a-column"])

        with self.assertRaisesRegex(ValueError, "Keep at least one portfolio table column"):
            server.save_portfolio_table_columns_preference([])

    def test_portfolio_table_column_order_persists_and_appends_new_columns(self):
        saved = server.save_portfolio_table_column_order_preference(
            ["weight", "company", "weight"]
        )

        self.assertEqual(saved[:2], ["weight", "company"])
        self.assertEqual(saved, server.get_portfolio_table_column_order_preference())
        self.assertEqual(set(saved), set(server.PORTFOLIO_TABLE_COLUMN_KEYS))

    def test_portfolio_table_column_order_rejects_unknown_column(self):
        with self.assertRaisesRegex(ValueError, "Unknown portfolio table column"):
            server.save_portfolio_table_column_order_preference(["not-a-column"])

    def test_run_table_columns_persist_in_database(self):
        saved = server.save_run_table_columns_preference(
            ["company", "score", "total", "company"]
        )

        self.assertEqual(saved, ["company", "score", "total"])
        self.assertEqual(
            server.get_run_table_columns_preference(),
            ["company", "score", "total"],
        )

    def test_run_table_columns_reject_unknown_column(self):
        with self.assertRaisesRegex(ValueError, "Unknown run table column"):
            server.save_run_table_columns_preference(["company", "not-a-column"])

    def test_run_table_column_views_persist_separately(self):
        server.save_run_table_columns_preference(["company", "score"], "ranking")
        server.save_run_table_columns_preference(["company", "error"], "failed")

        self.assertEqual(
            server.get_run_table_columns_preference("ranking"),
            ["company", "score"],
        )
        self.assertEqual(
            server.get_run_table_columns_preference("failed"),
            ["company", "error"],
        )

    def test_run_table_column_orders_persist_separately(self):
        ranking = server.save_run_table_column_order_preference(
            ["company", "score", "company"], "ranking"
        )
        failed = server.save_run_table_column_order_preference(
            ["error", "company"], "failed"
        )

        self.assertEqual(ranking[:2], ["company", "score"])
        self.assertEqual(failed[:2], ["error", "company"])
        self.assertEqual(ranking, server.get_run_table_column_order_preference("ranking"))
        self.assertEqual(failed, server.get_run_table_column_order_preference("failed"))
        self.assertEqual(set(ranking), set(server.RUN_TABLE_COLUMN_KEYS) | {"position", "redrive"})
        moved = server.save_run_table_column_order_preference(["redrive", "company", "position"], "failed")
        self.assertEqual(server.get_run_table_column_order_preference("failed"), moved)

    def test_run_table_column_order_rejects_unknown_column(self):
        with self.assertRaisesRegex(ValueError, "Unknown run table column"):
            server.save_run_table_column_order_preference(["not-a-column"])

    def test_run_table_columns_reject_unknown_view(self):
        with self.assertRaisesRegex(ValueError, "Unknown run table view"):
            server.get_run_table_columns_preference("other")

    def test_legacy_run_table_columns_add_search_before_details(self):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO app_preferences (key, value, updated_at) VALUES (?, ?, ?)",
                (
                    server.RUN_TABLE_COLUMNS_PREFERENCE_KEY,
                    json.dumps(["company", "actions"]),
                    int(time.time()),
                ),
            )

        self.assertEqual(
            server.get_run_table_columns_preference(),
            ["scorePercentile", "confidence", "company", "industry", "description", "model", "conclusion", "search", "chart", "dashboard", "sec", "actions"],
        )

    def test_previous_column_preferences_add_price_chart_before_details(self):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO app_preferences (key, value, updated_at) VALUES (?, ?, ?)",
                (
                    server.RUN_TABLE_COLUMNS_PREFERENCE_KEY,
                    json.dumps(
                        {"version": 3, "columns": ["company", "search", "actions"]}
                    ),
                    int(time.time()),
                ),
            )

        self.assertEqual(
            server.get_run_table_columns_preference(),
            ["scorePercentile", "confidence", "company", "industry", "description", "model", "conclusion", "search", "chart", "dashboard", "sec", "actions"],
        )

    def test_previous_column_preferences_add_dashboard_before_details(self):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO app_preferences (key, value, updated_at) VALUES (?, ?, ?)",
                (
                    server.RUN_TABLE_COLUMNS_PREFERENCE_KEY,
                    json.dumps(
                        {
                            "version": 4,
                            "columns": ["company", "search", "chart", "actions"],
                        }
                    ),
                    int(time.time()),
                ),
            )

        self.assertEqual(
            server.get_run_table_columns_preference(),
            ["scorePercentile", "confidence", "company", "industry", "description", "model", "conclusion", "search", "chart", "dashboard", "sec", "actions"],
        )

    def test_version_7_ranking_columns_add_conclusion_before_search(self):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO app_preferences (key, value, updated_at) VALUES (?, ?, ?)",
                (
                    server.RUN_TABLE_COLUMNS_PREFERENCE_KEYS["ranking"],
                    json.dumps({"version": 7, "columns": ["score", "company", "search", "time"]}),
                    int(time.time()),
                ),
            )

        self.assertEqual(
            server.get_run_table_columns_preference("ranking"),
            ["score", "company", "industry", "description", "model", "conclusion", "search", "sec", "time"],
        )

    def test_version_11_columns_gain_sec_lookup_after_dashboard(self):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO app_preferences (key, value, updated_at) VALUES (?, ?, ?)",
                (
                    server.RUN_TABLE_COLUMNS_PREFERENCE_KEYS["ranking"],
                    json.dumps({"version": 11, "columns": ["score", "company", "dashboard", "actions"]}),
                    int(time.time()),
                ),
            )
            connection.commit()

        self.assertEqual(
            server.get_run_table_columns_preference("ranking"),
            ["score", "company", "dashboard", "sec", "actions"],
        )

    def test_saved_column_order_places_new_column_after_its_default_neighbour(self):
        allowed = ("position",) + server.RUN_TABLE_COLUMN_KEYS + ("redrive",)
        saved = [key for key in allowed if key != "conclusion"]
        saved.remove("error")
        saved.insert(saved.index("chart"), "error")  # user moved Error after Search
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO app_preferences (key, value, updated_at) VALUES (?, ?, ?)",
                (server.RUN_TABLE_COLUMN_ORDER_PREFERENCE_KEYS["ranking"], json.dumps(saved), int(time.time())),
            )

        order = server.get_run_table_column_order_preference("ranking")
        self.assertEqual(order[order.index("error") + 1], "conclusion")
        self.assertEqual(sorted(order), sorted(allowed))

    def test_version_8_columns_add_model_after_market_cap_in_both_views(self):
        for view in ("ranking", "failed"):
            with self.connect() as connection:
                connection.execute(
                    "INSERT OR REPLACE INTO app_preferences (key, value, updated_at) VALUES (?, ?, ?)",
                    (
                        server.RUN_TABLE_COLUMNS_PREFERENCE_KEYS[view],
                        json.dumps({"version": 8, "columns": ["score", "company", "marketCap", "time"]}),
                        int(time.time()),
                    ),
                )
                connection.commit()
            # Ranking also gains Industry (version 10); the failed view does not.
            expected = ["score", "company", "marketCap", "industry", "description", "model", "time", "sec"] if view == "ranking" else ["score", "company", "marketCap", "model", "time", "sec"]
            self.assertEqual(server.get_run_table_columns_preference(view), expected)

    def test_run_results_show_model_and_sort_by_it(self):
        run_id = server.create_scoring_run("Model column", "Score COMPANY", MODEL, company_count=2)
        with mock.patch.object(server, "call_openrouter", return_value="Score: 70"):
            server.score_run_worker(run_id)
        label = server.model_label(MODEL)
        self.assertNotEqual(label, MODEL)
        self.assertEqual({result["model"] for result in server.get_run(run_id)["results"]}, {label})

        sub_id = server.create_scoring_run("Subagent model column", "Score COMPANY", "subagents", company_count=2)
        server.record_subagent_results(sub_id, [
            {"ticker": "AAA", "score": 70, "model": "zeta-model"},
            {"ticker": "BBB", "score": 60, "model": "alpha-model"},
        ])
        page = server.paginated_run(sub_id, 1, 100, "ranking", "model", "asc")
        self.assertEqual([result["model"] for result in page["results"]], ["alpha-model", "zeta-model"])

    def test_partial_company_refresh_ranks_unrefreshed_companies_after_the_top(self):
        import fetch_companies_to_db
        connection = sqlite3.connect(":memory:")
        connection.row_factory = sqlite3.Row
        fetch_companies_to_db.create_schema(connection)
        row = lambda ticker, rank: (ticker, rank, ticker, "$1", 1, "$1", "0%", "USA", "", "x", 1, 1)
        connection.executemany(
            "INSERT INTO companies VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [row("A", 1), row("B", 2), row("C", 3), row("D", 4)],
        )
        fresh = [{"ticker": ticker, "rank": rank, "name": ticker, "marketCap": "$2", "marketCapValue": 2,
                  "price": "$2", "today": "1%", "country": "USA", "logo": ""} for ticker, rank in (("C", 1), ("A", 2))]
        fetch_companies_to_db.upsert_companies(connection, fresh, 99)
        self.assertEqual(
            [tuple(r) for r in connection.execute("SELECT ticker, rank FROM companies ORDER BY rank")],
            [("C", 1), ("A", 2), ("B", 3), ("D", 4)],
        )

    def test_companies_left_out_of_a_top_refresh_stay_available(self):
        with self.connect() as connection:
            connection.execute("UPDATE companies SET fetched_at = fetched_at + 100 WHERE ticker = 'AAA'")
            connection.commit()
        self.assertEqual(len(server.db_companies()), 3)
        self.assertEqual(server.normalize_company_count(3), 3)
        page = server.paginated_companies(page=1, page_size=100)
        self.assertEqual(page["pagination"]["universe_total"], 3)

    def test_company_refresh_is_due_after_each_weekday_close(self):
        from datetime import datetime
        # Tuesday after 5 PM -> Tuesday's close; Monday morning and the weekend -> Friday's close.
        self.assertEqual(server.last_company_close(datetime(2026, 12, 8, 18, 30)), datetime(2026, 12, 8, 17, 0))
        self.assertEqual(server.last_company_close(datetime(2026, 12, 7, 9, 0)), datetime(2026, 12, 4, 17, 0))
        self.assertEqual(server.last_company_close(datetime(2026, 12, 6, 12, 0)), datetime(2026, 12, 4, 17, 0))
        friday_close = datetime(2026, 12, 4, 17, 0).timestamp()
        with mock.patch.object(server, "last_company_fetch_at", return_value=friday_close + 60):
            self.assertFalse(server.company_refresh_due(datetime(2026, 12, 7, 9, 0)))
            self.assertTrue(server.company_refresh_due(datetime(2026, 12, 7, 17, 5)))
        with mock.patch.object(server, "last_company_fetch_at", return_value=None):
            self.assertTrue(server.company_refresh_due())

    def test_response_conclusion_finds_the_section_in_common_formats(self):
        cases = {
            "Analysis.\n\n## Conclusion\nStrong moat.\n\nMore text.\n\nscore: 70": "Strong moat.\n\nMore text.",
            "Body\n**Conclusion:** Fine company.\n**score: 60**": "Fine company.",
            "Body\n**Conclusion (approx. 100 words):**\nText here.\n\n---\nScore: 5": "Text here.",
            "Body\n**6. Conclusion**\nBelow market.\n\n## Score\n40": "Below market.",
            "Body\n\nIn conclusion, a decent pick.\n55": "In conclusion, a decent pick.",
            "Just a number: 50": None,
            "": None,
        }
        for response, expected in cases.items():
            with self.subTest(response=response):
                self.assertEqual(server.response_conclusion(response), expected)

    def test_score_percentiles_use_average_rank_for_ties(self):
        results = [
            {"ticker": "LOW", "score": 50, "error": None},
            {"ticker": "MID1", "score": 75, "error": None},
            {"ticker": "MID2", "score": 75, "error": None},
            {"ticker": "HIGH", "score": 100, "error": None},
            {"ticker": "FAIL", "score": None, "error": "failed"},
        ]

        server.add_score_percentiles(results)

        self.assertEqual(results[0]["score_percentile"], 0)
        self.assertEqual(results[1]["score_percentile"], 50)
        self.assertEqual(results[2]["score_percentile"], 50)
        self.assertEqual(results[3]["score_percentile"], 100)
        self.assertIsNone(results[4]["score_percentile"])

    def test_single_score_is_100th_percentile(self):
        results = [{"ticker": "ONLY", "score": 80, "error": None}]

        server.add_score_percentiles(results)

        self.assertEqual(results[0]["score_percentile"], 100)


class ConfidenceScoreTests(ServerTestCase):
    def test_confidence_runs_are_separate_and_can_be_pinned(self):
        standard_run_id = self.create_run()
        confidence_run_id = self.create_run()
        with self.connect() as connection:
            connection.execute(
                "UPDATE scoring_runs SET run_type = 'confidence', name = ? WHERE id = ?",
                ("Confidence Dataset", confidence_run_id),
            )

        pinned = server.set_pinned_confidence_run(confidence_run_id)

        self.assertTrue(pinned["pinned"])
        self.assertEqual(server.pinned_confidence_run_id(), confidence_run_id)
        self.assertEqual([run["id"] for run in server.list_runs()], [standard_run_id])
        self.assertEqual([run["id"] for run in server.list_confidence_runs()], [confidence_run_id])
        self.assertTrue(server.list_confidence_runs()[0]["pinned"])

    def test_minimum_confidence_filters_before_queueing(self):
        confidence_run_id = self.create_run()
        companies = server.scoring_companies(3)
        with self.connect() as connection:
            connection.execute(
                "UPDATE scoring_runs SET run_type = 'confidence' WHERE id = ?",
                (confidence_run_id,),
            )
            server.save_result(connection, confidence_run_id, companies[0], 90, "90", None)
            server.save_result(connection, confidence_run_id, companies[1], 60, "60", None)
            connection.commit()
        server.set_pinned_confidence_run(confidence_run_id)

        eligible, used_run_id, excluded = server.filter_companies_by_confidence(companies, 75)

        self.assertEqual([company["ticker"] for company in eligible], ["AAA"])
        self.assertEqual(used_run_id, confidence_run_id)
        self.assertEqual(excluded, 2)

    def test_latest_confidence_scores_returns_full_latest_run_universe(self):
        older_run_id = self.create_run(company_count=1)
        latest_run_id = self.create_run(company_count=3)
        companies = server.scoring_companies(3)
        with self.connect() as connection:
            connection.execute(
                "UPDATE scoring_runs SET prompt = ?, created_at = ? WHERE id = ?",
                (server.CONFIDENCE_SCORE_PROMPT, 100, older_run_id),
            )
            connection.execute(
                "UPDATE scoring_runs SET prompt = ?, created_at = ?, status = ? WHERE id = ?",
                (server.CONFIDENCE_SCORE_PROMPT, 200, "completed", latest_run_id),
            )
            server.snapshot_run_companies(connection, latest_run_id, companies)
            server.save_result(connection, latest_run_id, companies[0], 91, "Explanation 91", None)
            server.save_result(connection, latest_run_id, companies[1], None, None, "Provider timeout")
            server.update_run_counts(connection, latest_run_id)
            connection.commit()

        payload = server.latest_confidence_scores()

        self.assertEqual(payload["run"]["id"], latest_run_id)
        self.assertEqual(len(payload["scores"]), 3)
        self.assertEqual(payload["scores"][0]["ticker"], "AAA")
        self.assertEqual(payload["scores"][0]["score"], 91)
        self.assertEqual(payload["scores"][1]["ticker"], "BBB")
        self.assertEqual(payload["scores"][1]["error"], "Provider timeout")
        self.assertEqual(payload["scores"][2]["ticker"], "CCC")
        self.assertIsNone(payload["scores"][2]["score"])

    def test_latest_confidence_scores_handles_missing_run(self):
        self.assertEqual(server.latest_confidence_scores(), {"run": None, "scores": []})


class PromptAndParsingTests(ServerTestCase):
    def test_low_cost_provider_prioritizes_output_then_input_price(self):
        supported = ["max_tokens", "reasoning", "temperature"]
        endpoints = [
            {
                "provider_name": "Cheap Input",
                "tag": "cheap-input/fp8",
                "status": 0,
                "max_completion_tokens": 4096,
                "supported_parameters": supported,
                "pricing": {"prompt": "0.00000001", "completion": "0.00000020"},
            },
            {
                "provider_name": "Cheap Output",
                "tag": "cheap-output/fp8",
                "status": 0,
                "max_completion_tokens": 4096,
                "supported_parameters": supported,
                "pricing": {"prompt": "0.00000009", "completion": "0.00000010"},
            },
            {
                "provider_name": "Tie Winner",
                "tag": "tie-winner/fp8",
                "status": 0,
                "max_completion_tokens": 4096,
                "supported_parameters": supported,
                "pricing": {"prompt": "0.00000008", "completion": "0.00000010"},
            },
        ]

        selected = server.lowest_cost_provider(MODEL, "none", 200, endpoints=endpoints)

        self.assertEqual(selected["provider_name"], "Tie Winner")
        self.assertEqual(selected["tag"], "tie-winner/fp8")

    def test_low_cost_provider_skips_incompatible_and_blocked_endpoints(self):
        endpoints = [
            {
                "provider_name": "SiliconFlow",
                "tag": "siliconflow/fp8",
                "status": 0,
                "max_completion_tokens": 4096,
                "supported_parameters": ["max_tokens", "reasoning", "temperature"],
                "pricing": {"prompt": "0", "completion": "0"},
            },
            {
                "provider_name": "Too Small",
                "tag": "too-small/fp8",
                "status": 0,
                "max_completion_tokens": 100,
                "supported_parameters": ["max_tokens", "reasoning", "temperature"],
                "pricing": {"prompt": "0.00000001", "completion": "0.00000001"},
            },
            {
                "provider_name": "Eligible",
                "tag": "eligible/fp8",
                "status": 0,
                "max_completion_tokens": 4096,
                "supported_parameters": ["max_tokens", "reasoning", "temperature"],
                "pricing": {"prompt": "0.00000002", "completion": "0.00000002"},
            },
        ]

        selected = server.lowest_cost_provider(MODEL, "none", 200, endpoints=endpoints)

        self.assertEqual(selected["provider_name"], "Eligible")

    def test_low_cost_request_pins_one_provider_without_fallbacks(self):
        payload = {
            "choices": [{"message": {"content": "88"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
        }

        class FakeResponse:
            status = 200
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        company = server.scoring_companies(1)[0]
        selected = {
            "provider_name": "Selected Provider",
            "tag": "selected-provider/fp8",
            "prompt_price": 0.1,
            "completion_price": 0.2,
        }
        with mock.patch.object(server.urllib.request, "urlopen", return_value=FakeResponse()) as urlopen:
            server.call_openrouter(
                "Score COMPANY",
                company,
                MODEL,
                reasoning_mode="none",
                run_id=1,
                low_cost_provider=selected,
            )

        request_payload = json.loads(urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(request_payload["provider"]["only"], ["selected-provider/fp8"])
        self.assertFalse(request_payload["provider"]["allow_fallbacks"])

    def test_glm_5_3_flash_model(self):
        self.assertEqual(server.normalize_model("z-ai/glm-5.3-flash"), "z-ai/glm-5.3-flash")

    def test_muse_contributor_model_and_reasoning_settings(self):
        model = "meta/muse-spark-1.3-contributor"
        self.assertEqual(server.normalize_model(model), model)
        option = next(item for item in server.openrouter_model_options() if item["id"] == model)
        self.assertEqual(option["label"], "Muse Spark 1.3 Contributor")
        self.assertEqual(option["default_reasoning_mode"], "medium")
        self.assertEqual(
            server.reasoning_config("minimal", model)["reasoning"],
            {"effort": "minimal", "exclude": False},
        )
        with self.assertRaisesRegex(ValueError, "not available for this model"):
            server.normalize_reasoning_mode("none", model)

    def test_luna_xhigh_model_and_reasoning_settings(self):
        self.assertEqual(server.normalize_model("openai/gpt-5.6-luna"), "openai/gpt-5.6-luna")
        self.assertEqual(
            server.reasoning_config("xhigh", "openai/gpt-5.6-luna")["reasoning"],
            {"effort": "xhigh", "exclude": False},
        )

    def test_reasoning_modes_are_specific_to_each_model(self):
        expected_modes = {
            "meta/muse-spark-1.3-contributor": ["minimal", "low", "medium", "high", "xhigh", "max"],
            "deepseek/deepseek-v4-flash-0731": ["none", "low", "high", "max"],
            "z-ai/glm-5.3-flash": ["low", "high", "max"],
            "openai/gpt-5.6-luna": ["none", "low", "medium", "high", "xhigh", "max"],
            "xiaomi/mimo-v2.5": ["none", "default"],
            "nvidia/nemotron-3-ultra-550b-a55b:free": ["none", "medium", "high"],
        }
        for model, expected in expected_modes.items():
            with self.subTest(model=model):
                self.assertEqual(
                    [mode["id"] for mode in server.reasoning_options(model)],
                    expected,
                )

    def test_reasoning_defaults_follow_model_metadata(self):
        self.assertEqual(server.default_reasoning_mode("deepseek/deepseek-v4-flash-0731"), "high")
        self.assertEqual(server.default_reasoning_mode("z-ai/glm-5.3-flash"), "max")
        self.assertEqual(server.default_reasoning_mode("openai/gpt-5.6-luna"), "medium")
        self.assertEqual(server.default_reasoning_mode("xiaomi/mimo-v2.5"), "none")
        self.assertEqual(server.default_reasoning_mode("nvidia/nemotron-3-ultra-550b-a55b:free"), "high")

    def test_mandatory_reasoning_model_rejects_non_reasoning(self):
        with self.assertRaisesRegex(ValueError, "not available for this model"):
            server.normalize_reasoning_mode("none", "z-ai/glm-5.3-flash")

    def test_mimo_uses_enabled_flag_instead_of_unsupported_effort(self):
        self.assertEqual(
            server.reasoning_config("default", "xiaomi/mimo-v2.5")["reasoning"],
            {"enabled": True, "exclude": False},
        )
        self.assertEqual(
            server.reasoning_config("none", "xiaomi/mimo-v2.5")["reasoning"],
            {"enabled": False, "exclude": False},
        )

    def test_luna_xhigh_request_payload(self):
        payload = {
            "choices": [{"message": {"content": "88"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
        }

        class FakeResponse:
            status = 200
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        company = server.scoring_companies(1)[0]
        with mock.patch.object(server.urllib.request, "urlopen", return_value=FakeResponse()) as urlopen:
            server.call_openrouter(
                "Score COMPANY",
                company,
                "openai/gpt-5.6-luna",
                reasoning_mode="xhigh",
                run_id=1,
            )

        request_payload = json.loads(urlopen.call_args.args[0].data.decode("utf-8"))
        self.assertEqual(request_payload["model"], "openai/gpt-5.6-luna")
        self.assertEqual(request_payload["reasoning"], {"effort": "xhigh", "exclude": False})
        self.assertNotIn("temperature", request_payload)

    def test_http_response_deadline_interrupts_a_stalled_read(self):
        class StalledResponse:
            def __init__(self):
                self.closed = threading.Event()

            def read(self):
                self.closed.wait(1)
                raise OSError("response closed")

            def close(self):
                self.closed.set()

        started_at = time.monotonic()
        with self.assertRaisesRegex(TimeoutError, "attempt limit"):
            server.read_http_response_with_deadline(StalledResponse(), 0.02)
        self.assertLess(time.monotonic() - started_at, 0.5)

    def test_openrouter_timeout_scales_with_response_token_limit(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("OPENROUTER_ATTEMPT_TIMEOUT_SECONDS", None)
            self.assertEqual(server.openrouter_attempt_timeout_seconds(200), 90)
            self.assertEqual(server.openrouter_attempt_timeout_seconds(3000), 240)
            self.assertEqual(server.openrouter_attempt_timeout_seconds(32768), 900)

    def test_connection_timeout_switches_provider_and_records_separate_timings(self):
        providers = [{"tag": "first", "provider_name": "First"}, {"tag": "second", "provider_name": "Second"}]
        self.connection_providers_mock.return_value = providers
        sent = []
        def fetch(request, timeout, timing):
            sent.append(json.loads(request.data))
            timing["connection_ms"] = 10000 if len(sent) == 1 else 123
            if len(sent) == 1:
                raise server.ConnectionDeadline("Connection timed out")
            timing["response_ms"] = 15000
            return {"choices": [{"message": {"content": "Score: 80"}, "finish_reason": "stop"}]}, 200, {}
        with mock.patch.object(server, "fetch_completion", side_effect=fetch), mock.patch.dict(os.environ, {"OPENROUTER_MAX_ATTEMPTS": "3"}):
            result = server.call_openrouter("Score COMPANY", server.scoring_companies(1)[0], MODEL, bypass_cache=True)
        self.assertEqual(result, "Score: 80")
        self.assertEqual([p["provider"]["only"] for p in sent], [["first"], ["second"]])
        self.assertTrue(all(p["stream"] and not p["provider"]["allow_fallbacks"] for p in sent))
        logs = json.loads(server.AI_REQUEST_LOG_PATH.read_text())
        self.assertEqual(logs[-2]["timing"]["connection_ms"], 10000)
        self.assertEqual(logs[-1]["timing"]["response_ms"], 15000)

    def test_no_repeat_of_only_provider_after_connection_timeout(self):
        self.connection_providers_mock.return_value = [{"tag": "only", "provider_name": "Only"}]
        with mock.patch.object(server, "fetch_completion", side_effect=server.ConnectionDeadline("timeout")) as fetch:
            with self.assertRaises(server.ConnectionDeadline):
                server.call_openrouter("Score COMPANY", server.scoring_companies(1)[0], MODEL)
        self.assertEqual(fetch.call_count, 1)

    def test_rate_limit_and_server_errors_try_another_provider(self):
        import io
        for status in (429, 503):
            with self.subTest(status=status):
                self.connection_providers_mock.return_value = [
                    {"tag": "first", "provider_name": "First"},
                    {"tag": "second", "provider_name": "Second"},
                ]
                sent = []
                def fetch(request, timeout, timing):
                    sent.append(json.loads(request.data)["provider"]["only"])
                    if len(sent) == 1:
                        raise server.urllib.error.HTTPError(request.full_url, status, "Provider unavailable", {}, io.BytesIO(b'{"error":{"message":"Overloaded"}}'))
                    return {"choices": [{"message": {"content": "Score: 80"}, "finish_reason": "stop"}]}, 200, {}
                with mock.patch.object(server, "fetch_completion", side_effect=fetch), mock.patch.dict(os.environ, {"OPENROUTER_MAX_ATTEMPTS": "3"}):
                    result = server.call_openrouter("Score COMPANY", server.scoring_companies(1)[0], MODEL)
                self.assertEqual(result, "Score: 80")
                self.assertEqual(sent, [["first"], ["second"]])

    def test_retry_recalculates_content_length_for_longer_provider_name(self):
        import io
        self.connection_providers_mock.return_value = [
            {"tag": "deepinfra/fp4", "provider_name": "DeepInfra"},
            {"tag": "inference-net/fp4", "provider_name": "InferenceNet"},
        ]
        requests = []
        def send(request, timeout):
            # urllib adds this header to the Request during transmission.
            declared = request.get_header("Content-length")
            if declared is None:
                request.add_unredirected_header("Content-length", str(len(request.data)))
            self.assertEqual(int(request.get_header("Content-length")), len(request.data))
            body = json.loads(request.data)
            self.assertIs(body["stream"], True)
            self.assertEqual(request.get_header("X-openrouter-cache"), "false")
            requests.append(request)
            if len(requests) == 1:
                raise server.urllib.error.HTTPError(request.full_url, 429, "Overloaded", {}, io.BytesIO(b'{"error":{"message":"Overloaded"}}'))
            response = mock.MagicMock()
            response.__enter__.return_value = response
            response.status = 200
            response.headers = {}
            response.read.return_value = b'{"choices":[{"message":{"content":"Score: 80"},"finish_reason":"stop"}]}'
            return response
        with mock.patch.object(server.urllib.request, "urlopen", side_effect=send), mock.patch.dict(os.environ, {"OPENROUTER_MAX_ATTEMPTS": "3"}):
            result = server.call_openrouter("Score COMPANY", server.scoring_companies(1)[0], MODEL, bypass_cache=True)
        self.assertEqual(result, "Score: 80")
        self.assertEqual(len(requests), 2)
        self.assertGreater(len(requests[1].data), len(requests[0].data))

    def test_openrouter_timeout_allows_an_explicit_override(self):
        with mock.patch.dict(os.environ, {"OPENROUTER_ATTEMPT_TIMEOUT_SECONDS": "150"}):
            self.assertEqual(server.openrouter_attempt_timeout_seconds(3000), 150)

    def test_wasted_cost_counts_failed_attempts_even_after_success(self):
        entries = [
            {"run_id": 7, "company": {"ticker": "AAA"}, "response": {"success": False}, "token_stats": {"cost": 0.005}},
            {"run_id": 7, "company": {"ticker": "AAA"}, "response": {"success": True}, "token_stats": {"cost": 0.01}},
            {"run_id": 7, "response": {"success": False}, "token_stats": {"cost": 0}},
            {"run_id": 7, "response": {"success": False}, "token_stats": None},
            {"run_id": 8, "response": {"success": False}, "token_stats": {"cost": 9}},
        ]
        with mock.patch.object(server, "ai_request_entries", return_value=entries):
            stats = server.ai_request_stats_for_run(7)
        self.assertAlmostEqual(stats["cost"], 0.015)
        self.assertAlmostEqual(stats["wasted_cost"], 0.005)
        self.assertEqual(stats["failed_cost_unknown_count"], 1)

    def test_attempt_timing_averages_exclude_missing_measurements(self):
        entries = [
            {"run_id": 7, "timing": {"connection_ms": 100, "response_ms": 900, "duration_ms": 1000}},
            {"run_id": 7, "timing": {"connection_ms": 300, "duration_ms": 300}},
            {"run_id": 7, "timing": {"duration_ms": 2000}},
            {"run_id": 8, "timing": {"connection_ms": 9999}},
        ]
        with mock.patch.object(server, "ai_request_entries", return_value=entries):
            stats = server.ai_request_stats_for_run(7)
            empty = server.ai_request_stats_for_run(9)
        self.assertEqual(stats["average_connection_ms"], 200)
        self.assertEqual(stats["average_response_ms"], 900)
        self.assertEqual(stats["average_attempt_ms"], 1100)
        self.assertEqual(stats["response_timing_sample_size"], 1)
        self.assertIsNone(empty["average_connection_ms"])

    def test_run_stats_include_average_response_tokens_without_reasoning(self):
        run_id = self.create_run(company_count=1)
        with self.connect() as connection:
            server.save_result(connection, run_id, server.scoring_companies(1)[0], 70, "70", None)
        entries = [
            {
                "run_id": run_id,
                "company": {"ticker": "AAA"},
                "response": {"success": True},
                "token_stats": {
                    "prompt_tokens": 30,
                    "completion_tokens": 120,
                    "total_tokens": 150,
                    "completion_tokens_details": {"reasoning_tokens": 20},
                },
            },
            {
                "run_id": run_id,
                "company": {"ticker": "BBB"},
                "response": {"success": False},
                "token_stats": {
                    "prompt_tokens": 20,
                    "completion_tokens": 80,
                    "total_tokens": 100,
                    "completion_tokens_details": {"reasoning_tokens": 0},
                },
            },
            {
                "run_id": 8,
                "response": {"success": True},
                "token_stats": {"completion_tokens": 999},
            },
        ]

        entries.insert(0, {**entries[0], "token_stats": {"prompt_tokens": 900, "completion_tokens": 100, "total_tokens": 1000}})
        with mock.patch.object(server, "ai_request_entries", return_value=entries):
            stats = server.ai_request_stats_for_run(run_id)

        self.assertEqual(stats["response_tokens"], 280)
        self.assertEqual(stats["average_prompt_tokens"], 30.0)
        self.assertEqual(stats["average_response_tokens"], 100.0)
        self.assertEqual(stats["reasoning_tokens"], 20)
        self.assertEqual(stats["average_reasoning_tokens"], 20.0)
        self.assertEqual(stats["average_total_tokens"], 150.0)
        self.assertIsNone(stats["tokens_per_second"])
        entries[1]["timing"] = {"response_ms": 2000, "duration_ms": 9000}
        entries[0]["timing"] = {"response_ms": 1}
        entries[2]["timing"] = {"response_ms": 1}
        with mock.patch.object(server, "ai_request_entries", return_value=entries):
            stats = server.ai_request_stats_for_run(run_id)
        self.assertEqual(stats["tokens_per_second"], 60.0)
        self.assertEqual(stats["throughput_sample_size"], 1)
        for invalid in (0, -1, "bad", float("nan")):
            entries[1]["timing"]["response_ms"] = invalid
            with mock.patch.object(server, "ai_request_entries", return_value=entries):
                self.assertIsNone(server.ai_request_stats_for_run(run_id)["tokens_per_second"])


    def test_provider_stats_group_requests_and_trace_visibility(self):
        entries = [
            {
                "run_id": 7,
                "company": {"ticker": "AAA"},
                "response": {
                    "success": True,
                    "provider": "Provider One",
                    "reasoning": "Visible trace",
                    "cache": {"status": "MISS"},
                },
                "timing": {"duration_ms": 1000},
                "token_stats": {
                    "prompt_tokens": 10,
                    "completion_tokens": 30,
                    "total_tokens": 40,
                    "cost": 0.001,
                    "cost_details": {
                        "upstream_inference_prompt_cost": 0.000002,
                        "upstream_inference_completions_cost": 0.000009,
                    },
                    "completion_tokens_details": {"reasoning_tokens": 20},
                },
            },
            {
                "run_id": 7,
                "company": {"ticker": "BBB"},
                "response": {
                    "success": False,
                    "provider": "Provider One",
                    "cache": {"status": "HIT"},
                },
                "timing": {"duration_ms": 3000},
                "token_stats": {},
            },
            {
                "run_id": 7,
                "company": {"ticker": "CCC"},
                "response": {"success": False},
                "timing": {"duration_ms": 500},
                "token_stats": {},
            },
            {"run_id": 8, "response": {"success": True, "provider": "Other"}},
        ]

        with mock.patch.object(server, "ai_request_entries", return_value=entries):
            stats = server.provider_stats_for_run(7)

        self.assertEqual([row["provider"] for row in stats], ["Provider One", "Not reported"])
        provider = stats[0]
        self.assertEqual(provider["request_count"], 2)
        self.assertEqual(provider["stock_count"], 2)
        self.assertEqual(provider["successful_request_count"], 1)
        self.assertEqual(provider["failed_request_count"], 1)
        self.assertEqual(provider["success_rate_percent"], 50.0)
        self.assertEqual(provider["response_tokens"], 20)
        self.assertEqual(provider["reasoning_tokens"], 40)
        self.assertEqual(provider["total_tokens"], 80)
        self.assertEqual(provider["cost"], 0.001)
        self.assertEqual(provider["cost_per_million_tokens"], 12.5)
        self.assertEqual(provider["input_cost_per_million_tokens"], 0.2)
        self.assertEqual(provider["output_cost_per_million_tokens"], 0.3)
        self.assertEqual(provider["average_latency_ms"], 2000)
        self.assertEqual(provider["reasoning_trace_visible_count"], 1)
        self.assertEqual(provider["reasoning_trace_visible_percent"], 100.0)
        self.assertEqual(provider["cache_hit_count"], 1)

    def test_token_limit_risk_reports_observed_rate_and_uncertainty(self):
        risk = server.estimate_token_limit_failure_risk([True] * 2 + [False] * 8)
        self.assertEqual(risk["probability"], 0.2)
        self.assertAlmostEqual(risk["lower"], 0.05668, places=4)
        self.assertAlmostEqual(risk["upper"], 0.50984, places=4)
        zero = server.estimate_token_limit_failure_risk([False] * 10)
        self.assertIsNone(zero["one_in"])
        self.assertGreater(zero["upper"], 0.27)
        self.assertIsNone(server.estimate_token_limit_failure_risk([])["probability"])
        self.assertEqual(server.estimate_token_limit_failure_risk([True] * 10)["probability"], 1)

    def test_run_token_limit_risk_keeps_first_outcome_and_excludes_unknowns(self):
        def entry(ticker, response, budget=1000):
            return {"run_id": 7, "company": {"ticker": ticker},
                    "request": {"max_tokens": budget}, "response": response}
        entries = [
            entry("A", {"success": False, "finish_reason": "length"}),
            entry("A", {"success": True}),
            entry("B", {"success": False, "error": "timeout"}),
            entry("B", {"success": True}),
            entry("C", {"success": True}, 2000),
            entry("D", {"success": True}, None),
            entry("E", {"success": True, "cache": {"status": "HIT"}}),
            entry("F", {"success": False, "error": "connection failed"}),
        ]
        with mock.patch.object(server, "ai_request_entries", return_value=entries):
            stats = server.ai_request_stats_for_run(7, token_limit=1000)
        self.assertEqual(stats["token_limit_risk_sample_size"], 2)
        self.assertEqual(stats["token_limit_risk_failures"], 1)
        self.assertEqual(stats["token_limit_risk_probability"], 0.5)

    def test_request_stats_by_ticker_include_duration(self):
        entries = [
            {
                "run_id": 7,
                "company": {"ticker": "AAA"},
                "response": {"success": True},
                "timing": {"duration_ms": 18425},
                "token_stats": {"prompt_tokens": 10, "completion_tokens": 20},
            }
        ]

        with mock.patch.object(server, "ai_request_entries", return_value=entries):
            stats = server.ai_request_stats_by_ticker(7)

        self.assertEqual(stats["AAA"]["duration_ms"], 18425)

    def test_request_stats_by_ticker_include_token_budget_percent(self):
        entries = [
            {
                "run_id": 7,
                "company": {"ticker": "AAA"},
                "request": {"max_tokens": 2000},
                "response": {"success": True},
                "token_stats": {
                    "completion_tokens": 1250,
                    "completion_tokens_details": {"reasoning_tokens": 800},
                },
            }
        ]

        with mock.patch.object(server, "ai_request_entries", return_value=entries):
            stats = server.ai_request_stats_by_ticker(7)

        self.assertEqual(stats["AAA"]["token_budget"], 2000)
        self.assertEqual(stats["AAA"]["token_budget_used_percent"], 62.5)

    def test_company_universe_keeps_companies_a_top_refresh_skipped(self):
        with self.connect() as connection:
            latest_fetch = connection.execute("SELECT MAX(fetched_at) FROM companies").fetchone()[0]
            connection.execute(
                """
                INSERT INTO companies (
                    ticker, rank, name, market_cap, market_cap_value, price, today,
                    country, logo, source_url, fetched_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    "OLD",
                    1,
                    "Old Company",
                    "$ 4.00 T",
                    4_000_000_000_000,
                    "$400",
                    "0.0%",
                    "USA",
                    "https://logos/old.png",
                    str(server.SOURCE_URL),
                    latest_fetch - 1,
                    latest_fetch - 1,
                ),
            )
            connection.commit()

        # Only a full refresh removes companies; a top-2,000 refresh leaves the rest available.
        self.assertEqual(sorted(company["ticker"] for company in server.db_companies()), ["AAA", "BBB", "CCC", "OLD"])
        self.assertEqual(server.companies_for_tickers(["OLD"])[0]["name"], "Old Company")

    def test_us_stock_list_sync_uses_latest_us_companies_in_rank_order(self):
        with self.connect() as connection:
            fetched_at = connection.execute("SELECT MAX(fetched_at) FROM companies").fetchone()[0]
            result = sync_us_stock_list(connection, fetched_at)

        stock_list = server.get_stock_list(result["list_id"])
        self.assertEqual(stock_list["name"], "All US Stocks")
        self.assertEqual([company["ticker"] for company in stock_list["companies"]], ["AAA", "BBB"])

    def test_us_stock_list_skips_foreign_exchange_listings_labeled_us(self):
        with self.connect() as connection:
            fetched_at = connection.execute("SELECT MAX(fetched_at) FROM companies").fetchone()[0]
            connection.execute(
                """INSERT INTO companies VALUES ('OZON.ME', 4, 'Ozon', '$ 9.52 B', 9520000000,
                   '$42', '0.0%', 'USA', '', 'test', ?, ?)""",
                (fetched_at, fetched_at),
            )
            connection.execute(
                """INSERT INTO companies VALUES ('BRK-B', 5, 'Berkshire Hathaway', '$ 1.2 T', 1200000000000,
                   '$500', '0.0%', 'USA', '', 'test', ?, ?)""",
                (fetched_at, fetched_at),
            )
            connection.commit()
            result = sync_us_stock_list(connection, fetched_at)

        stock_list = server.get_stock_list(result["list_id"])
        self.assertEqual([company["ticker"] for company in stock_list["companies"]], ["AAA", "BBB", "BRK-B"])

    def test_prompt_for_company_includes_name_and_ticker(self):
        prompt = server.prompt_for_company(
            "Rate COMPANY from 0 to 100",
            {"name": "NVIDIA", "ticker": "NVDA"},
        )
        self.assertEqual(prompt, "Rate NVIDIA (ticker: NVDA) from 0 to 100")

    def test_prompt_for_company_replaces_explicit_ticker_keyword(self):
        prompt = server.prompt_for_company(
            "Rate (COMPANY, ticker: TICKER) from 0 to 100",
            {"name": "NVIDIA", "ticker": "NVDA"},
        )
        self.assertEqual(prompt, "Rate (NVIDIA, ticker: NVDA) from 0 to 100")

    def test_parse_companies_extracts_absolute_logo_url(self):
        html = """
        <table>
          <tr>
            <td class="rank-td">1</td>
            <td>
              <img class="company-logo" src="/img/company-logos/64/NVDA.png">
              <div class="company-name">NVIDIA</div>
              <div class="company-code">NVDA</div>
            </td>
            <td></td>
            <td>$ 5.358 T</td>
            <td>$221.24</td>
            <td><span>1.23%</span></td>
            <td>USA</td>
          </tr>
        </table>
        """
        companies = server._parse_companies(html)
        self.assertEqual(companies[0]["ticker"], "NVDA")
        self.assertEqual(companies[0]["logo"], "https://companiesmarketcap.com/img/company-logos/64/NVDA.png")

    def test_parse_companies_handles_rank_arrows_ticker_badges_and_price_change(self):
        # CompaniesMarketCap's December 2026 markup: a rank-change arrow in the rank cell,
        # a rank badge inside the ticker, and the day's change inside the price cell.
        html = """<table><tr><td class="fav"><img src="/img/fav.svg"></td>
        <td class="rank-td td-right" data-sort="2"><span class="mover up responsive-hidden"><i class="arrow"></i> 1</span>2</td>
        <td class="name-td"><div class="logo-container"><img loading="lazy" class="company-logo" src="/img/company-logos/64/MSFT.png"></div>
        <div class="name-div"><a href="/microsoft/overview/"><div class="company-name">Microsoft</div><div class="company-code"><span class="rank">2</span>MSFT</div></a></div></td>
        <td class="td-right" data-sort="3266857140224"><span class="currency-symbol-left">$</span>3.266 T</td>
        <td class="td-right price-td" data-sort="43991"><div class="price">$439.91</div><div class="price-1d"><span class="percentage-red">0.38%</span></div></td>
        <td data-sort="-38" class="rh-sm"><span class="percentage-red">0.38%</span></td>
        <td class="p-0 sparkline-td red"><svg></svg></td><td>\U0001F1FA\U0001F1F8 <span class="responsive-hidden">USA</span></td></tr></table>"""
        [company] = server._parse_companies(html)
        self.assertEqual(
            (company["rank"], company["ticker"], company["name"], company["price"], company["today"], company["country"]),
            (2, "MSFT", "Microsoft", "$439.91", "-0.38%", "USA"),
        )
        self.assertEqual(company["marketCapValue"], 3_266_000_000_000)

    def test_fetch_all_companies_stops_on_first_empty_page(self):
        def page_html(start_rank):
            return "".join(
                f"""
                <tr>
                  <td class="rank-td">{rank}</td>
                  <td><div class="company-name">Company {rank}</div><div class="company-code">C{rank}</div></td>
                  <td></td><td>$ 1.00 B</td><td>$10.00</td><td>0.00%</td><td>USA</td>
                </tr>
                """
                for rank in range(start_rank, start_rank + 2)
            )

        with mock.patch.object(
            server,
            "_fetch_html",
            side_effect=[page_html(1), page_html(3), "<html>No companies here</html>"],
        ) as fetch:
            progress = []
            companies = server.fetch_top_market_cap_companies(
                None,
                progress_callback=lambda page, count, rank: progress.append((page, count, rank)),
            )

        self.assertEqual([company["ticker"] for company in companies], ["C1", "C2", "C3", "C4"])
        self.assertEqual(progress, [(1, 2, 2), (2, 4, 4)])
        self.assertEqual(fetch.call_count, 3)

    def test_parse_numeric_score_uses_last_number(self):
        score = server.parse_numeric_score(
            "The company has 3 strong product lines and roughly 20 major partners.\nScore: 87"
        )
        self.assertEqual(score, 87)

    def test_parse_numeric_score_supports_decimal_at_end(self):
        score = server.parse_numeric_score("Moat looks above average. Final score: 82.5")
        self.assertEqual(score, 82.5)

    def test_parse_numeric_score_raises_when_no_number(self):
        with self.assertRaises(ValueError):
            server.parse_numeric_score("No numeric score provided")

    def test_response_token_limit_validation(self):
        self.assertEqual(server.normalize_max_tokens("750"), 750)
        with self.assertRaisesRegex(ValueError, "1 to 32,768"):
            server.normalize_max_tokens(0)
        with self.assertRaisesRegex(ValueError, "whole number"):
            server.normalize_max_tokens("many")

    def test_call_openrouter_surfaces_embedded_provider_error(self):
        payload = {
            "error": {
                "code": 502,
                "message": "Upstream error from Nvidia: ResourceExhausted",
            }
        }

        class FakeResponse:
            status = 200

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        company = server.scoring_companies(1)[0]
        with mock.patch.dict(os.environ, {"OPENROUTER_MAX_ATTEMPTS": "1"}):
            with mock.patch.object(server.urllib.request, "urlopen", return_value=FakeResponse()) as urlopen:
                with self.assertRaisesRegex(RuntimeError, "ResourceExhausted"):
                    server.call_openrouter("Score COMPANY", company, MODEL, run_id=1)

        request_headers = {key.lower(): value for key, value in urlopen.call_args.args[0].header_items()}
        self.assertEqual(request_headers["x-openrouter-cache"], "true")
        self.assertEqual(request_headers["x-openrouter-cache-ttl"], "86400")
        entry = json.loads(server.AI_REQUEST_LOG_PATH.read_text())[-1]
        self.assertEqual(entry["response"]["raw_payload"], payload)
        self.assertIn("ResourceExhausted", entry["response"]["error"]["message"])

    def test_call_openrouter_logs_response_cache_hit(self):
        miss_payload = {
            "choices": [{"message": {"content": "77"}, "finish_reason": "stop"}],
            "usage": {
                "prompt_tokens": 5,
                "completion_tokens": 7,
                "total_tokens": 12,
                "cost": 0.01,
                "cost_details": {"upstream_inference_cost": 0.009},
            },
        }
        hit_payload = {
            "choices": [{"message": {"content": "77"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "cost": 0},
        }

        class FakeResponse:
            status = 200

            def __init__(self, payload, status):
                self.payload = payload
                self.headers = {
                    "X-OpenRouter-Cache-Status": status,
                    "X-OpenRouter-Cache-Age": "12" if status == "HIT" else None,
                    "X-OpenRouter-Cache-TTL": "86388",
                }

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(self.payload).encode("utf-8")

        company = server.scoring_companies(1)[0]
        responses = [FakeResponse(miss_payload, "MISS"), FakeResponse(hit_payload, "HIT")]
        with mock.patch.object(server.urllib.request, "urlopen", side_effect=responses):
            server.call_openrouter("Score COMPANY", company, MODEL, run_id=1)
            response = server.call_openrouter("Score COMPANY", company, MODEL, run_id=2)

        self.assertEqual(response, "77")
        raw_entry = json.loads(server.AI_REQUEST_LOG_PATH.read_text())[-1]
        self.assertEqual(raw_entry["response"]["cache"]["status"], "HIT")
        self.assertEqual(raw_entry["token_stats"]["total_tokens"], 0)

        entry = server.find_ai_request_entry(2, company["ticker"])
        self.assertEqual(entry["token_stats"]["prompt_tokens"], 5)
        self.assertEqual(entry["token_stats"]["completion_tokens"], 7)
        self.assertEqual(entry["token_stats"]["total_tokens"], 12)
        self.assertEqual(entry["token_stats"]["cost"], 0)
        self.assertEqual(entry["token_stats"]["cost_details"]["upstream_inference_cost"], 0)
        self.assertTrue(entry["token_stats"]["cache_reused_token_counts"])
        self.assertEqual(entry["response"]["cache"]["token_stats_source"], "matched_prior_request")

        stats = server.ai_request_stats_for_run(2)
        self.assertEqual(stats["total_tokens"], 12)
        self.assertEqual(stats["response_tokens"], 7)
        self.assertEqual(stats["cost"], 0)

    def test_redrive_request_disables_cache_and_logs_policy(self):
        response = mock.MagicMock()
        response.__enter__.return_value = response
        response.status = 200
        response.headers = {}
        response.read.return_value = json.dumps({
            "choices": [{"message": {"content": "Score: 77"}, "finish_reason": "stop"}],
        }).encode()
        with mock.patch.object(server.urllib.request, "urlopen", return_value=response) as send:
            result = server.call_openrouter("Score COMPANY", server.scoring_companies(1)[0], MODEL, run_id=1, bypass_cache=True)
        self.assertEqual(result, "Score: 77")
        headers = {key.lower(): value for key, value in send.call_args.args[0].header_items()}
        self.assertEqual(headers["x-openrouter-cache"], "false")
        self.assertNotIn("x-openrouter-cache-ttl", headers)
        entry = json.loads(server.AI_REQUEST_LOG_PATH.read_text())[-1]
        self.assertEqual(entry["request"]["response_cache"], {"enabled": False, "ttl_seconds": None})

    def test_call_openrouter_rejects_token_limited_response(self):
        payload = {
            "choices": [
                {
                    "message": {"content": "The company has 1 strong product line, but the analysis"},
                    "finish_reason": "length",
                }
            ],
            "usage": {"prompt_tokens": 12, "completion_tokens": 2000, "total_tokens": 2012},
        }

        class FakeResponse:
            status = 200
            headers = {}

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                return False

            def read(self):
                return json.dumps(payload).encode("utf-8")

        company = server.scoring_companies(1)[0]
        with mock.patch.object(server.urllib.request, "urlopen", return_value=FakeResponse()):
            with self.assertRaisesRegex(ValueError, "token limit"):
                server.call_openrouter("Score COMPANY", company, MODEL, run_id=1)

        entry = json.loads(server.AI_REQUEST_LOG_PATH.read_text())[-1]
        self.assertFalse(entry["response"]["success"])
        self.assertEqual(entry["response"]["finish_reason"], "length")
        self.assertEqual(entry["response"]["visible_content"], payload["choices"][0]["message"]["content"])

    def test_historical_token_limited_score_is_invalidated(self):
        run_id = self.create_run(company_count=1)
        company = server.scoring_companies(1)[0]
        with self.connect() as connection:
            server.save_result(connection, run_id, company, 1, "Analysis starts with 1", None)
            server.update_run_counts(connection, run_id)
            connection.commit()
        server.AI_REQUEST_LOG_PATH.write_text(
            json.dumps(
                [
                    {
                        "run_id": run_id,
                        "company": {"ticker": company["ticker"]},
                        "response": {"finish_reason": "length"},
                    }
                ]
            )
        )

        self.assertEqual(server.invalidate_truncated_scoring_results(), 1)
        with self.connect() as connection:
            result = connection.execute(
                "SELECT score, error FROM scoring_results WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            run = connection.execute(
                "SELECT completed_count, failed_count FROM scoring_runs WHERE id = ?",
                (run_id,),
            ).fetchone()
        self.assertIsNone(result["score"])
        self.assertEqual(result["error"], server.TOKEN_LIMIT_ERROR)
        self.assertEqual((run["completed_count"], run["failed_count"]), (0, 1))


class RunWorkerTests(ServerTestCase):
    def test_queue_progress_is_exposed_and_cleared_for_redrive(self):
        run_id = self.create_run(company_count=1)
        server.write_stock_progress(run_id, "AAA", {
            "phase": "generating", "started_at": 10, "connected_at": 11,
            "last_activity_at": 12, "attempt": 2,
        })
        row = server.paginated_run(run_id, view="running")["results"][0]
        self.assertEqual(row["progress"]["phase"], "generating")
        self.assertEqual(row["progress"]["last_activity_at"], 12)
        with self.connect() as connection:
            server.save_result(connection, run_id, server.scoring_companies(1)[0], None, None, "timeout")
            connection.execute("UPDATE scoring_runs SET status = 'completed' WHERE id = ?", (run_id,))
        with mock.patch.object(server, "start_scoring_worker_process"):
            server.redrive_failed_scoring_run(run_id)
        self.assertIsNone(server.paginated_run(run_id, view="queued")["results"][0]["progress"])

    def test_active_redrive_appends_without_duplicate_worker(self):
        run_id = self.create_run(company_count=3)
        companies = server.scoring_companies(3)
        with self.connect() as connection:
            for company in companies[:2]:
                server.save_result(connection, run_id, company, None, None, "timeout")
            connection.execute("UPDATE scoring_runs SET status = 'running', queue_count = 1 WHERE id = ?", (run_id,))
            connection.execute("INSERT INTO scoring_pending VALUES (?, 'CCC')", (run_id,))
        with mock.patch.object(server, "start_scoring_worker_process") as start:
            server.redrive_failed_scoring_run(run_id, ["AAA"])
            with self.assertRaises(ValueError):
                server.redrive_failed_scoring_run(run_id, ["AAA"])
            server.redrive_failed_scoring_run(run_id)
            start.assert_not_called()
        self.assertEqual(server.get_run(run_id)["queue_count"], 3)
        self.assertEqual(server.paginated_run(run_id, view="failed")["results"], [])
        self.assertEqual(server.paginated_run(run_id, view="queued")["result_page"]["counts"]["queued"], 3)

    def test_automatic_retries_are_bounded(self):
        run_id = self.create_run(company_count=1)
        company = server.scoring_companies(1)[0]
        with mock.patch.object(server, "score_company_request", return_value=(company, None, None, "timeout")) as score:
            server.score_run_worker(run_id)
        self.assertEqual(score.call_count, 3)
        self.assertEqual(server.paginated_run(run_id, view="failed")["result_page"]["counts"],
                         {"ranking": 0, "failed": 1, "queued": 0, "running": 0})

    def test_worker_requeues_failure_then_succeeds(self):
        run_id = self.create_run(company_count=3)
        calls = []
        def score(run_id, prompt, model, reasoning_mode, company, max_tokens, provider, bypass):
            ticker = company["ticker"]
            calls.append((ticker, bypass))
            if ticker == "AAA" and len(calls) == 1:
                return company, None, None, "temporary failure"
            if ticker == "BBB":
                self.assertEqual(server.paginated_run(run_id, view="failed")["results"], [])
                self.assertIn("AAA", [r["ticker"] for r in server.paginated_run(run_id, view="queued")["results"]])
                self.assertEqual([r["ticker"] for r in server.paginated_run(run_id, view="running")["results"]], ["BBB"])
            return company, 70, "70", None
        with mock.patch.object(server, "scoring_concurrency", return_value=1), mock.patch.object(server, "score_company_request", side_effect=score):
            server.score_run_worker(run_id)
        self.assertEqual(calls, [("AAA", False), ("BBB", False), ("CCC", False), ("AAA", True)])
        run = server.get_run(run_id)
        self.assertEqual((run["status"], run["completed_count"], run["failed_count"], run["queue_count"]), ("completed", 3, 0, 0))

    def test_queued_tab_lists_unfinished_stocks_and_clears_on_completion(self):
        run_id = self.create_run(company_count=3)
        with self.connect() as connection:
            server.save_result(connection, run_id, server.scoring_companies(1)[0], 70, "70", None)
        page = server.paginated_run(run_id, view="queued", page_size=1)
        self.assertEqual(page["result_page"]["counts"]["queued"], 2)
        self.assertEqual(page["result_page"]["total_pages"], 2)
        self.assertEqual(page["results"][0]["ticker"], "BBB")
        with self.connect() as connection:
            connection.execute("UPDATE scoring_runs SET status = 'completed' WHERE id = ?", (run_id,))
        self.assertEqual(server.paginated_run(run_id, view="queued")["results"], [])

    def test_queued_tab_includes_only_selected_failed_redrive(self):
        run_id = self.create_run(company_count=3)
        with self.connect() as connection:
            for company in server.scoring_companies(3):
                server.save_result(connection, run_id, company, None, None, "timeout")
            connection.execute("UPDATE scoring_runs SET status = 'completed' WHERE id = ?", (run_id,))
        with mock.patch.object(server, "start_scoring_worker_process"):
            server.redrive_failed_scoring_run(run_id, ["BBB"])
        self.assertEqual([r["ticker"] for r in server.paginated_run(run_id, view="queued")["results"]], ["BBB"])
        failed = server.paginated_run(run_id, view="failed")
        self.assertEqual([r["ticker"] for r in failed["results"]], ["AAA", "CCC"])
        self.assertEqual(failed["result_page"]["counts"], {"ranking": 0, "failed": 2, "queued": 1, "running": 0})
        server.save_scoring_result(run_id, server.scoring_companies(3)[1], 70, "70", None)
        self.assertEqual(server.paginated_run(run_id, view="queued")["results"], [])

    def test_failed_redrive_returns_from_queue_to_failed(self):
        run_id = self.create_run(company_count=1)
        company = server.scoring_companies(1)[0]
        with self.connect() as connection:
            server.save_result(connection, run_id, company, None, None, "old error")
            connection.execute("UPDATE scoring_runs SET status = 'completed' WHERE id = ?", (run_id,))
        with mock.patch.object(server, "start_scoring_worker_process"):
            server.redrive_failed_scoring_run(run_id)
        self.assertEqual(server.paginated_run(run_id, view="failed")["results"], [])
        server.save_scoring_result(run_id, company, None, None, "new error")
        page = server.paginated_run(run_id, view="failed")
        self.assertEqual(page["result_page"]["counts"], {"ranking": 0, "failed": 1, "queued": 0, "running": 0})
        self.assertEqual(page["results"][0]["error"], "new error")

    def test_response_cache_setting_persists_and_controls_worker(self):
        for enabled in (True, False):
            with self.subTest(enabled=enabled), mock.patch.object(server, "start_scoring_worker_process"):
                run_id = server.create_scoring_run("Cache setting", "Score COMPANY", MODEL, company_count=1, response_cache_enabled=enabled)
                self.assertEqual(server.get_run(run_id)["response_cache_enabled"], enabled)
                with mock.patch.object(server, "call_openrouter", return_value="Score: 70") as call:
                    server.score_run_worker(run_id)
                self.assertEqual(call.call_args.kwargs.get("bypass_cache", False), not enabled)
                server.update_scoring_run(run_id, response_cache_enabled=not enabled)
                self.assertEqual(server.get_run(run_id)["response_cache_enabled"], not enabled)
                server.update_scoring_run(run_id, name="Renamed")
                self.assertEqual(server.get_run(run_id)["response_cache_enabled"], not enabled)

    def test_response_cache_defaults_on_and_rejects_invalid_values(self):
        run_id = self.create_run(company_count=1)
        self.assertTrue(server.get_run(run_id)["response_cache_enabled"])
        for value in ("false", 0, 1):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "Response cache"):
                server.update_scoring_run(run_id, response_cache_enabled=value)

    def test_run_name_and_prompt_can_be_edited_together(self):
        run_id = self.create_run(company_count=1)

        updated = server.update_scoring_run(
            run_id,
            name="Updated ranking",
            prompt="Updated score for COMPANY",
            max_tokens=2400,
        )

        self.assertEqual(updated["name"], "Updated ranking")
        self.assertEqual(updated["prompt"], "Updated score for COMPANY")
        self.assertEqual(updated["max_tokens"], 2400)

    def test_run_can_be_starred_and_unstarred(self):
        run_id = self.create_run(company_count=1)

        starred = server.update_scoring_run(run_id, starred=True)
        self.assertEqual(starred["starred"], 1)
        listed = next(run for run in server.list_runs() if run["id"] == run_id)
        self.assertEqual(listed["starred"], 1)

        unstarred = server.update_scoring_run(run_id, starred=False)
        self.assertEqual(unstarred["starred"], 0)

        with self.assertRaisesRegex(ValueError, "true or false"):
            server.update_scoring_run(run_id, starred="yes")

    def test_custom_stock_list_run_uses_saved_members_in_order(self):
        stock_list = server.save_stock_list("Focused", ["CCC", "AAA"])
        server.start_scoring_worker_process = lambda run_id, start_index=0: 12345
        run_id = server.create_scoring_run(
            "Custom Run",
            "Score COMPANY",
            MODEL,
            reasoning_mode="none",
            stock_list_id=stock_list["id"],
            max_tokens=777,
        )

        run = server.get_run(run_id)
        self.assertEqual(run["stock_list_name"], "Focused")
        self.assertEqual(run["company_count"], 2)
        self.assertEqual(run["company_tickers"], ["CCC", "AAA"])
        self.assertEqual(run["max_tokens"], 777)

        calls = []

        def fake_call_openrouter(prompt, company, model, reasoning_mode=None, run_id=None, max_tokens=None):
            calls.append((company["ticker"], max_tokens))
            return "50"

        server.call_openrouter = fake_call_openrouter
        server.scoring_concurrency = lambda: 1
        server.score_run_worker(run_id)

        self.assertEqual(calls, [("CCC", 777), ("AAA", 777)])

    def test_low_cost_mode_is_saved_and_used_by_the_worker(self):
        server.start_scoring_worker_process = lambda run_id, start_index=0: 12345
        run_id = server.create_scoring_run(
            "Low Cost Run",
            "Score COMPANY",
            MODEL,
            company_count=1,
            reasoning_mode="none",
            low_cost_mode=True,
        )
        selected = {
            "provider_name": "Selected Provider",
            "tag": "selected-provider/fp8",
            "prompt_price": 0.1,
            "completion_price": 0.2,
        }
        calls = []

        def fake_call_openrouter(
            prompt,
            company,
            model,
            reasoning_mode=None,
            run_id=None,
            max_tokens=None,
            low_cost_provider=None,
        ):
            calls.append(low_cost_provider)
            return "50"

        server.call_openrouter = fake_call_openrouter
        server.scoring_concurrency = lambda: 1
        with mock.patch.object(server, "lowest_cost_provider", return_value=selected):
            server.score_run_worker(run_id)

        self.assertTrue(server.get_run(run_id)["low_cost_mode"])
        self.assertEqual(calls, [selected])

    def test_custom_stock_list_run_can_limit_members(self):
        stock_list = server.save_stock_list("Focused", ["CCC", "AAA", "BBB"])
        server.start_scoring_worker_process = lambda run_id, start_index=0: 12345
        run_id = server.create_scoring_run(
            "Partial Custom Run",
            "Score COMPANY",
            MODEL,
            company_count=2,
            reasoning_mode="none",
            stock_list_id=stock_list["id"],
        )

        run = server.get_run(run_id)
        self.assertEqual(run["company_count"], 2)
        self.assertEqual(run["company_tickers"], ["CCC", "AAA"])

    def test_custom_stock_list_run_can_extend_to_remaining_members(self):
        stock_list = server.save_stock_list("Focused", ["CCC", "AAA", "BBB"])
        server.start_scoring_worker_process = lambda run_id, start_index=0: 12345
        run_id = server.create_scoring_run(
            "Partial Custom Run",
            "Score COMPANY",
            MODEL,
            company_count=2,
            reasoning_mode="none",
            stock_list_id=stock_list["id"],
        )
        with self.connect() as connection:
            connection.execute("UPDATE scoring_runs SET status = 'completed' WHERE id = ?", (run_id,))
            connection.commit()

        server.save_stock_list("Focused", ["BBB", "AAA", "CCC"], stock_list["id"])
        before = server.get_run(run_id)
        extended = server.extend_scoring_run(run_id, 3)

        self.assertEqual(before["extension_limit"], 3)
        self.assertEqual(extended["company_count"], 3)
        self.assertEqual(extended["company_tickers"], ["CCC", "AAA", "BBB"])

    def test_extending_skips_foreign_listings_labeled_us(self):
        with self.connect() as connection:
            fetched_at = connection.execute("SELECT MAX(fetched_at) FROM companies").fetchone()[0]
            connection.execute(
                """INSERT INTO companies VALUES ('OZON.ME', 3, 'Ozon', '$ 9.52 B', 9520000000,
                   '$42', '0.0%', 'USA', '', 'test', ?, ?)""",
                (fetched_at, fetched_at),
            )
            connection.execute("UPDATE companies SET rank = 4 WHERE ticker = 'CCC'")
            connection.commit()
        server.start_scoring_worker_process = lambda run_id, start_index=0: 12345
        run_id = server.create_scoring_run(
            "Extend Past Ozon", "Score COMPANY", MODEL, company_count=2, reasoning_mode="none"
        )
        with self.connect() as connection:
            connection.execute("UPDATE scoring_runs SET status = 'completed' WHERE id = ?", (run_id,))
            connection.commit()

        before = server.get_run(run_id)
        extended = server.extend_scoring_run(run_id, 3)

        self.assertEqual(before["extension_limit"], 3)
        self.assertEqual(extended["company_tickers"], ["AAA", "BBB", "CCC"])

    def test_run_universe_can_change_to_a_superset(self):
        original = server.save_stock_list("Original", ["CCC", "AAA"])
        superset = server.save_stock_list("Expanded", ["BBB", "CCC", "AAA"])
        server.start_scoring_worker_process = lambda run_id, start_index=0: 12345
        run_id = server.create_scoring_run(
            "Expandable Run",
            "Score COMPANY",
            MODEL,
            reasoning_mode="none",
            stock_list_id=original["id"],
        )

        updated = server.update_scoring_run(run_id, stock_list_id=superset["id"])

        self.assertEqual(updated["stock_list_id"], superset["id"])
        self.assertEqual(updated["stock_list_name"], "Expanded")
        self.assertEqual(updated["company_tickers"], ["CCC", "AAA"])
        self.assertEqual(updated["company_count"], 2)
        self.assertEqual(updated["extension_limit"], 3)

    def test_run_universe_rejects_a_non_superset(self):
        original = server.save_stock_list("Original", ["CCC", "AAA"])
        missing_current_stock = server.save_stock_list("Missing One", ["CCC", "BBB"])
        server.start_scoring_worker_process = lambda run_id, start_index=0: 12345
        run_id = server.create_scoring_run(
            "Protected Run",
            "Score COMPANY",
            MODEL,
            reasoning_mode="none",
            stock_list_id=original["id"],
        )

        with self.assertRaisesRegex(ValueError, "must include every stock already in this run"):
            server.update_scoring_run(run_id, stock_list_id=missing_current_stock["id"])

        unchanged = server.get_run(run_id)
        self.assertEqual(unchanged["stock_list_id"], original["id"])
        self.assertEqual(unchanged["company_tickers"], ["CCC", "AAA"])

    def test_run_universe_can_change_back_to_top_companies(self):
        original = server.save_stock_list("Original", ["CCC", "AAA"])
        server.start_scoring_worker_process = lambda run_id, start_index=0: 12345
        run_id = server.create_scoring_run(
            "Top Universe Run",
            "Score COMPANY",
            MODEL,
            reasoning_mode="none",
            stock_list_id=original["id"],
        )

        updated = server.update_scoring_run(run_id, stock_list_id=None)

        self.assertIsNone(updated["stock_list_id"])
        self.assertIsNone(updated["stock_list_name"])
        self.assertEqual(updated["company_tickers"], ["CCC", "AAA"])
        self.assertEqual(updated["extension_limit"], 3)

    def test_run_universe_options_mark_only_supersets_eligible(self):
        original = server.save_stock_list("Original", ["CCC", "AAA"])
        superset = server.save_stock_list("Expanded", ["BBB", "CCC", "AAA"])
        subset = server.save_stock_list("Too Small", ["CCC"])
        server.start_scoring_worker_process = lambda run_id, start_index=0: 12345
        run_id = server.create_scoring_run(
            "Options Run",
            "Score COMPANY",
            MODEL,
            reasoning_mode="none",
            stock_list_id=original["id"],
        )

        options = server.run_universe_options(run_id)
        by_id = {item["stock_list_id"]: item for item in options}

        self.assertTrue(by_id[None]["eligible"])
        self.assertTrue(by_id[original["id"]]["current"])
        self.assertTrue(by_id[superset["id"]]["eligible"])
        self.assertFalse(by_id[subset["id"]]["eligible"])
        self.assertEqual(by_id[subset["id"]]["missing_count"], 1)

    def test_score_worker_fills_only_incomplete_companies(self):
        run_id = self.create_run(company_count=3)
        with self.connect() as connection:
            server.save_result(
                connection,
                run_id,
                server.scoring_companies(1)[0],
                88,
                "88",
                None,
            )
            server.update_run_counts(connection, run_id)
            connection.commit()

        calls = []

        def fake_call_openrouter(prompt, company, model, reasoning_mode=None, run_id=None, max_tokens=None):
            calls.append((company["ticker"], prompt))
            return {"BBB": "42", "CCC": "55"}[company["ticker"]]

        server.call_openrouter = fake_call_openrouter
        server.scoring_concurrency = lambda: 1
        server.score_run_worker(run_id)

        with self.connect() as connection:
            run = connection.execute("SELECT status, completed_count, failed_count FROM scoring_runs WHERE id = ?", (run_id,)).fetchone()
            results = connection.execute(
                "SELECT ticker, score FROM scoring_results WHERE run_id = ? ORDER BY ticker",
                (run_id,),
            ).fetchall()

        self.assertEqual([ticker for ticker, _prompt in calls], ["BBB", "CCC"])
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["completed_count"], 3)
        self.assertEqual(run["failed_count"], 0)
        self.assertEqual([(row["ticker"], row["score"]) for row in results], [("AAA", 88), ("BBB", 42), ("CCC", 55)])

    def test_redrive_failed_run_targets_only_failed_tickers(self):
        run_id = self.create_run(company_count=3)
        companies = server.scoring_companies(3)
        with self.connect() as connection:
            server.save_result(connection, run_id, companies[0], 88, "88", None)
            server.save_result(connection, run_id, companies[1], None, None, "Provider timeout")
            server.update_run_counts(connection, run_id)
            connection.execute(
                "UPDATE scoring_runs SET status = ? WHERE id = ?",
                ("completed", run_id),
            )
            connection.commit()

        worker_calls = []

        def fake_start_worker(run_id, start_index=0, target_tickers=None):
            worker_calls.append((run_id, start_index, target_tickers))
            return 12345

        server.start_scoring_worker_process = fake_start_worker
        run = server.redrive_failed_scoring_run(run_id)

        self.assertEqual(worker_calls, [(run_id, 0, ["BBB"])])
        self.assertEqual(run["status"], "queued")
        self.assertEqual(run["failed_count"], 1)
        self.assertEqual(run["queue_count"], 1)

        with mock.patch.object(server, "call_openrouter", return_value="Score: 72") as call:
            server.score_run_worker(run_id, target_tickers=worker_calls[0][2])
        self.assertEqual(call.call_count, 1)
        self.assertTrue(call.call_args.kwargs["bypass_cache"])
        self.assertEqual(call.call_args.args[1]["ticker"], "BBB")

    def test_redrive_single_failed_stock_targets_only_requested_ticker(self):
        run_id = self.create_run(company_count=3)
        companies = server.scoring_companies(3)
        with self.connect() as connection:
            server.save_result(connection, run_id, companies[0], 88, "88", None)
            server.save_result(connection, run_id, companies[1], None, None, "Provider timeout")
            server.save_result(connection, run_id, companies[2], None, None, "Token limit")
            server.update_run_counts(connection, run_id)
            connection.execute(
                "UPDATE scoring_runs SET status = ? WHERE id = ?",
                ("completed", run_id),
            )
            connection.commit()

        worker_calls = []

        def fake_start_worker(run_id, start_index=0, target_tickers=None):
            worker_calls.append((run_id, start_index, target_tickers))
            return 12345

        server.start_scoring_worker_process = fake_start_worker
        run = server.redrive_failed_scoring_run(run_id, ["CCC"])

        self.assertEqual(worker_calls, [(run_id, 0, ["CCC"])])
        self.assertEqual(run["status"], "queued")
        self.assertEqual(run["queue_count"], 1)

        with mock.patch.object(server, "call_openrouter", return_value="Score: 72") as call:
            server.score_run_worker(run_id, target_tickers=worker_calls[0][2])
        self.assertEqual(call.call_count, 1)
        self.assertTrue(call.call_args.kwargs["bypass_cache"])
        self.assertEqual(call.call_args.args[1]["ticker"], "CCC")

    def test_worker_queue_count_includes_active_and_waiting_stocks(self):
        run_id = self.create_run(company_count=3)
        observed_queue_counts = []

        def fake_call_openrouter(prompt, company, model, reasoning_mode=None, run_id=None, max_tokens=None):
            with self.connect() as connection:
                row = connection.execute(
                    "SELECT queue_count FROM scoring_runs WHERE id = ?",
                    (run_id,),
                ).fetchone()
            observed_queue_counts.append(row["queue_count"])
            return "50"

        server.call_openrouter = fake_call_openrouter
        server.scoring_concurrency = lambda: 1
        server.score_run_worker(run_id)

        with self.connect() as connection:
            run = connection.execute(
                "SELECT status, queue_count FROM scoring_runs WHERE id = ?",
                (run_id,),
            ).fetchone()

        self.assertEqual(observed_queue_counts, [3, 2, 1])
        self.assertEqual((run["status"], run["queue_count"]), ("completed", 0))

    def test_redrive_single_stock_rejects_successful_ticker(self):
        run_id = self.create_run(company_count=2)
        companies = server.scoring_companies(2)
        with self.connect() as connection:
            server.save_result(connection, run_id, companies[0], 88, "88", None)
            server.save_result(connection, run_id, companies[1], None, None, "Provider timeout")
            server.update_run_counts(connection, run_id)
            connection.execute(
                "UPDATE scoring_runs SET status = ? WHERE id = ?",
                ("completed", run_id),
            )
            connection.commit()

        with self.assertRaisesRegex(ValueError, "Only currently failed stocks"):
            server.redrive_failed_scoring_run(run_id, ["AAA"])

    def test_get_run_includes_company_logos(self):
        run_id = self.create_run(company_count=1)
        with self.connect() as connection:
            server.save_result(connection, run_id, server.scoring_companies(1)[0], 90, "90", None)
            server.update_run_counts(connection, run_id)
            connection.commit()

        run = server.get_run(run_id)
        self.assertEqual(run["results"][0]["logo"], "https://logos/aaa.png")

    def test_company_us_filter_combines_with_search_and_pagination(self):
        with self.connect() as connection:
            connection.execute("UPDATE companies SET country = CASE ticker WHEN 'AAA' THEN 'USA' WHEN 'BBB' THEN 'Canada' ELSE 'United States' END")
            connection.commit()
        filtered = server.paginated_companies(country="US", page=2, page_size=1)
        self.assertEqual(filtered["pagination"]["total"], 2)
        self.assertEqual(filtered["pagination"]["universe_total"], 3)
        self.assertEqual([row["ticker"] for row in filtered["companies"]], ["CCC"])
        self.assertEqual(server.paginated_companies(country="US", query="BBB")["companies"], [])
        self.assertEqual(server.paginated_companies()["pagination"]["total"], 3)

    def test_companies_are_paginated_and_searched_on_the_server(self):
        first_page = server.paginated_companies(page=1, page_size=2)
        second_page = server.paginated_companies(page=2, page_size=2)
        searched = server.paginated_companies(query="Gamma")

        self.assertEqual(first_page["pagination"]["total"], 3)
        self.assertEqual([company["ticker"] for company in first_page["companies"]], ["AAA", "BBB"])
        self.assertEqual([company["ticker"] for company in second_page["companies"]], ["CCC"])
        self.assertEqual([company["ticker"] for company in searched["companies"]], ["CCC"])

    def test_run_page_omits_responses_and_keeps_global_ranks(self):
        run_id = self.create_run(company_count=3)
        companies = server.scoring_companies(3)
        with self.connect() as connection:
            for index, company in enumerate(companies):
                server.save_result(connection, run_id, company, 90 - index, f"Long response {index}", None)
            server.update_run_counts(connection, run_id)
            connection.commit()

        second_page = server.paginated_run(run_id, page=2, page_size=2)

        self.assertEqual(second_page["result_page"]["total"], 3)
        self.assertEqual(second_page["result_page"]["offset"], 2)
        self.assertEqual(second_page["results"][0]["scoreRank"], 3)
        self.assertNotIn("raw_response", second_page["results"][0])
        self.assertEqual(second_page["score_stats"]["median"], 89)
        self.assertEqual(second_page["score_stats"]["size_score_sample_size"], 3)
        self.assertGreater(second_page["score_stats"]["size_score_correlation"], 0.98)

    def test_run_refresh_follows_the_stock_being_read(self):
        run_id = self.create_run(company_count=3)
        companies = server.scoring_companies(3)
        with self.connect() as connection:
            for index, company in enumerate(companies):
                server.save_result(connection, run_id, company, 90 - index, "Response", None)
            server.update_run_counts(connection, run_id)
            connection.commit()

        last = companies[2]["ticker"]
        followed = server.paginated_run(run_id, page=1, page_size=2, near=last)
        self.assertEqual(followed["result_page"]["page"], 2)
        self.assertEqual([row["ticker"] for row in followed["results"]], [last])
        # A stock that is no longer in the list leaves the page alone.
        self.assertEqual(server.paginated_run(run_id, page=1, page_size=2, near="GONE")["result_page"]["page"], 1)

    def test_size_score_correlation_uses_log_market_cap(self):
        correlation, sample_size = server.size_score_correlation(
            [
                {"score": 30, "market_cap_value": 1_000},
                {"score": 20, "market_cap_value": 100},
                {"score": 10, "market_cap_value": 10},
                {"score": None, "market_cap_value": 1},
            ]
        )

        self.assertEqual(sample_size, 3)
        self.assertAlmostEqual(correlation, 1.0)


class StockListTests(ServerTestCase):
    def test_stock_list_can_be_created_and_updated(self):
        stock_list = server.save_stock_list("Semis", ["AAA", "CCC"])
        self.assertEqual(stock_list["name"], "Semis")
        self.assertEqual([company["ticker"] for company in stock_list["companies"]], ["AAA", "CCC"])

        updated = server.save_stock_list("Semis Plus", ["BBB", "AAA"], stock_list["id"])
        self.assertEqual(updated["name"], "Semis Plus")
        self.assertEqual([company["ticker"] for company in updated["companies"]], ["BBB", "AAA"])


class ManualRankingTests(ServerTestCase):
    def test_manual_ranking_scores_and_compares_percentile_ranks(self):
        stock_list = server.save_stock_list("Manual universe", ["AAA", "BBB", "CCC"])
        ranking = server.create_manual_ranking("My ranking", stock_list["id"])
        self.assertEqual(ranking["company_count"], 3)
        self.assertEqual(ranking["scored_count"], 0)

        for ticker, score in (("AAA", 90), ("BBB", 50), ("CCC", 10)):
            ranking = server.update_manual_ranking_score(ranking["id"], ticker, score)

        self.assertEqual(ranking["scored_count"], 3)
        self.assertEqual(
            [(company["ticker"], company["manual_rank"]) for company in ranking["companies"]],
            [("AAA", 1), ("BBB", 2), ("CCC", 3)],
        )

        run_id = self.create_run(company_count=3)
        with self.connect() as connection:
            for company, score in zip(server.scoring_companies(3), (100, 50, 0)):
                server.save_result(connection, run_id, company, score, str(score), None)
            server.update_run_counts(connection, run_id)
            connection.commit()

        run = server.set_run_manual_ranking(run_id, ranking["id"])
        self.assertEqual(run["manual_ranking_id"], ranking["id"])
        self.assertEqual(run["manual_comparison"]["sample_size"], 3)
        self.assertAlmostEqual(run["manual_comparison"]["correlation"], 1.0)

    def test_manual_ranking_rejects_unknown_stock(self):
        stock_list = server.save_stock_list("Manual universe", ["AAA"])
        ranking = server.create_manual_ranking("My ranking", stock_list["id"])
        with self.assertRaisesRegex(ValueError, "not part"):
            server.update_manual_ranking_score(ranking["id"], "BBB", 50)


class PortfolioTests(ServerTestCase):
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(server, "fetch_ibkr_prices", return_value={
            "prices": {"AAPL": "150.25", "BRK-B": "400.00", "GOOG": "341.76"}
        })
        self.fresh_prices = patch.start()
        self.addCleanup(patch.stop)

    def test_export_rejects_changed_price_and_fetch_failure(self):
        payload = {"orders": [{"symbol": "AAPL", "quantity": 1, "limitPrice": "150.24"}]}
        with mock.patch.object(server, "IBKR_EXPORT_DIR", self.root / "exports"):
            with self.assertRaisesRegex(ValueError, "Prices changed"):
                server.export_ibkr_basket(payload)
            self.fresh_prices.side_effect = OSError("offline")
            with self.assertRaises(OSError):
                server.export_ibkr_basket(payload)
            self.assertFalse((self.root / "exports").exists())

    def test_ibkr_export_matches_basket_format_and_replaces_previous_file(self):
        destination = self.root / "Jts"
        payload = {"name": "../../My portfolio", "orders": [
            {"symbol": "AAPL", "quantity": 2, "limitPrice": "150.25"},
            {"symbol": "BRK B", "quantity": 1, "limitPrice": "400.00"},
        ]}
        with mock.patch.object(server, "IBKR_EXPORT_DIR", destination):
            first = server.export_ibkr_basket(payload)
            second = server.export_ibkr_basket(payload)
        self.assertEqual(first["path"], second["path"])
        self.assertEqual(first["filename"], "ibkr_basket.csv")
        self.assertEqual(Path(first["path"]).parent, destination)
        with open(first["path"], newline="") as handle:
            rows = list(csv.DictReader(handle))
        self.assertEqual(rows[0], dict(Action="BUY", Quantity="2", Symbol="AAPL", SecType="STK", Exchange="SMART", Currency="USD", TimeInForce="DAY", OrderType="LMT", LmtPrice="157.77", GoodAfterTime=first["goodAfter"], OutsideRth="FALSE"))
        self.assertEqual(rows[1]["Symbol"], "BRK B")
        self.assertEqual(rows[1]["LmtPrice"], "420.00")
        self.assertEqual(first["estimatedValue"], "735.54")
        self.assertEqual(first["orderCount"], 2)

    def test_export_also_writes_risk_navigator_buy_amounts(self):
        destination = self.root / "Jts"
        payload = {"orders": [
            {"symbol": "AAPL", "quantity": 0.5, "limitPrice": "150.25"},
            {"symbol": "BRK B", "quantity": 1, "limitPrice": "400.00"},
        ]}
        with mock.patch.object(server, "IBKR_EXPORT_DIR", destination):
            result = server.export_ibkr_basket(payload)
            with open(result["riskNavigatorPath"], newline="") as handle:
                rows = list(csv.DictReader(handle))
        self.assertEqual(Path(result["riskNavigatorPath"]).name, "ibkr_risk_navigator.csv")
        self.assertEqual(rows[0], dict(Action="BUY", Quantity="0.5", Symbol="AAPL", SecType="STK", Exchange="SMART", Currency="USD"))
        self.assertEqual(rows[1]["Symbol"], "BRK B")
        self.assertTrue((destination / "ibkr_basket.csv").exists())

    def test_ibkr_export_blocks_stale_schedule_before_replacing_file(self):
        destination = self.root / "scheduled"
        destination.mkdir()
        path = destination / "ibkr_basket.csv"
        path.write_text("previous basket")
        payload = {"scheduledAt": "2000-01-01T10:30:00-05:00", "orders": [{"symbol": "AAPL", "quantity": 1, "limitPrice": "150.25"}]}
        with mock.patch.object(server, "IBKR_EXPORT_DIR", destination):
            with self.assertRaisesRegex(ValueError, "trading date changed"):
                server.export_ibkr_basket(payload)
        self.assertEqual(path.read_text(), "previous basket")

    def test_ibkr_export_translates_berkshire_aliases(self):
        with mock.patch.object(server, "IBKR_EXPORT_DIR", self.root / "aliases"):
            for symbol in ("BRK-B", "BRK.B", "BRK B"):
                result = server.export_ibkr_basket({"orders": [{"symbol": symbol, "quantity": 1, "limitPrice": "400.00"}]})
                with open(result["path"], newline="") as handle:
                    self.assertEqual(list(csv.DictReader(handle))[0]["Symbol"], "BRK B")
                self.fresh_prices.assert_called_with(["BRK-B"])

    def test_ibkr_export_normalizes_all_hyphens_and_detects_duplicates(self):
        self.fresh_prices.return_value = {"prices": {"BF-B": "40.00", "HEI-A": "200.00", "AAA-B-C": "10.00"}}
        with mock.patch.object(server, "IBKR_EXPORT_DIR", self.root / "symbols"):
            for source, price in self.fresh_prices.return_value["prices"].items():
                result = server.export_ibkr_basket({"orders": [{"symbol": source, "sourceSymbol": source, "quantity": 1, "limitPrice": price}]})
                with open(result["path"], newline="") as handle:
                    self.assertEqual(list(csv.DictReader(handle))[0]["Symbol"], source.replace("-", " "))
                self.fresh_prices.assert_called_with([source])
            with self.assertRaisesRegex(ValueError, "Duplicate stock symbol"):
                server.export_ibkr_basket({"orders": [
                    {"symbol": symbol, "quantity": 1, "limitPrice": "40.00"}
                    for symbol in ("BF-B", "BF B")
                ]})

    def test_ibkr_export_cleans_legacy_baskets_and_preserves_last_on_failure(self):
        destination = self.root / "Jts"
        destination.mkdir()
        for name in ("ibkr_basket_example.csv", "ibkr_test_20260920_195016_e08306b3.csv", "unrelated.csv"):
            (destination / name).write_text("old")
        payload = {"orders": [{"symbol": "AAPL", "quantity": 1, "limitPrice": "150.25"}]}
        with mock.patch.object(server, "IBKR_EXPORT_DIR", destination):
            server.export_ibkr_basket(payload)
            self.assertEqual(sorted(path.name for path in destination.iterdir()), ["ibkr_basket.csv", "ibkr_risk_navigator.csv", "unrelated.csv"])
            original = (destination / "ibkr_basket.csv").read_text()
            payload["orders"][0]["quantity"] = 2
            with mock.patch.object(Path, "replace", side_effect=OSError("write failed")):
                with self.assertRaises(OSError):
                    server.export_ibkr_basket(payload)
            self.assertEqual((destination / "ibkr_basket.csv").read_text(), original)
            self.assertFalse(list(destination.glob("*.tmp")))
            server.export_ibkr_basket(payload)
            self.assertNotEqual((destination / "ibkr_basket.csv").read_text(), original)

    def test_ibkr_export_preserves_fractional_quantity(self):
        with mock.patch.object(server, "IBKR_EXPORT_DIR", self.root / "fractional"):
            result = server.export_ibkr_basket({"orders": [
                {"symbol": "GOOG", "quantity": 0.064, "limitPrice": "341.76"}
            ]})
            files = list((self.root / "fractional").glob("ibkr_basket.csv"))
            self.assertEqual(len(files), 1)
            self.assertIn("BUY,0.064,GOOG", files[0].read_text())

    def test_ibkr_invalid_orders_never_create_a_file(self):
        destination = self.root / "Jts"
        valid = {"symbol": "AAPL", "quantity": 1, "limitPrice": "10.25"}
        invalid_orders = [
            [], [valid, valid], [None],
            *[[{**valid, "quantity": value}] for value in (0, -1, 0.00001, 1.23456, "NaN", "Infinity", True)],
            *[[{**valid, "limitPrice": value}] for value in (0, -1, "NaN", "Infinity", "1.001", "")],
            *[[{**valid, "symbol": value}] for value in ("=BAD", "AAPL\nBUY", "AAPL,MSFT", "")],
        ]
        with mock.patch.object(server, "IBKR_EXPORT_DIR", destination):
            for orders in invalid_orders:
                with self.subTest(orders=orders), self.assertRaises(ValueError):
                    server.export_ibkr_basket({"orders": orders})
        self.assertFalse(destination.exists())

    def test_portfolio_exposes_saved_prices_and_country_for_order_review(self):
        portfolio = server.calculate_portfolio(self.scored_run(), "Export", 3, 0, 1)
        self.assertEqual(portfolio["holdings"][0]["price"], "$300")
        self.assertEqual(portfolio["holdings"][2]["country"], "UK")

    def scored_run(self):
        run_id = self.create_run(company_count=3)
        scores = {"AAA": 90, "BBB": 50, "CCC": 10}
        with self.connect() as connection:
            for company in server.scoring_companies(3):
                server.save_result(
                    connection,
                    run_id,
                    company,
                    scores[company["ticker"]],
                    str(scores[company["ticker"]]),
                    None,
                )
            server.update_run_counts(connection, run_id)
            connection.commit()
        return run_id

    def test_market_cap_points_list_each_scored_stock_with_percentile_and_cap(self):
        run_id = self.scored_run()
        with self.connect() as connection:
            connection.execute("INSERT INTO company_sectors VALUES ('AAA', 'Technology', 'Semiconductors', 1)")
        points = {point["ticker"]: point for point in server.run_market_cap_points(run_id)["points"]}

        self.assertEqual(set(points), {"AAA", "BBB", "CCC"})
        self.assertEqual(points["AAA"]["score"], 90)
        self.assertEqual(points["AAA"]["percentile"], 100)
        self.assertEqual(points["CCC"]["percentile"], 0)
        self.assertEqual((points["AAA"]["sector"], points["AAA"]["industry"]), ("Technology", "Semiconductors"))
        self.assertEqual(points["BBB"]["industry"], "")
        self.assertTrue(all(point["market_cap"] > 0 for point in points.values()))
        self.assertIsNone(server.run_market_cap_points(run_id + 999))

    def test_runs_can_be_compared_on_the_stocks_they_share(self):
        first, second = self.scored_run(), self.scored_run()
        with self.connect() as connection:
            for ticker, score in (("AAA", 60), ("BBB", 70)):
                connection.execute(
                    "UPDATE scoring_results SET score = ? WHERE run_id = ? AND ticker = ?", (score, second, ticker)
                )
            connection.execute(
                "UPDATE scoring_results SET score = NULL, error = 'x' WHERE run_id = ? AND ticker = 'CCC'", (second,)
            )
            connection.commit()

        result = server.compare_runs(first, second)
        self.assertEqual([stock["ticker"] for stock in result["stocks"]], ["AAA", "BBB"])
        self.assertEqual((result["shared"], result["average"], result["other_average"]), (2, 70, 65))
        self.assertEqual(result["average_gap"], 25)
        self.assertAlmostEqual(result["correlation"], -1)
        self.assertAlmostEqual(result["rank_correlation"], -1)
        self.assertEqual([(s["rank"], s["other_rank"]) for s in result["stocks"]], [(1, 2), (2, 1)])

        listed = server.comparable_runs(first)["runs"]
        self.assertEqual([run["id"] for run in listed], [second])
        self.assertAlmostEqual(listed[0]["correlation"], result["correlation"])
        self.assertIsNone(server.compare_runs(first, second + 999))
        self.assertIsNone(server.comparable_runs(second + 999))

    def test_stock_info_gives_every_stock_column(self):
        run_id = self.scored_run()
        info = server.stock_info(["AAA", "CCC", "GONE"], run_id)
        self.assertEqual(info["run"]["id"], run_id)
        self.assertEqual(sorted(info["stocks"]), ["AAA", "CCC"])
        scores = {row["ticker"]: row for row in server.get_run(run_id)["results"]}
        first = info["stocks"]["AAA"]
        self.assertEqual((first["rank"], first["score"], first["scorePercentile"]), (1, scores["AAA"]["score"], 100))
        # Every key the page's shared columns read is there, bar the ones made from the ticker alone.
        links = {"search", "chart", "dashboard", "sec", "actions"}
        shown = (set(server.PORTFOLIO_TABLE_COLUMN_KEYS[9:]) | {"score", "scorePercentile", "marketCap"}) - links
        with self.connect() as connection:
            known = connection.execute("SELECT ticker FROM companies LIMIT 1").fetchone()
        if known:
            self.assertEqual(shown - set(server.stock_info([known[0]], run_id)["stocks"][known[0]]), set())
        self.assertEqual(server.stock_info(["AAA"])["run"]["id"], run_id)  # no run given: the newest full one
        for tickers, run in (("AAA", run_id), ([1], run_id), (["A"] * 1, run_id + 999), ([str(n) for n in range(5001)], run_id)):
            with self.assertRaises(ValueError):
                server.stock_info(tickers, run)

    def test_companies_sort_by_a_runs_scores_and_by_price(self):
        run_id = self.scored_run()
        with self.connect() as connection:
            for ticker, price in (("AAA", "$9.50"), ("BBB", "$1,200"), ("CCC", "")):
                connection.execute("UPDATE companies SET price = ? WHERE ticker = ?", (price, ticker))
            connection.execute("UPDATE scoring_results SET score = NULL, error = 'x' WHERE run_id = ? AND ticker = 'AAA'", (run_id,))
            connection.commit()
        order = lambda key, direction: [c["ticker"] for c in server.paginated_companies(sort_key=key, direction=direction)["companies"]]
        self.assertEqual(order("price", "desc"), ["BBB", "AAA", "CCC"])
        self.assertEqual(order("price", "asc"), ["AAA", "BBB", "CCC"])
        self.assertEqual(order("runRank", "asc"), ["BBB", "CCC", "AAA"])
        self.assertEqual(order("runScore", "asc"), ["CCC", "BBB", "AAA"])

    def test_equal_scores_share_their_average_rank(self):
        self.assertEqual(server.average_ranks([50, 90, 50, 10]), [2.5, 1, 2.5, 4])

    def test_portfolio_applies_percentile_multiplier_and_normalizes_weights(self):
        portfolio = server.calculate_portfolio(
            self.scored_run(), "Test Portfolio", 3, 50, 4
        )

        self.assertEqual([holding["ticker"] for holding in portfolio["holdings"]], ["AAA", "BBB"])
        self.assertEqual(portfolio["holdings"][0]["score_percentile"], 100)
        self.assertEqual(portfolio["holdings"][0]["score_multiplier"], 4)
        self.assertEqual(portfolio["holdings"][1]["score_percentile"], 50)
        self.assertEqual(portfolio["holdings"][1]["score_multiplier"], 1)
        self.assertAlmostEqual(portfolio["holdings"][0]["portfolio_weight"], 85.7142857)
        self.assertAlmostEqual(portfolio["holdings"][1]["portfolio_weight"], 14.2857143)
        self.assertAlmostEqual(portfolio["holdings"][0]["market_cap_weight"], 60)
        self.assertAlmostEqual(portfolio["holdings"][1]["market_cap_weight"], 40)
        self.assertAlmostEqual(portfolio["holdings"][0]["weight_uplift"], 1.4285714)
        self.assertAlmostEqual(portfolio["holdings"][1]["weight_uplift"], 0.3571429)
        self.assertAlmostEqual(
            sum(holding["portfolio_weight"] for holding in portfolio["holdings"]),
            100,
        )
        self.assertEqual(portfolio["name"], "Test Portfolio")
        self.assertEqual(portfolio["holding_count"], 2)
        with self.connect() as connection:
            portfolio_tables = connection.execute(
                """
                SELECT name FROM sqlite_master
                WHERE type = 'table' AND name IN ('portfolios', 'portfolio_holdings')
                """
            ).fetchall()
        self.assertEqual(portfolio_tables, [])

    def test_market_cap_limit_is_applied_before_score_percentiles(self):
        portfolio = server.calculate_portfolio(
            self.scored_run(), "Top Two", 2, 50, 4
        )

        self.assertEqual([holding["ticker"] for holding in portfolio["holdings"]], ["AAA"])
        self.assertEqual(portfolio["holdings"][0]["score_percentile"], 100)
        self.assertEqual(portfolio["market_cap_limit"], 2)

    def test_portfolio_can_start_from_equal_weights(self):
        portfolio = server.calculate_portfolio(
            self.scored_run(), "Equal Weight", 3, 50, 4, "equal"
        )

        self.assertEqual(portfolio["base_weighting"], "equal")
        self.assertEqual([holding["ticker"] for holding in portfolio["holdings"]], ["AAA", "BBB"])
        self.assertAlmostEqual(portfolio["holdings"][0]["base_weight"], 50)
        self.assertAlmostEqual(portfolio["holdings"][1]["base_weight"], 50)
        self.assertAlmostEqual(portfolio["holdings"][0]["portfolio_weight"], 80)
        self.assertAlmostEqual(portfolio["holdings"][1]["portfolio_weight"], 20)
        self.assertAlmostEqual(portfolio["holdings"][0]["weight_uplift"], 1.6)
        self.assertAlmostEqual(portfolio["holdings"][1]["weight_uplift"], 0.4)

    def test_portfolio_can_start_from_square_root_of_market_cap(self):
        portfolio = server.calculate_portfolio(
            self.scored_run(), "Square Root", 3, 50, 4, "sqrt_market_cap"
        )

        # Market caps are 60:40, so the bases are sqrt(60):sqrt(40), then 4x and 1x.
        self.assertEqual(portfolio["base_weighting"], "sqrt_market_cap")
        self.assertEqual([holding["ticker"] for holding in portfolio["holdings"]], ["AAA", "BBB"])
        self.assertAlmostEqual(portfolio["holdings"][0]["base_weight"], 55.0510257)
        self.assertAlmostEqual(portfolio["holdings"][1]["base_weight"], 44.9489743)
        self.assertAlmostEqual(portfolio["holdings"][0]["portfolio_weight"], 83.0479153)
        self.assertAlmostEqual(portfolio["holdings"][1]["portfolio_weight"], 16.9520847)

    def test_portfolio_rejects_unknown_starting_weights(self):
        with self.assertRaisesRegex(ValueError, "Starting weights"):
            server.calculate_portfolio(
                self.scored_run(), "Bad Weighting", 3, 50, 4, "price_weighted"
            )

    def test_portfolio_rejects_more_companies_than_successful_results(self):
        with self.assertRaisesRegex(ValueError, "no more than 3"):
            server.calculate_portfolio(self.scored_run(), "Too Large", 4, 50, 4)


class CostEstimateTests(ServerTestCase):
    def test_cost_estimate_uses_recent_request_average(self):
        entries = [
            {"request": {"model": MODEL}, "token_stats": {"cost": 0.01}},
            {"request": {"model": MODEL}, "token_stats": {"cost": 0.03}},
            {"request": {"model": "other/model"}, "token_stats": {"cost": 10}},
        ]
        server.AI_REQUEST_LOG_PATH.write_text(json.dumps(entries))

        estimate = server.cost_estimate(MODEL, 2)

        self.assertEqual(estimate["sample_size"], 2)
        self.assertAlmostEqual(estimate["average_request_cost"], 0.02)
        self.assertAlmostEqual(estimate["estimated_cost"], 0.04)


if __name__ == "__main__":
    unittest.main()


class ModelCutoffTests(unittest.TestCase):
    def test_catalog_dates_cached_and_unknown_preserved(self):
        with mock.patch.object(server, "_model_cutoffs", {}), mock.patch.object(server, "_model_cutoffs_refresh_at", 0):
            response = mock.MagicMock()
            response.__enter__.return_value.read.return_value = b'{"data":[{"id":"known","knowledge_cutoff":"2025-01-01"},{"id":"unknown","knowledge_cutoff":null}]}'
            with mock.patch.object(server.urllib.request, "urlopen", return_value=response) as fetch:
                self.assertEqual(server.openrouter_knowledge_cutoff("known"), "2025-01-01")
                self.assertIsNone(server.openrouter_knowledge_cutoff("unknown"))
                self.assertIsNone(server.openrouter_knowledge_cutoff("missing"))
                self.assertEqual(fetch.call_count, 1)

    def test_catalog_failure_does_not_break_run(self):
        with mock.patch.object(server, "_model_cutoffs", {}), mock.patch.object(server, "_model_cutoffs_refresh_at", 0), mock.patch.object(server.urllib.request, "urlopen", side_effect=OSError("offline")) as fetch:
            self.assertIsNone(server.openrouter_knowledge_cutoff("missing"))
            self.assertIsNone(server.openrouter_knowledge_cutoff("missing"))
            self.assertEqual(fetch.call_count, 1)

class FreshBasketPriceTests(unittest.TestCase):
    def test_us_pages_stop_when_requested_prices_found(self):
        rows = [{"ticker": "AAA", "country": "USA", "price": "$123.45"}]
        with mock.patch.object(server, "_fetch_html", return_value="html") as fetch, mock.patch.object(server, "_parse_companies", return_value=rows):
            self.assertEqual(server.fetch_ibkr_prices(["AAA"])["prices"], {"AAA": "123.45"})
            self.assertEqual(fetch.call_count, 1)
            self.assertIn("/usa/", fetch.call_args.args[0])

    def test_missing_or_invalid_price_never_uses_stored_price(self):
        for price in ("", "$0", "NaN"):
            with mock.patch.object(server, "_fetch_html", return_value="html"), mock.patch.object(server, "_parse_companies", return_value=[{"ticker": "AAA", "country": "USA", "price": price}]):
                with self.assertRaises(ValueError):
                    server.fetch_ibkr_prices(["AAA"])
        with mock.patch.object(server, "_fetch_html", return_value="html"), mock.patch.object(server, "_parse_companies", return_value=[{"ticker": "BBB", "country": "USA", "price": "$12"}]):
            with self.assertRaisesRegex(ValueError, "AAA"):
                server.fetch_ibkr_prices(["AAA"])


class SubagentRunTests(ServerTestCase):
    def test_subagent_run_waits_without_starting_worker_or_needing_openrouter_key(self):
        os.environ.pop("OPENROUTER_KEY", None)
        with mock.patch.object(server, "start_scoring_worker_process") as start_worker:
            run_id = server.create_scoring_run(
                "Long-term subagent run",
                "Score COMPANY from 0 to 100. End with score: xx",
                "subagents",
                company_count=2,
                reasoning_mode="high",
            )
            self.assertEqual(start_worker.call_count, 0)

        run = server.get_run(run_id)
        self.assertEqual(run["status"], "waiting")
        self.assertTrue(run["is_subagent"])
        self.assertEqual(run["queue_count"], 2)

        # Server restart / stale-run cleanup must never mark a waiting subagent run as stopped.
        server.mark_interrupted_runs()
        self.assertEqual(server.get_run(run_id)["status"], "waiting")

        # Queued view shows all waiting stocks, and /pending includes renderedPrompt.
        queued_page = server.paginated_run(run_id, view="queued")
        self.assertEqual(queued_page["result_page"]["counts"]["queued"], 2)
        pending = server.get_pending_run_companies(run_id)
        self.assertEqual(len(pending["pending"]), 2)
        first = pending["pending"][0]
        second = pending["pending"][1]
        self.assertIn(first["name"], first["renderedPrompt"])
        self.assertIn(first["ticker"], first["renderedPrompt"])

        # A result must say which model produced it; nothing is saved without one.
        with self.assertRaisesRegex(ValueError, 'needs "model"'):
            server.record_subagent_results(
                run_id, [{"ticker": first["ticker"], "rawResponse": "score: 76"}]
            )
        self.assertEqual(len(server.get_pending_run_companies(run_id)["pending"]), 2)

        # Fill first stock: parses "score: 76", stays waiting with 1 remaining.
        out1 = server.record_subagent_results(
            run_id,
            [{"ticker": first["ticker"], "rawResponse": "Strong moat.\n\nscore: 76"}],
            "claude-sonnet-5-5",
        )
        self.assertEqual(out1["saved"], 1)
        self.assertEqual(out1["remaining"], 1)
        self.assertEqual(out1["run"]["status"], "waiting")
        self.assertEqual(out1["run"]["completed_count"], 1)

        # Fill second stock: completes run automatically.
        with self.assertRaisesRegex(ValueError, "totalTokens"):
            server.record_subagent_results(
                run_id, [{"ticker": second["ticker"], "score": 82, "totalTokens": -5}], "claude-opus-5-5"
            )
        out2 = server.record_subagent_results(
            run_id,
            [{"ticker": second["ticker"], "rawResponse": "Solid outlook.\n\nscore: 82", "model": "claude-opus-5-5",
              "durationMs": 40000, "total_tokens": "30000", "inputTokens": 25000, "outputTokens": 5000}],
            "claude-sonnet-5-5",
        )
        self.assertEqual(out2["remaining"], 0)
        # The per-result model wins over the batch one; the run tallies both.
        run = server.get_run(run_id)
        self.assertEqual(
            {result["ticker"]: result["model"] for result in run["results"]},
            {first["ticker"]: "claude-sonnet-5-5", second["ticker"]: "claude-opus-5-5"},
        )
        self.assertEqual(sorted(run["models_used"]), [("claude-opus-5-5", 1), ("claude-sonnet-5-5", 1)])
        self.assertEqual(server.get_result_detail(run_id, second["ticker"])["result"]["model"], "claude-opus-5-5")
        # Reported time and tokens fill the result and the run averages; unreported stays blank.
        by_ticker = {result["ticker"]: result for result in run["results"]}
        self.assertEqual(by_ticker[second["ticker"]]["duration_ms"], 40000)
        self.assertEqual(by_ticker[second["ticker"]]["total_tokens"], 30000)
        self.assertEqual(by_ticker[second["ticker"]]["response_tokens"], 5000)
        self.assertIsNone(by_ticker[first["ticker"]]["total_tokens"])
        self.assertEqual(run["stats"]["average_total_tokens"], 30000)
        self.assertEqual(run["stats"]["average_attempt_ms"], 40000)
        self.assertEqual(run["stats"]["successful_request_count"], 2)
        self.assertEqual(out2["run"]["status"], "completed")
        self.assertEqual(out2["run"]["completed_count"], 2)
        self.assertIsNotNone(out2["run"]["finished_at"])

    def replace_aaa_with_new_listing(self):
        # AAA drops off the listing and DDD appears, so three stocks stay listed.
        with self.connect() as connection:
            connection.execute("DELETE FROM companies WHERE ticker = 'AAA'")
            connection.execute(
                """INSERT INTO companies VALUES ('DDD', 4, 'Delta', '$ 0.50 T', 500000000000,
                   '$50', '0.0%', 'USA', '', 'test', 0, 0)"""
            )
            # Older fetch time, as after a daily top-2,000 refresh: still a current company.
            connection.commit()

    def test_delisted_and_foreign_listed_stocks_are_hidden_from_runs_and_portfolios(self):
        with mock.patch.object(server, "start_scoring_worker_process"):
            run_id = server.create_scoring_run(
                "Hidden stocks test", "Evaluate COMPANY and output score: xx", "subagents", company_count=3
            )
            server.record_subagent_results(
                run_id,
                [{"ticker": "AAA", "score": 70}, {"ticker": "BBB", "score": 60}, {"ticker": "CCC", "score": 50}],
                default_model="claude-haiku-5-5",
            )
        with self.connect() as connection:
            # AAA is delisted; BBB turns out to be a London listing the source labels US.
            connection.execute("DELETE FROM companies WHERE ticker = 'AAA'")
            connection.execute("UPDATE companies SET ticker = 'BBB.L' WHERE ticker = 'BBB'")
            connection.execute("UPDATE scoring_results SET ticker = 'BBB.L' WHERE ticker = 'BBB'")
            connection.execute("UPDATE scoring_run_companies SET ticker = 'BBB.L' WHERE ticker = 'BBB'")
            connection.commit()

        # A small company table is not a full listing, so a missing ticker proves nothing.
        self.assertEqual(server.get_run(run_id)["hidden_tickers"], ["BBB.L"])

        with mock.patch.object(server, "MIN_LISTED_COMPANIES", 1):
            run = server.get_run(run_id)
            self.assertEqual(run["hidden_tickers"], ["AAA", "BBB.L"])
            self.assertEqual(run["hidden_count"], 2)
            listed = next(item for item in server.list_runs() if item["id"] == run_id)
            self.assertEqual(listed["hidden_count"], 2)
            self.assertEqual([result["ticker"] for result in run["results"]], ["CCC"])
            page = server.paginated_run(run_id)
            self.assertEqual(page["result_page"]["counts"], {"ranking": 1, "failed": 0, "queued": 0, "running": 0})
            self.assertEqual(page["score_stats"]["average"], 50)
            portfolio = server.calculate_portfolio(run_id, "Hidden", 1, 0, 1)
            self.assertEqual([holding["ticker"] for holding in portfolio["holdings"]], ["CCC"])

    def save_sec_listings(self, exchanges):
        with mock.patch.object(server.sec_listings, "MIN_TICKERS", 1):
            server.sec_listings.save({
                "fields": ["cik", "name", "ticker", "exchange"],
                "data": [[index, ticker, ticker, exchange] for index, (ticker, exchange) in enumerate(exchanges.items())],
            })

    def test_us_stocks_off_a_us_exchange_are_hidden_per_sec_listings(self):
        with mock.patch.object(server, "start_scoring_worker_process"):
            run_id = server.create_scoring_run(
                "SEC listing test", "Evaluate COMPANY and output score: xx", "subagents", company_count=3
            )
            server.record_subagent_results(
                run_id,
                [{"ticker": "AAA", "score": 70}, {"ticker": "BBB", "score": 60}, {"ticker": "CCC", "score": 50}],
                default_model="claude-haiku-5-5",
            )
        # No SEC file saved yet: nothing extra is hidden.
        self.assertEqual(server.get_run(run_id)["hidden_tickers"], [])

        # BBB trades only over the counter; CCC is a UK company the SEC list does not cover.
        self.save_sec_listings({"AAA": "NYSE", "BBB": "OTC"})
        with mock.patch.object(server.sec_listings, "MIN_TICKERS", 1):
            run = server.get_run(run_id)
            self.assertEqual(run["hidden_tickers"], ["BBB"])
            self.assertIn("over the counter", run["hidden_reasons"]["BBB"])
            self.assertEqual([company["ticker"] for company in server.scoring_companies(3)], ["AAA", "CCC"])

            # AAA is bought out: its ticker leaves the SEC list though the company listing keeps it.
            self.save_sec_listings({"BBB": "OTC", "ZZZ": "Nasdaq"})
            run = server.get_run(run_id)
            self.assertEqual(run["hidden_tickers"], ["AAA", "BBB"])
            self.assertIn("delisted", run["hidden_reasons"]["AAA"])
            listed = next(item for item in server.list_runs() if item["id"] == run_id)
            self.assertEqual(listed["hidden_count"], 2)

    def test_inactive_us_stocks_stay_out_of_lists_universes_and_companies(self):
        list_id = server.save_stock_list("Mixed", ["AAA", "BBB", "CCC"])["id"]
        self.save_sec_listings({"AAA": "Nasdaq", "BBB": "OTC"})
        with mock.patch.object(server.sec_listings, "MIN_TICKERS", 1):
            self.assertEqual([c["ticker"] for c in server.get_stock_list(list_id)["companies"]], ["AAA", "CCC"])
            self.assertEqual([c["ticker"] for c in server.db_companies()], ["AAA", "CCC"])
            self.assertEqual(len(server.db_companies(active_only=False)), 3)
            page = server.paginated_companies(1, 100)
            self.assertEqual([c["ticker"] for c in page["companies"]], ["AAA", "CCC"])
            self.assertEqual(page["pagination"]["universe_total"], 2)
            with self.assertRaisesRegex(ValueError, "Not traded on a US stock exchange.*BBB"):
                server.save_stock_list("Has OTC", ["AAA", "BBB"])
            with mock.patch.object(server, "start_scoring_worker_process"):
                run_id = server.create_scoring_run(
                    "From list", "Evaluate COMPANY and output score: xx", "subagents", stock_list_id=list_id
                )
            self.assertEqual([c["ticker"] for c in server.scoring_companies_for_run(run_id)], ["AAA", "CCC"])

    def test_stock_whose_ticker_moves_to_another_country_is_hidden(self):
        with mock.patch.object(server, "start_scoring_worker_process"):
            run_id = server.create_scoring_run(
                "Ticker reuse test", "Evaluate COMPANY and output score: xx", "subagents", company_count=2
            )
            server.record_subagent_results(
                run_id, [{"ticker": "AAA", "score": 70}, {"ticker": "BBB", "score": 60}], default_model="claude-haiku-5-5",
            )
        with self.connect() as connection:
            connection.execute("UPDATE companies SET country = 'Japan', name = 'Other Co' WHERE ticker = 'AAA'")
            connection.commit()
        run = server.get_run(run_id)
        self.assertEqual(run["hidden_tickers"], ["AAA"])
        self.assertIn("Japan", run["hidden_reasons"]["AAA"])

    def test_sec_listings_ignore_a_short_file(self):
        with self.assertRaises(ValueError):
            server.sec_listings.save({"fields": ["cik", "name", "ticker", "exchange"], "data": [[1, "A", "AAA", "NYSE"]]})
        self.assertIsNone(server.sec_listings.unlisted_reason("ZZZ"))

    def test_extend_keeps_scored_stock_that_left_company_listing(self):
        with mock.patch.object(server, "start_scoring_worker_process") as start_worker:
            run_id = server.create_scoring_run(
                "Delisted extend test",
                "Evaluate COMPANY and output score: xx",
                "subagents",
                company_count=2,
            )
            server.record_subagent_results(
                run_id,
                [{"ticker": "AAA", "score": 70}, {"ticker": "BBB", "score": 60}],
                default_model="claude-haiku-5-5",
            )
            self.replace_aaa_with_new_listing()

            extended = server.extend_scoring_run(run_id, 3)
            self.assertEqual(extended["company_count"], 3)
            self.assertEqual(extended["queue_count"], 1)
            pending = server.get_pending_run_companies(run_id)["pending"]
            self.assertEqual([item["ticker"] for item in pending], ["CCC"])
            tickers = [company["ticker"] for company in server.scoring_companies_for_run(run_id)]
            self.assertEqual(tickers, ["AAA", "BBB", "CCC"])
            kept = server.scoring_companies_for_run(run_id)[0]
            self.assertEqual(kept["name"], "Alpha")
            self.assertEqual(
                [c["ticker"] for c in server.scoring_companies_for_run(run_id, listed_only=True)],
                ["BBB", "CCC"],
            )
            self.assertEqual(start_worker.call_count, 0)

    def test_extend_worker_starts_after_existing_stocks_when_one_left_listing(self):
        with mock.patch.object(server, "start_scoring_worker_process") as start_worker:
            run_id = server.create_scoring_run(
                "Delisted worker extend test",
                "Evaluate COMPANY and output score: xx",
                MODEL,
                company_count=2,
            )
            with self.connect() as connection:
                connection.execute(
                    "UPDATE scoring_runs SET status = 'completed' WHERE id = ?", (run_id,)
                )
                connection.commit()
            self.replace_aaa_with_new_listing()
            start_worker.reset_mock()
            server.extend_scoring_run(run_id, 3)
            # AAA has no saved result and is gone from the listing, so it is
            # dropped; the worker starts right after the one remaining stock.
            start_worker.assert_called_once_with(run_id, 1)
            tickers = [company["ticker"] for company in server.scoring_companies_for_run(run_id)]
            self.assertEqual(tickers, ["BBB", "CCC", "DDD"])

    def test_subagent_run_extend_and_redrive_do_not_spawn_worker(self):
        with mock.patch.object(server, "start_scoring_worker_process") as start_worker:
            run_id = server.create_scoring_run(
                "Subagent extend test",
                "Evaluate COMPANY and output score: xx",
                "subagents",
                company_count=1,
                reasoning_mode="high",
            )
            first = server.get_pending_run_companies(run_id)["pending"][0]
            server.record_subagent_results(
                run_id,
                [{"ticker": first["ticker"], "error": "temporary issue", "model": "claude-haiku-5-5"}],
            )
            self.assertEqual(server.get_run(run_id)["failed_count"], 1)
            self.assertEqual(server.get_run(run_id)["status"], "completed")

            # Redrive failed puts it back in waiting without spawning OpenRouter worker.
            redriven = server.redrive_failed_scoring_run(run_id)
            self.assertEqual(redriven["status"], "waiting")
            self.assertEqual(redriven["failed_count"], 0)
            self.assertEqual(len(server.get_pending_run_companies(run_id)["pending"]), 1)

            # Extend adds more stocks in waiting state without spawning worker.
            extended = server.extend_scoring_run(run_id, 2)
            self.assertEqual(extended["status"], "waiting")
            self.assertEqual(extended["company_count"], 2)
            self.assertEqual(len(server.get_pending_run_companies(run_id)["pending"]), 2)
            self.assertEqual(start_worker.call_count, 0)



class RunBatchTests(ServerTestCase):
    def make_extended_run(self):
        with mock.patch.object(server, "start_scoring_worker_process"):
            run_id = server.create_scoring_run(
                "Batch test", "Evaluate COMPANY and output score: xx", "subagents", company_count=2,
            )
            server.record_subagent_results(
                run_id, [{"ticker": "AAA", "score": 70}, {"ticker": "BBB", "score": 60}],
                default_model="claude-haiku-5-5",
            )
            server.extend_scoring_run(run_id, 3)
            server.record_subagent_results(
                run_id, [{"ticker": "CCC", "score": 65}], default_model="claude-haiku-5-5",
            )
        return run_id

    def test_latest_batch_filter_shows_extension_with_whole_run_rank(self):
        run_id = self.make_extended_run()
        page = server.paginated_run(run_id, batch="latest")
        self.assertEqual([(r["ticker"], r["scoreRank"]) for r in page["results"]], [("CCC", 2)])
        self.assertEqual(page["result_page"]["counts"]["ranking"], 1)
        self.assertEqual(page["result_page"]["counts_all"]["ranking"], 3)
        self.assertEqual(page["score_stats"]["average"], 65)
        batch = page["latest_batch"]
        self.assertEqual((batch["start"], batch["count"], batch["batches"], batch["active"]), (2, 1, 2, True))
        everything = server.paginated_run(run_id)
        self.assertFalse(everything["latest_batch"]["active"])
        self.assertEqual(len(everything["results"]), 3)

    def test_last_scored_keeps_the_most_recent_scores(self):
        run_id = self.make_extended_run()
        with self.connect() as connection:
            for ticker, at in (("AAA", 3000), ("BBB", 1000), ("CCC", 2000)):
                connection.execute(
                    "UPDATE scoring_results SET created_at = ? WHERE run_id = ? AND ticker = ?",
                    (at, run_id, ticker),
                )
            connection.commit()
        page = server.paginated_run(run_id, last=2)
        self.assertEqual([(r["ticker"], r["scoreRank"]) for r in page["results"]], [("AAA", 1), ("CCC", 2)])
        self.assertEqual(page["last_scored"], 2)
        self.assertEqual(page["result_page"]["counts_all"]["ranking"], 3)
        self.assertEqual(len(server.paginated_run(run_id, last="")["results"]), 3)
        self.assertEqual(len(server.paginated_run(run_id, last=50)["results"]), 3)

    def test_single_batch_run_ignores_filter(self):
        with mock.patch.object(server, "start_scoring_worker_process"):
            run_id = server.create_scoring_run(
                "One batch", "Evaluate COMPANY and output score: xx", "subagents", company_count=2,
            )
            server.record_subagent_results(
                run_id, [{"ticker": "AAA", "score": 70}, {"ticker": "BBB", "score": 60}],
                default_model="claude-haiku-5-5",
            )
        page = server.paginated_run(run_id, batch="latest")
        self.assertEqual(page["latest_batch"]["batches"], 1)
        self.assertFalse(page["latest_batch"]["active"])
        self.assertEqual(len(page["results"]), 2)

    def test_older_runs_split_batches_where_scoring_paused(self):
        run_id = self.make_extended_run()
        day = 86400
        with self.connect() as connection:
            connection.execute("DELETE FROM scoring_run_batches WHERE run_id = ?", (run_id,))
            # AAA was re-scored after CCC; that must not make AAA its own batch.
            for ticker, at in (("AAA", 1000 + 3 * day), ("BBB", 1010), ("CCC", 1000 + 2 * day)):
                connection.execute(
                    "UPDATE scoring_results SET created_at = ? WHERE run_id = ? AND ticker = ?",
                    (at, run_id, ticker),
                )
            connection.commit()
            batch = server.latest_run_batch(connection, run_id)
        self.assertEqual((batch["start"], batch["count"], batch["batches"]), (2, 1, 2))
        self.assertEqual(batch["tickers"], ["CCC"])

    def test_older_run_extended_later_still_counts_its_earlier_batches(self):
        with mock.patch.object(server, "start_scoring_worker_process"):
            run_id = server.create_scoring_run(
                "Old run", "Evaluate COMPANY and output score: xx", "subagents", company_count=2,
            )
            server.record_subagent_results(
                run_id, [{"ticker": "AAA", "score": 70}, {"ticker": "BBB", "score": 60}],
                default_model="claude-haiku-5-5",
            )
            with self.connect() as connection:
                connection.execute("DELETE FROM scoring_run_batches WHERE run_id = ?", (run_id,))
                connection.commit()
            server.extend_scoring_run(run_id, 3)
        page = server.paginated_run(run_id, batch="latest", view="queued")
        batch = page["latest_batch"]
        self.assertEqual((batch["start"], batch["count"], batch["batches"], batch["active"]), (2, 1, 2, True))
        self.assertEqual([row["ticker"] for row in page["results"]], ["CCC"])
        self.assertEqual(page["result_page"]["counts"]["ranking"], 0)


class SearchTests(unittest.TestCase):
    def test_query_must_start_a_word(self):
        self.assertTrue(server.search_matches("ice", "Intercontinental Exchange", "ICE"))
        self.assertFalse(server.search_matches("ice", "H&R Block", "HRB", "Professional Services"))
        self.assertTrue(server.search_matches("h&r", "H&R Block"))
        self.assertTrue(server.search_matches("block", "H&R Block"))
        self.assertTrue(server.search_matches("brk", "BRK-B"))
        self.assertTrue(server.search_matches("financial", "Moody's", "MCO", "Financial Services"))
        self.assertTrue(server.search_matches("", "anything"))

    def test_commas_separate_alternatives(self):
        self.assertTrue(server.search_matches("msft, amzn", "Microsoft", "MSFT"))
        self.assertTrue(server.search_matches("msft, amzn", "Amazon", "AMZN"))
        self.assertFalse(server.search_matches("msft, amzn", "Apple", "AAPL"))
        self.assertTrue(server.search_matches("msft,", "Microsoft", "MSFT"))
        self.assertTrue(server.search_matches(" , ", "anything"))
        self.assertTrue(server.search_matches("(x", "Odd (x) name"))


class IndustryTests(ServerTestCase):
    def save_tags(self, tags):
        import fetch_industries_to_db
        with self.connect() as connection:
            fetch_industries_to_db.save(connection, tags, fetched_at=100)

    def test_category_page_tickers_drop_the_rank_badge(self):
        import fetch_industries_to_db
        page = (
            '<div class="company-code"><span class="rank">1</span>NVDA</div>'
            '<div class="company-code"><span class="rank">2</span>005930.KS</div>'
            '<div class="company-code"><span class="rank">3</span>BRK-B</div>'
        )
        self.assertEqual(fetch_industries_to_db.parse_category_tickers(page), ["NVDA", "005930.KS", "BRK-B"])

    def test_industries_list_specific_tags_first_and_broad_ones_last(self):
        self.save_tags({
            "tech": ("Tech", ["AAA", "BBB", "CCC", "DDD"]),
            "semiconductors": ("Semiconductors", ["AAA", "BBB"]),
            "software": ("Software", ["AAA"]),
            "banks": ("Banks", ["CCC"]),
        })
        with self.connect() as connection:
            industries = server.industries_for_tickers(connection, ["AAA", "BBB", "CCC", "ZZZ"])
        self.assertEqual(industries, {
            "AAA": "Software, Semiconductors, Tech",
            "BBB": "Semiconductors, Tech",
            "CCC": "Banks, Tech",
        })
        self.assertFalse(server.industry_refresh_due(now=100 + 86400))
        self.assertTrue(server.industry_refresh_due(now=100 + 8 * 86400))

    def test_runs_and_companies_show_search_and_sort_by_industry(self):
        self.save_tags({"banks": ("Banks", ["BBB"]), "software": ("Software", ["AAA"])})
        with mock.patch.object(server, "start_scoring_worker_process"):
            run_id = server.create_scoring_run(
                "Industry test", "Evaluate COMPANY and output score: xx", "subagents", company_count=3
            )
            server.record_subagent_results(
                run_id,
                [{"ticker": "AAA", "score": 70}, {"ticker": "BBB", "score": 60}, {"ticker": "CCC", "score": 50}],
                default_model="claude-haiku-5-5",
            )
        run = server.get_run(run_id)
        self.assertEqual({r["ticker"]: r["industry"] for r in run["results"]}, {"AAA": "Software", "BBB": "Banks", "CCC": ""})
        self.assertEqual([r["ticker"] for r in server.paginated_run(run_id, query="bank")["results"]], ["BBB"])
        by_industry = server.paginated_run(run_id, sort_key="industry", direction="asc")["results"]
        self.assertEqual([r["ticker"] for r in by_industry], ["BBB", "AAA", "CCC"])

        companies = server.paginated_companies(sort_key="industry", direction="asc")["companies"]
        self.assertEqual([(c["ticker"], c["industry"]) for c in companies], [("BBB", "Banks"), ("AAA", "Software"), ("CCC", "")])
        self.assertEqual([c["ticker"] for c in server.paginated_companies(query="softw")["companies"]], ["AAA"])

    def test_saved_ranking_columns_gain_the_industry_column(self):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO app_preferences (key, value, updated_at) VALUES (?, ?, 0)",
                (server.RUN_TABLE_COLUMNS_PREFERENCE_KEYS["ranking"],
                 json.dumps({"version": 9, "columns": ["score", "company", "marketCap", "model"]})),
            )
            connection.commit()
        self.assertEqual(
            server.get_run_table_columns_preference("ranking"),
            ["score", "company", "marketCap", "industry", "description", "model", "sec"],
        )


class DescriptionTests(ServerTestCase):
    def test_reply_is_parsed_matched_to_tickers_and_capped_at_50_words(self):
        import fetch_descriptions_to_db as fetch
        long_text = " ".join(["word"] * 70)
        reply = '```json\n{"aaa": "Alpha  makes\nwidgets.", "BRK-B": "%s", "ZZZ": "not asked", "BBB": 5}\n```' % long_text
        got = fetch.parse_descriptions(reply, ["AAA", "BRK-B", "BBB"])
        self.assertEqual(set(got), {"AAA", "BRK-B"})
        self.assertEqual(got["AAA"], "Alpha makes widgets.")
        self.assertLessEqual(len(got["BRK-B"].split()), 50)
        self.assertEqual(fetch.parse_descriptions("no json here", ["AAA"]), {})
        # Over the cap: end at the last full sentence when it keeps most of the text.
        self.assertEqual(fetch.trim_words("One two three four five six seven eight. Nine ten eleven twelve.", 10),
                         "One two three four five six seven eight.")
        self.assertEqual(fetch.trim_words("Short. " + " ".join(["more"] * 20), 10), "Short. more more more more more more more more more…")

    def test_a_dropped_connection_is_retried(self):
        import fetch_descriptions_to_db as fetch
        reply = mock.MagicMock()
        reply.__enter__.return_value = io.BytesIO(json.dumps({"choices": [{"message": {"content": "{}"}}]}).encode())
        with mock.patch.object(fetch.urllib.request, "urlopen", side_effect=[ConnectionResetError(54, "reset"), reply]) as urlopen, \
                mock.patch.object(fetch.time, "sleep"):
            self.assertEqual(fetch.ask([("AAA", "Alpha")], "key"), "{}")
        self.assertEqual(urlopen.call_count, 2)

    def test_only_us_companies_without_one_are_asked(self):
        import fetch_descriptions_to_db as fetch
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO companies VALUES ('OZON.ME', 4, 'Ozon', '$1 B', 1000000000, '$1', '0%', 'USA', '', '', 0, 0)"
            )
            fetch.save(connection, {"AAA": "Alpha makes widgets."})
            self.assertEqual(fetch.missing_companies(connection), [("BBB", "Beta")])
        self.assertEqual(server.descriptions_missing(), 1)

    def test_claude_writes_any_country_and_carries_on_where_it_stopped(self):
        import fetch_descriptions_to_db as fetch
        import score_with_claude
        with self.connect() as connection:
            tickers = [row[0] for row in connection.execute("SELECT ticker FROM companies ORDER BY rank")]
            connection.execute("UPDATE companies SET country = 'Japan' WHERE ticker = 'BBB'")
            fetch.save(connection, {"AAA": "Old text."})
        prompts = []

        def answer(_claude, _model, _effort, prompt, _timeout):
            prompts.append(prompt)
            asked = [ticker for ticker in tickers if f"\n{ticker}: " in prompt]
            texts = {ticker: None if ticker == "CCC" else f"{ticker} sells things." for ticker in asked}
            return {"result": json.dumps(texts), "usage": {"output_tokens": 5}, "total_cost_usd": 0}

        quiet = lambda *args, **kwargs: None
        with mock.patch.object(score_with_claude, "find_claude", return_value="claude"), \
                mock.patch.object(score_with_claude, "ask", side_effect=answer):
            fetch.run_with_claude(server.DB_PATH, limit=1, log=quiet)
            self.assertEqual(fetch.run_with_claude(server.DB_PATH, log=quiet), 1)  # CCC: not known, so not saved
        self.assertIn("BBB: Beta (Japan", prompts[1])
        self.assertNotIn("\nAAA: ", prompts[1])
        with self.connect() as connection:
            saved = dict(connection.execute("SELECT ticker, description FROM company_descriptions"))
        self.assertEqual(saved, {"AAA": "AAA sells things.", "BBB": "BBB sells things."})

    def test_runs_and_companies_show_descriptions(self):
        import fetch_descriptions_to_db as fetch
        with self.connect() as connection:
            fetch.save(connection, {"AAA": "Alpha makes widgets.", "BBB": "Beta runs banks."})
        with mock.patch.object(server, "start_scoring_worker_process"):
            run_id = server.create_scoring_run(
                "Description test", "Evaluate COMPANY and output score: xx", "subagents", company_count=3
            )
            server.record_subagent_results(
                run_id, [{"ticker": "AAA", "score": 70}, {"ticker": "CCC", "score": 50}], default_model="claude-haiku-5-5"
            )
        page = server.paginated_run(run_id)
        self.assertEqual({r["ticker"]: r["description"] for r in page["results"]}, {"AAA": "Alpha makes widgets.", "CCC": ""})
        companies = server.paginated_companies()["companies"]
        self.assertEqual([c["description"] for c in companies], ["Alpha makes widgets.", "Beta runs banks.", ""])

    def test_saved_ranking_columns_gain_description_after_industry(self):
        with self.connect() as connection:
            connection.execute(
                "INSERT INTO app_preferences (key, value, updated_at) VALUES (?, ?, 0)",
                (server.RUN_TABLE_COLUMNS_PREFERENCE_KEYS["ranking"],
                 json.dumps({"version": 10, "columns": ["score", "company", "industry", "model"]})),
            )
            connection.commit()
        self.assertEqual(
            server.get_run_table_columns_preference("ranking"),
            ["score", "company", "industry", "description", "model", "sec"],
        )


class StaticFileTests(unittest.TestCase):
    """The server hands out page files only, never secrets, data or code."""

    def test_page_assets_are_served(self):
        for path in ["/", "/index.html", "/styles.css", "/common.js", "/theme.js", "/run.html?id=5", "/ibkr-export.mjs"]:
            target = server.static_file_path(path)
            self.assertIsNotNone(target, path)
            self.assertTrue(target.exists(), path)

    def test_private_files_are_not_served(self):
        for path in [
            "/.env", "/companies.db", "/server.py", "/ai_requests.json", "/scoring_worker.log",
            "/data/ui_prefs.json", "/.git/config", "/%2e%2e/CONTEXT.md", "/../CONTEXT.md",
            "/..%2f..%2fetc/passwd", "/data/", "/requirements.txt",
        ]:
            self.assertIsNone(server.static_file_path(path), path)
