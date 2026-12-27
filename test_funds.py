import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import fetch_betas_to_db as beta_fetcher
import fetch_funds_to_db as fetcher
import fetch_indexes_to_db as index_fetcher
import fetch_sectors_to_db as sector_fetcher
import add_market_returns as market
import funds
import server
from test_server import ServerTestCase


def holding_row(ticker, name, value, activity=""):
    return (f'<tr><td class="hist"><a href="/m/hist/hist.php?f=X&s={ticker}">&#8801</a></td>'
            f'<td class="stock"><a href="/m/stock.php?sym={ticker}">{ticker}<span> - {name}</span></a></td>'
            f'<td>1.00</td><td class="red">{activity}</td><td>10</td><td>$1.00</td><td>${value:,}</td></tr>')


def fund_page(rows, count, value, pages=1):
    links = "".join(f'<a href="/m/holdings.php?m=X&L={page}">{page}</a>' for page in range(1, pages + 1) if pages > 1)
    return (f'<p>Period: <span>Q3 2026</span> Portfolio date: <span>30 Sep 2026</span> No. of stocks: <span>{count}</span>'
            f' Portfolio value: <span>${value:,}</span></p><table id="grid"><thead><tr><td>Stock</td></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table><div id="pages">{links}</div>')


class FetchFundsTest(unittest.TestCase):
    def test_reads_the_fund_list(self):
        page = ('<td class="man"><a href="/m/holdings.php?m=BRK" >Warren Buffett - Berkshire &amp; Co</a></td>'
                '<td class="man"><a href="/m/holdings.php?m=mc" >Lee Ainslie</a></td>')
        self.assertEqual(fetcher.parse_fund_list(page), [("BRK", "Warren Buffett - Berkshire & Co"), ("mc", "Lee Ainslie")])

    def test_reads_every_page_of_a_fund(self):
        pages = {
            "https://www.dataroma.com/m/holdings.php?m=X": fund_page(
                [holding_row("BRK.B", "Berkshire", 600, "Reduce 5.70%")], 2, 1000, pages=2),
            "https://www.dataroma.com/m/holdings.php?m=X&L=2": fund_page([holding_row("KO", "Coca Cola", 400)], 2, 1000, pages=2),
        }
        with mock.patch.object(fetcher, "fetch", side_effect=pages.__getitem__):
            fund = fetcher.fetch_fund("X", pause=0)
        self.assertEqual((fund["period"], fund["portfolio_date"], fund["value"]), ("Q3 2026", "30 Sep 2026", 1000))
        self.assertEqual([(r["ticker"], r["name"], r["value"], r["activity"]) for r in fund["rows"]],
                         [("BRK.B", "Berkshire", 600, "Reduce 5.70%"), ("KO", "Coca Cola", 400, "")])

    def test_a_short_read_is_refused(self):
        page = fund_page([holding_row("KO", "Coca Cola", 400)], 2, 1000)
        with mock.patch.object(fetcher, "fetch", return_value=page), self.assertRaises(ValueError):
            fetcher.fetch_fund("X", pause=0)


