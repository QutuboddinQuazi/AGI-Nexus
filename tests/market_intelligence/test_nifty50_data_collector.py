import csv
import tempfile
import unittest
from pathlib import Path

from app.market_intelligence.nifty50_data_collector import NIFTY50DataCollector


class FakeNSEClient:
    def __init__(self, responses=None):
        self.responses = responses or {}
        self.calls = []

    def get_stock_quote(self, symbol):
        self.calls.append(symbol)
        response = self.responses.get(symbol)
        if isinstance(response, Exception):
            raise response
        return response


def valid_response(symbol="TEST"):
    return {
        "updatedAt": "2026-12-11T11:58:26Z",
        "stock": {
            "symbol": symbol,
            "series": "EQ",
            "lastTradedPrice": 100.0,
            "openPrice": 98.0,
            "highPrice": 102.0,
            "lowPrice": 97.0,
            "preClosePrice": 99.0,
            "volume": 10000,
            "latestTimestamp": "2026-12-11 14:30:00",
        },
    }


class TestNIFTY50DataCollector(unittest.TestCase):

    def make_collector(self, symbols=None, responses=None):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)

        csv_path = Path(temp_dir.name) / "constituents.csv"
        with csv_path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.writer(file)
            writer.writerow(["Company Name", "Industry", "Symbol"])
            for symbol in symbols or ["TEST"]:
                writer.writerow([symbol, "Test Sector", symbol])

        client = FakeNSEClient(responses)
        collector = NIFTY50DataCollector(client=client, delay_seconds=0)
        collector.csv_path = csv_path
        collector._classify_data = lambda timestamp: "historical"
        return collector, client

    def test_real_universe_has_50_unique_symbols(self):
        collector = NIFTY50DataCollector(client=FakeNSEClient())
        symbols = collector.load_symbols()
        self.assertEqual(len(symbols), 50)
        self.assertEqual(len(set(symbols)), 50)

    def test_load_symbols_removes_duplicates_and_normalizes(self):
        collector, _ = self.make_collector(["test", "TEST", "abc"])
        self.assertEqual(collector.load_symbols(), ["TEST", "ABC"])

    def test_missing_csv_raises_error(self):
        collector, _ = self.make_collector()
        collector.csv_path = collector.csv_path.parent / "missing.csv"
        with self.assertRaises(FileNotFoundError):
            collector.load_symbols()

    def test_missing_symbol_column_raises_error(self):
        collector, _ = self.make_collector()
        collector.csv_path.write_text("Company Name,Industry\nA,IT\n")
        with self.assertRaises(ValueError):
            collector.load_symbols()

    def test_empty_symbols_raise_error(self):
        collector, _ = self.make_collector()
        collector.csv_path.write_text("Company Name,Industry,Symbol\n")
        with self.assertRaises(ValueError):
            collector.load_symbols()

    def test_valid_quote_converts_to_snapshot(self):
        collector, _ = self.make_collector()
        snapshot, metadata = collector._convert_quote("TEST", valid_response())
        self.assertEqual(snapshot.symbol, "TEST")
        self.assertEqual(snapshot.last_price, 100.0)
        self.assertEqual(snapshot.volume, 10000)
        self.assertEqual(snapshot.source, "NSE MCP")
        self.assertTrue(snapshot.validate())
        self.assertEqual(metadata["series"], "EQ")

    def test_symbol_mismatch_is_rejected(self):
        collector, _ = self.make_collector()
        with self.assertRaisesRegex(ValueError, "Symbol mismatch"):
            collector._convert_quote("TEST", valid_response("OTHER"))

    def test_missing_stock_data_is_rejected(self):
        collector, _ = self.make_collector()
        with self.assertRaises(ValueError):
            collector._convert_quote("TEST", {})

    def test_missing_timestamp_is_rejected(self):
        collector, _ = self.make_collector()
        response = valid_response()
        response["stock"]["latestTimestamp"] = ""
        with self.assertRaisesRegex(ValueError, "latestTimestamp"):
            collector._convert_quote("TEST", response)

    def test_invalid_timestamp_is_rejected(self):
        collector, _ = self.make_collector()
        response = valid_response()
        response["stock"]["latestTimestamp"] = "invalid-date"
        with self.assertRaises(ValueError):
            collector._convert_quote("TEST", response)

    def test_missing_price_is_rejected(self):
        collector, _ = self.make_collector()
        response = valid_response()
        response["stock"]["lastTradedPrice"] = None
        with self.assertRaisesRegex(ValueError, "lastTradedPrice"):
            collector._convert_quote("TEST", response)

    def test_collect_returns_success_and_failure_counts(self):
        responses = {
            "GOOD": valid_response("GOOD"),
            "BAD": RuntimeError("Simulated connection failure"),
        }
        collector, client = self.make_collector(
            ["GOOD", "BAD"], responses
        )
        result = collector.collect()

        self.assertEqual(result["total_symbols"], 2)
        self.assertEqual(result["successful_quotes"], 1)
        self.assertEqual(result["failed_quotes"], 1)
        self.assertEqual(len(result["snapshots"]), 1)
        self.assertEqual(result["failures"][0]["symbol"], "BAD")
        self.assertEqual(client.calls, ["GOOD", "BAD"])


    def test_collect_integrates_quality_checker_and_reports_warning(self):
        collector, _ = self.make_collector(
            ["OLD"], {"OLD": valid_response("OLD")}
        )
        result = collector.collect()

        self.assertEqual(result["successful_quotes"], 1)
        self.assertEqual(result["quality_counts"]["warning"], 1)
        self.assertEqual(result["quality_counts"]["good"], 0)
        self.assertEqual(result["quality_counts"]["rejected"], 0)
        self.assertEqual(result["quality_reports"][0]["status"], "warning")
        self.assertEqual(
            result["quote_metadata"]["OLD"]["quality_status"], "warning"
        )

    def test_rejected_snapshot_is_excluded_from_collected_snapshots(self):
        from types import SimpleNamespace

        class RejectingQualityChecker:
            def evaluate_snapshot(self, snapshot):
                return SimpleNamespace(
                    symbol=snapshot.symbol,
                    source=snapshot.source,
                    score=0.0,
                    status="rejected",
                    issues=["Test rejection"],
                    checked_at=None,
                )

        collector, _ = self.make_collector(
            ["REJECT"], {"REJECT": valid_response("REJECT")}
        )
        collector.quality_checker = RejectingQualityChecker()

        result = collector.collect()

        self.assertEqual(result["successful_quotes"], 0)
        self.assertEqual(result["failed_quotes"], 1)
        self.assertEqual(result["quality_counts"]["rejected"], 1)
        self.assertEqual(len(result["snapshots"]), 0)
        self.assertEqual(result["failures"][0]["symbol"], "REJECT")
        self.assertIn("quality_report", result["failures"][0])


    def test_collect_uses_single_bulk_request(self):
        collector, client = self.make_collector(
            ["GOOD", "SECOND"],
            {
                "GOOD": valid_response("GOOD"),
                "SECOND": valid_response("SECOND"),
            },
        )

        bulk_calls = []

        def fake_bulk(limit=500, symbol_filter=""):
            bulk_calls.append((limit, symbol_filter))
            return {
                "updatedAt": "2026-12-11T16:00:28Z",
                "returned": 2,
                "stocks": [
                    valid_response("GOOD")["stock"],
                    valid_response("SECOND")["stock"],
                ],
            }

        client.get_equity_stocks = fake_bulk
        result = collector.collect()

        self.assertEqual(bulk_calls, [(500, "")])
        self.assertEqual(client.calls, [])
        self.assertEqual(result["total_symbols"], 2)
        self.assertEqual(result["successful_quotes"], 2)
        self.assertEqual(
            [item.symbol for item in result["snapshots"]],
            ["GOOD", "SECOND"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
