import asyncio
import json
import unittest
from unittest.mock import patch

from app.routes import market_routes


class FakeCollector:
    def collect(self):
        return {
            "source": "NSE MCP TEST",
            "index_name": "NIFTY 50",
            "total_symbols": 50,
            "successful_quotes": 0,
            "failed_quotes": 50,
            "data_mode_counts": {
                "live": 0, "delayed": 0, "historical": 0
            },
            "quality_counts": {
                "good": 0, "warning": 0, "rejected": 0
            },
            "quality_reports": [],
            "failures": [],
            "snapshots": [],
            "quote_metadata": {},
        }


class FakeFailingCollector:
    def collect(self):
        raise RuntimeError("Simulated NSE connection failure")


class MarketCollectAPITests(unittest.TestCase):

    def test_collection_success_response(self):
        async def run_test():
            with patch.object(
                market_routes, "NIFTY50DataCollector", FakeCollector
            ):
                response = await market_routes.market_collect(None)
                body = json.loads(response.body)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(body["status"], "success")
                self.assertFalse(body["trading_enabled"])
                self.assertFalse(body["data_source_connected"])

        asyncio.run(run_test())

    def test_collection_failure_response(self):
        async def run_test():
            with patch.object(
                market_routes,
                "NIFTY50DataCollector",
                FakeFailingCollector,
            ):
                response = await market_routes.market_collect(None)
                body = json.loads(response.body)

                self.assertEqual(response.status_code, 502)
                self.assertEqual(body["status"], "error")
                self.assertFalse(body["trading_enabled"])

        asyncio.run(run_test())


if __name__ == "__main__":
    unittest.main(verbosity=2)