class FetchFilingsTest(ServerTestCase):
    """Funds read from Blarkad's copies of 13F filings."""
    @staticmethod
    def stock(name, ticker, cusip, value, change=0, percent=0.0):
        return [name, ticker, "", "", "COM", cusip, value, 1.0, 10, change, percent, 0, 0, None, None, "stock"]

    def pages(self):
        def row(link, date, period, value, form="13F-HR"):
            return (f'<tr data-href="/13f/{link}-x"><td data-order="{date}"><a href="/x">{period}</a></td><td data-order="2026-11-04">11/4/2026</td>'
                    f"<td>3</td><td>{value:,}</td><td>{form}</td><td>Tandem</td></tr>")
        base = fetcher.BLARKAD_URL
        filing = lambda *stocks: fetcher.json.dumps({"data": stocks})
        return {
            f"{base}/manager/{fetcher.EXTRA_FUNDS['TANDEM'][1]}": "<table><tr><th>Quarter</th></tr>" + row(3, "2026-09-30", "Q3 2026", 5, "13F-HR/A")
                + row(2, "2026-09-30", "Q3 2026", 1000) + row(1, "2026-06-30", "Q2 2026", 500) + "</table>",
            f"{base}/data/13f/2?v=3": filing(
                self.stock("STERIS PLC", None, "G84720104", 400, -5, -16.9), self.stock("ECOLAB INC", "ECL", "1", 600, 10, None),
                self.stock("SOLD CO", "SLD", "2", 0, -9, -100.0)),
            f"{base}/data/13f/1?v=3": filing(self.stock("STERIS PLC", None, "G84720104", 500)),
        }

    def test_reads_the_newest_filing(self):
        with mock.patch.object(fetcher, "fetch", side_effect=self.pages().__getitem__):
            fund = fetcher.fetch_fund("TANDEM", pause=0)
        self.assertEqual((fund["period"], fund["portfolio_date"], fund["value"]), ("Q3 2026", "30 Sep 2026", 1_000_000))
        self.assertEqual([(r["ticker"], r["value"], r["activity"]) for r in fund["rows"]],
                         [("ECL", 600_000, "Buy"), ("STE", 400_000, "Reduce 16.90%")])

    def test_a_filing_that_does_not_add_up_is_refused(self):
        pages = self.pages()
        pages[f"{fetcher.BLARKAD_URL}/data/13f/2?v=3"] = pages[f"{fetcher.BLARKAD_URL}/data/13f/1?v=3"]
        with mock.patch.object(fetcher, "fetch", side_effect=pages.__getitem__), self.assertRaises(ValueError):
            fetcher.fetch_fund("TANDEM", pause=0)

    def test_past_quarters_are_read_once(self):
        with server.db_connect() as connection, mock.patch.object(fetcher, "fetch", side_effect=self.pages().__getitem__) as fetch:
            fetcher.create_schema(connection)
            self.assertTrue(fetcher.refresh_history(connection, "TANDEM", "Q3 2026"))
            self.assertFalse(fetcher.refresh_history(connection, "TANDEM", "Q3 2026"))
            self.assertEqual(fetch.call_count, 3)
            saved = [tuple(row) for row in connection.execute("SELECT quarter, ticker, weight FROM fund_history WHERE code = 'TANDEM' ORDER BY quarter, weight DESC")]
        self.assertEqual(saved, [("2026-Q2", "STE", 100.0), ("2026-Q3", "ECL", 60.0), ("2026-Q3", "STE", 40.0)])


def history_page(quarters):
    rows = ""
    for year, quarter, stocks in quarters:
        cells = "".join(
            f'<td class="sym">\n<span class="tit_ctl"><a href="/m/stock.php?sym={t}" >{t}</a>\n<div><b>{n}</b><br/>{w}% of portfolio</div></span></td>'
            for t, n, w in stocks)
        rows += f'<tr><td class="period">{year} &nbsp Q{quarter}</td><td>$1 B</td>{cells}</tr>'
    return f'<table id="grid"><thead><tr><td class="period">Period</td></tr></thead><tbody>{rows}</tbody></table>'


class FetchHistoryTest(ServerTestCase):
    page = history_page([(2026, 3, [("BRK.B", "Berkshire", 24.95), ("T", "AT&amp;T", 5)]), (2026, 2, [("T", "AT&amp;T", 100)])])

    def test_reads_every_quarter(self):
        self.assertEqual(fetcher.parse_history(self.page), {
            "2026-Q3": {"BRK.B": ("Berkshire", 24.95), "T": ("AT&T", 5)}, "2026-Q2": {"T": ("AT&T", 100)}})

    def test_is_read_once_a_quarter(self):
        with server.db_connect() as connection:
            fetcher.create_schema(connection)
            with mock.patch.object(fetcher, "fetch", return_value=self.page) as fetch:
                self.assertTrue(fetcher.refresh_history(connection, "X", "Q3 2026"))
                self.assertFalse(fetcher.refresh_history(connection, "X", "Q3 2026"))
                self.assertEqual(fetch.call_count, 1)
                self.assertTrue(fetcher.refresh_history(connection, "X", "Q4 2026"))
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM fund_history").fetchone()[0], 3)
            with mock.patch.object(fetcher, "fetch", return_value="<html>"), self.assertRaises(ValueError):
                fetcher.refresh_history(connection, "Y", "Q3 2026")


INDEX_FILE = """iShares Test ETF
Fund Holdings as of,"Dec 21, 2026"
Stock,"-"

Ticker,Name,Asset Class,Market Value,Exchange
"SMALL","SMALL CO","Equity","1,000.40","NYSE"
"BF B","BROWN FORMAN CLASS B","Equity","5,000.00","NYSE"
"USD","USD CASH","Cash","9,000.00","-"
"RTYH7","FUTURE","Futures","9,000.00","CME"
"GONE","BOUGHT OUT CVR","Equity","70.00","NO MARKET (E.G. UNLISTED)"
"-","RIGHTS","Equity","70.00","NYSE"

"The content contained herein is owned by BlackRock"
"""


