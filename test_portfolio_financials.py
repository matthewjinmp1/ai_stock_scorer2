import unittest

import portfolio_financials as pf


class Store:
    def __init__(self, companies):
        self.companies = companies

    def summaries(self, tickers):
        return {ticker: self.companies[ticker] for ticker in tickers if ticker in self.companies}

    def fetched_at(self):
        return 1.0


def company(cik, ttm, prior=None, years=None, currency="USD"):
    return {"cik": cik, "currency": currency, "asOf": "2026-09-30", "ttm": ttm, "prior": prior or {}, "years": years or {}}


def holding(ticker, weight, cap):
    return {"ticker": ticker, "portfolio_weight": weight, "market_cap_value": cap}


class CombineTest(unittest.TestCase):
    def setUp(self):
        self.store = Store({
            "A": company(1, {"revenue": 100, "netIncome": 20, "operatingCashFlow": 30, "dividends": 5}, {"revenue": 80}),
            "B": company(2, {"revenue": 50, "netIncome": -10, "operatingCashFlow": 1}),
            "B2": company(2, {"revenue": 50, "netIncome": -10, "operatingCashFlow": 1}),
            "E": company(3, {"revenue": 900}, currency="EUR"),
        })

    def combine(self, *holdings):
        return pf.combine(list(holdings), self.store)

    def test_share_counts_what_the_money_owns(self):
        cells = self.combine(holding("A", 50, 1000), holding("B", 50, 100))["bases"]["share"]["periods"]["ttm"]
        # Half of $1 buys 0.05% of A and half buys 0.5% of B.
        self.assertAlmostEqual(cells["revenue"]["value"], 0.5 / 1000 * 100 + 0.5 / 100 * 50)

    def test_market_cap_weights_give_the_same_ratios_either_way(self):
        bases = self.combine(holding("A", 1000, 1000), holding("B", 100, 100))["bases"]
        for name, value in bases["whole"]["ratios"].items():
            self.assertAlmostEqual(value, bases["share"]["ratios"][name])
        self.assertAlmostEqual(bases["whole"]["ratios"]["pe"], 110)

    def test_growth_uses_only_companies_with_both_years(self):
        cell = self.combine(holding("A", 50, 1000), holding("B", 50, 100))["bases"]["whole"]["periods"]["ttm"]["revenue"]
        self.assertEqual(cell["value"], 150)
        self.assertAlmostEqual(cell["growth"], 25)

    def test_every_line_has_a_margin(self):
        self.store.companies["A"]["ttm"]["totalAssets"] = 400
        self.store.companies["A"]["ttm"]["equity"] = 100
        self.store.companies["B"]["ttm"]["equity"] = 7  # no total assets, so left out of the margin
        cells = self.combine(holding("A", 50, 1000), holding("B", 50, 100))["bases"]["whole"]["periods"]["ttm"]
        self.assertAlmostEqual(cells["netIncome"]["margin"], 10 / 150 * 100)
        self.assertAlmostEqual(cells["dividends"]["margin"], 5 / 150 * 100)
        self.assertAlmostEqual(cells["equity"]["margin"], 25)
        self.assertIsNone(cells["revenue"]["margin"])
        self.assertIsNone(cells["totalAssets"]["margin"])

    def test_two_share_classes_are_one_whole_company(self):
        result = self.combine(holding("B", 50, 100), holding("B2", 50, 100))
        self.assertEqual(result["bases"]["whole"]["periods"]["ttm"]["revenue"]["value"], 50)

    def test_missing_and_foreign_currency_holdings_are_listed_not_counted(self):
        result = self.combine(holding("A", 50, 1000), holding("E", 30, 500), holding("NEW", 20, 10))
        self.assertEqual([item["ticker"] for item in result["missing"]], ["E", "NEW"])
        self.assertEqual(result["missing"][0]["reason"], "reports in EUR")
        self.assertAlmostEqual(result["coveredWeight"], 50)
        # Multiples come from the covered half only: $0.50 buying 0.5/1000 of A's revenue.
        self.assertAlmostEqual(result["bases"]["share"]["ratios"]["ps"], 10)

    def test_no_dividend_line_counts_as_none_paid(self):
        cell = self.combine(holding("A", 50, 1000), holding("B", 50, 100))["bases"]["whole"]["periods"]["ttm"]["dividends"]
        self.assertEqual((cell["value"], cell["companies"]), (5, 2))

    def test_a_line_that_goes_missing_is_unknown_not_zero(self):
        self.assertEqual(pf.tidy({"operatingCashFlow": 9, "buybacks": 1}, {"dividends": 4}), {"operatingCashFlow": 9, "rnd": 0, "buybacks": 1})
        self.assertNotIn("debt", pf.tidy({"totalAssets": 9}, {"longTermDebt": 4}))

    def test_shareholder_yield_is_dividends_plus_buybacks(self):
        self.store.companies["A"]["ttm"]["buybacks"] = 15
        ratios = self.combine(holding("A", 100, 1000))["bases"]["share"]["ratios"]
        self.assertAlmostEqual(ratios["shareholderYield"], 2)

    def test_a_loss_has_no_pe(self):
        self.assertIsNone(self.combine(holding("B", 100, 100))["bases"]["share"]["ratios"]["pe"])

    def test_every_line_belongs_to_one_statement(self):
        lines = self.combine(holding("A", 100, 1000))["lines"]
        self.assertEqual(len({line["key"] for line in lines}), len(lines))
        self.assertEqual([line["label"] for line in lines if line["statement"] == "balance"][-2:], ["Shareholders' equity", "Return on equity"])

    def test_needs_holdings(self):
        with self.assertRaises(ValueError):
            pf.combine([], self.store)


if __name__ == "__main__":
    unittest.main()