class FetchIndexesTest(unittest.TestCase):
    def test_reads_only_listed_stocks_biggest_first(self):
        date, members = index_fetcher.parse_holdings(INDEX_FILE)
        self.assertEqual(date, "Dec 21, 2026")
        self.assertEqual([(m["ticker"], m["value"]) for m in members], [("BF-B", 5000), ("SMALL", 1000)])

    def test_a_web_page_instead_of_the_file_is_refused(self):
        with self.assertRaises(ValueError):
            index_fetcher.parse_holdings("<!DOCTYPE html>\n<html></html>")


class FundScoresTest(ServerTestCase):
    def save_fund(self, code, name, holdings):
        rows = [{"ticker": t, "name": t, "value": v, "activity": ""} for t, v in holdings]
        with server.db_connect() as connection:
            fetcher.save_fund(connection, code, name, {
                "period": "Q3 2026", "portfolio_date": "30 Sep 2026", "value": sum(v for _t, v in holdings), "rows": rows})

    def make_run(self, scores):
        with mock.patch.object(server, "start_scoring_worker_process"):
            run_id = server.create_scoring_run(
                "Fund test", "Evaluate COMPANY and output score: xx", "subagents", company_count=len(scores))
            server.record_subagent_results(
                run_id, [{"ticker": t, "score": s} for t, s in scores.items()], default_model="claude-haiku-5-5")
        return run_id

    def test_a_fund_is_averaged_by_what_it_holds(self):
        run_id = self.make_run({"AAA": 80, "BBB": 40})
        self.save_fund("ONE", "Fund One", [("AAA", 300), ("BBB", 100), ("ZZZ", 100)])
        with server.db_connect() as connection:
            listed = funds.fund_list(connection, run_id)
            detail = funds.fund_detail(connection, "ONE", run_id)
            self.assertIsNone(funds.fund_detail(connection, "NOPE", run_id))
        fund = listed["funds"][0]
        self.assertEqual(fund["score"], 70)  # (80 * 300 + 40 * 100) / 400: ZZZ is not in the run
        self.assertEqual(fund["simple_score"], 60)
        self.assertEqual(fund["scored_share"], 80)
        self.assertEqual(fund["above_50_share"], 75)
        self.assertEqual((fund["scored_count"], fund["stock_count"]), (2, 3))
        self.assertEqual((fund["best"]["ticker"], fund["worst"]["ticker"], fund["top"]["ticker"]), ("AAA", "BBB", "AAA"))
        self.assertEqual([(h["ticker"], h["score"], h["weight"]) for h in detail["holdings"]],
                         [("AAA", 80, 60), ("BBB", 40, 20), ("ZZZ", None, 20)])

    def test_beta_is_averaged_by_weight_over_the_stocks_that_have_one(self):
        run_id = self.make_run({"AAA": 80, "BBB": 40})
        self.save_fund("ONE", "Fund One", [("AAA", 300), ("BRK.B", 100), ("NEW", 100)])
        self.save_fund("TWO", "Fund Two", [("NEW", 100)])
        members = [{"ticker": t, "name": t, "value": v} for t, v in (("AAA", 100), ("BRK-B", 100))]
        self.assertTrue(server.beta_refresh_due())
        with server.db_connect() as connection:
            index_fetcher.save_index(connection, "^SP500", "S&P 500", "IVV", 239726, "Dec 21, 2026", members)
            beta_fetcher.create_schema(connection)
            beta_fetcher.save(connection, {"AAA": 2.0, "BRK-B": 0.4})
            listed = funds.fund_list(connection, run_id)
            detail = funds.fund_detail(connection, "ONE", run_id)
            built = funds.portfolio_beta(connection, [
                {"ticker": "AAA", "portfolio_weight": 25}, {"ticker": "BRK-B", "portfolio_weight": 75}])
            empty = funds.portfolio_beta(connection, [])
            for wrong in (None, ["AAA"], [{"portfolio_weight": 1}]):
                with self.assertRaises(ValueError):
                    funds.portfolio_beta(connection, wrong)
        self.assertFalse(server.beta_refresh_due())
        one, two = listed["funds"]
        self.assertAlmostEqual(one["beta"], 1.6)  # (2 * 300 + 0.4 * 100) / 400: NEW has no beta
        self.assertEqual((one["beta_share"], two["beta"], two["beta_share"]), (80, None, 0))
        self.assertAlmostEqual(listed["indexes"][0]["beta"], 1.2)
        self.assertAlmostEqual(detail["fund"]["beta"], 1.6)
        self.assertAlmostEqual(detail["fund"]["market_beta"], 1.2)
        self.assertAlmostEqual(built["beta"], 0.8)
        self.assertEqual((built["beta_share"], empty["beta"]), (100, None))
        self.assertEqual(server.stock_info(["AAA"], run_id)["stocks"]["AAA"]["beta"], 2.0)
        self.assertEqual(server.company_sort_values("beta"), {"AAA": 2.0, "BRK-B": 0.4})
        self.assertEqual({r["ticker"]: r["beta"] for r in server.get_run(run_id)["results"]}, {"AAA": 2.0, "BBB": None})

    def test_betas_and_sectors_come_from_the_stock_data_app(self):
        rows = {f"T{i}": {"beta": 1.5, "sector": "Technology", "industry": "Software—Application"} for i in range(5000)}
        rows["NEW"] = {"beta": None, "sector": None, "industry": None}
        store = mock.Mock(quotes=lambda columns: rows)
        for script, table in ((beta_fetcher, "company_betas"), (sector_fetcher, "company_sectors")):
            with mock.patch.object(script, "stock_data", return_value=store), mock.patch("builtins.print"), \
                 mock.patch("sys.argv", ["script", "--db", str(server.DB_PATH)]):
                script.main()
                with server.db_connect() as connection:
                    self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 5000)
                store.quotes = lambda columns: {"T1": rows["T1"]}
                with self.assertRaises(SystemExit):  # a broken store changes nothing
                    script.main()
                store.quotes = lambda columns: rows
        with server.db_connect() as connection:
            row = connection.execute("SELECT sector, industry FROM company_sectors WHERE ticker = 'T1'").fetchone()
        self.assertEqual(tuple(row), ("Technology", "Software - Application"))

    def test_an_index_is_scored_like_a_fund(self):
        run_id = self.make_run({"AAA": 80, "BBB": 40})
        self.assertTrue(server.index_refresh_due())
        members = [{"ticker": t, "name": t, "value": v} for t, v in (("AAA", 300), ("BBB", 100), ("ZZZ", 100))]
        with server.db_connect() as connection:
            index_fetcher.save_index(connection, "^SP500", "S&P 500", "IVV", 239726, "Dec 21, 2026", members)
            listed = funds.fund_list(connection, run_id)
            detail = funds.fund_detail(connection, "^SP500", run_id)
            self.assertIsNone(funds.fund_detail(connection, "^NOPE", run_id))
        self.assertEqual(listed["funds"], [])  # indexes stay out of the fund table
        index = listed["indexes"][0]
        self.assertEqual((index["score"], index["simple_score"], index["scored_share"]), (70, 60, 80))
        self.assertEqual((index["scored_count"], index["stock_count"]), (2, 3))
        self.assertEqual([(h["ticker"], h["score"]) for h in detail["holdings"]], [("AAA", 80), ("BBB", 40), ("ZZZ", None)])
        self.assertFalse(server.index_refresh_due())

    def test_nothing_scored_gives_no_average(self):
        run_id = self.make_run({"AAA": 80})
        self.save_fund("ONE", "Fund One", [("ZZZ", 100)])
        with server.db_connect() as connection:
            fund = funds.fund_list(connection, run_id)["funds"][0]
        self.assertIsNone(fund["score"])
        self.assertEqual(fund["scored_share"], 0)

    def test_past_quarters_use_the_same_scores(self):
        run_id = self.make_run({"AAA": 80, "BBB": 40})
        pages = {"ONE": [(2026, 3, [("AAA", "A", 60), ("ZZZ", "Z", 40)]), (2026, 2, [("AAA", "A", 30), ("BBB", "B", 30)])],
                 "TWO": [(2026, 3, [("BBB", "B", 90)]), (2026, 2, [("AAA", "A", 20)])]}
        with server.db_connect() as connection:
            for code, quarters in pages.items():
                self.save_fund(code, code, [("AAA", 100)])
                with mock.patch.object(fetcher, "fetch", return_value=history_page(quarters)):
                    fetcher.refresh_history(connection, code, "Q3 2026")
            listed = {fund["code"]: fund["history"] for fund in funds.fund_list(connection, run_id)["funds"]}
            detail = funds.fund_detail(connection, "ONE", run_id)
        self.assertEqual(listed["ONE"], [["2026-Q2", 60, 60], ["2026-Q3", 80, 60]])
        self.assertEqual(detail["average_history"], [["2026-Q2", 60, 1], ["2026-Q3", 60, 2]])  # TWO had 20% scored in Q2
        self.assertEqual([(s["ticker"], s["score"]) for s in detail["history"][1]["stocks"]], [("AAA", 80), ("ZZZ", None)])

    def test_published_returns_are_listed_with_their_fund(self):
        run_id = self.make_run({"AAA": 80})
        self.save_fund("BRK", "Berkshire", [("AAA", 100)])
        self.save_fund("NONE", "Nothing Published", [("AAA", 100)])
        with server.db_connect() as connection:
            listed = {fund["code"]: fund for fund in funds.fund_list(connection, run_id)["funds"]}
        self.assertEqual(listed["BRK"]["returns"]["since_after"]["value"], 19.7)
        self.assertEqual(listed["NONE"]["returns"], {})

    def test_the_returns_file_is_complete(self):
        returns = funds.fund_returns()
        self.assertGreater(len(returns), 60)
        for code, figures in returns.items():
            self.assertLessEqual(set(figures), {"since_after", "since_before", "ten_after", "ten_before"}, code)
            for kind, figure in figures.items():
                with self.subTest(code=code, kind=kind):
                    self.assertTrue(0 < figure["value"] < 30)
                    self.assertTrue(figure["of"] and figure["source"].startswith("http"))
                    for date in ("start", "end"):
                        self.assertRegex(figure.get(date, "2026"), r"^\d{4}(-(0[1-9]|1[0-2]))?$")
                    if figure.get("end") and (figure.get("start") or kind.startswith("ten")):
                        self.assertTrue(0 < figure["market"] < 20)
            for start in ("since", "ten"):  # fees can only lower a return of the same thing
                after, before = figures.get(f"{start}_after"), figures.get(f"{start}_before")
                if after and before and (after["of"], after.get("start"), after.get("end")) == (before["of"], before.get("start"), before.get("end")):
                    self.assertLess(after["value"], before["value"], code)

    def test_the_market_is_measured_over_the_same_months(self):
        month = market.month_number
        self.assertEqual((month("2001"), month("2001", last=True)), (month("2001-01"), month("2001-12")))
        months = {number: 0.01 for number in range(month("2001"), month("2002", last=True) + 1)}
        yearly = lambda *dates, **kwargs: market.market_return(months, month(dates[0]), month(dates[1]), **kwargs)
        self.assertAlmostEqual(yearly("2001-01", "2002-12"), (1.01 ** 12 - 1) * 100)
        self.assertIsNone(yearly("2000-12", "2002-12"))  # a month is missing
        rates = {month("2001-01"): 1.0, month("2002-01"): 1.1}  # the dollar buys 10% more a year on
        self.assertAlmostEqual(yearly("2001-02", "2002-01", rates=rates), (1.01 ** 12 * 1.1 - 1) * 100)

    def test_the_default_run_is_the_newest_big_one(self):
        self.assertEqual(funds.default_run_id([{"id": 3, "scored": 1}, {"id": 2, "scored": 60}, {"id": 1, "scored": 100}]), 2)
        self.assertIsNone(funds.default_run_id([]))

    def test_share_classes_match(self):
        self.assertEqual(funds.run_ticker("BRK.B", {"BRK-B"}), "BRK-B")
        self.assertEqual(funds.run_ticker("GOOGL", {"GOOG"}), "GOOG")
        self.assertEqual(funds.run_ticker("GOOG", {"GOOG", "GOOGL"}), "GOOG")
        self.assertIsNone(funds.run_ticker("KO", {"PEP"}))

    def test_refreshed_once_a_week(self):
        self.assertTrue(server.fund_refresh_due())
        self.save_fund("ONE", "Fund One", [("AAA", 100)])
        self.assertFalse(server.fund_refresh_due())
        self.assertTrue(server.fund_refresh_due(now=time.time() + 8 * 86400))


del ServerTestCase  # imported for its setup; its own module runs it

if __name__ == "__main__":
    unittest.main()
