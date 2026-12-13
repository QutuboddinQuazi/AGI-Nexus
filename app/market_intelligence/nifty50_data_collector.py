import csv
import time
from datetime import datetime, time as datetime_time, timezone, timedelta
from math import isfinite
from pathlib import Path

from app.market_intelligence.market_data import MarketSnapshot
from app.market_intelligence.nse_mcp_client import NSEMCPClient
from app.market_intelligence.data_quality import DataQualityChecker


IST = timezone(timedelta(hours=5, minutes=30), name="IST")


class NIFTY50DataCollector:
    def __init__(
        self,
        client=None,
        delay_seconds=1.0,
        quality_checker=None,
    ):
        self.client = client if client is not None else NSEMCPClient()
        self.delay_seconds = max(0.0, delay_seconds)
        self.quality_checker = (
            quality_checker
            if quality_checker is not None
            else DataQualityChecker()
        )

        self.csv_path = (
            Path(__file__).resolve().parents[2]
            / "data"
            / "market_intelligence"
            / "nifty50_constituents.csv"
        )

    def load_symbols(self):
        if not self.csv_path.exists():
            raise FileNotFoundError(
                f"NIFTY 50 constituents file not found: {self.csv_path}"
            )

        with self.csv_path.open(
            "r", newline="", encoding="utf-8-sig"
        ) as file:
            reader = csv.DictReader(file)

            if not reader.fieldnames or "Symbol" not in reader.fieldnames:
                raise ValueError("CSV must contain a Symbol column")

            symbols = []
            seen = set()

            for row in reader:
                symbol = (row.get("Symbol") or "").strip().upper()
                if symbol and symbol not in seen:
                    symbols.append(symbol)
                    seen.add(symbol)

        if not symbols:
            raise ValueError("No NIFTY 50 symbols found in CSV")

        return symbols

    @staticmethod
    def _number(value, field_name):
        if value is None or value == "":
            raise ValueError(f"Missing NSE field: {field_name}")

        if isinstance(value, bool):
            raise ValueError(f"Invalid NSE field {field_name}: {value}")

        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"Invalid NSE field {field_name}: {value}"
            ) from exc

        if not isfinite(number):
            raise ValueError(f"Invalid NSE field {field_name}: {value}")

        return number

    @staticmethod
    def _classify_data(timestamp):
        now = datetime.now(IST)
        age_seconds = (now - timestamp).total_seconds()

        market_open = datetime_time(9, 15)
        market_close = datetime_time(15, 30)

        in_market_hours = (
            now.weekday() < 5
            and market_open <= now.time() <= market_close
        )

        if in_market_hours and -30 <= age_seconds <= 120:
            return "live"

        if in_market_hours and 120 < age_seconds <= 300:
            return "delayed"

        return "historical"

    def _convert_quote(self, symbol, response):
        if not isinstance(response, dict):
            raise ValueError("NSE response must be an object")

        stock = response.get("stock")
        if not isinstance(stock, dict):
            raise ValueError("NSE response does not contain stock data")

        returned_symbol = (stock.get("symbol") or "").strip().upper()
        if returned_symbol != symbol:
            raise ValueError(
                f"Symbol mismatch: requested {symbol}, received {returned_symbol}"
            )

        raw_timestamp = stock.get("latestTimestamp")
        if not raw_timestamp:
            raise ValueError("NSE quote has no latestTimestamp")

        try:
            timestamp = datetime.strptime(
                raw_timestamp, "%Y-%m-%d %H:%M:%S"
            ).replace(tzinfo=IST)
        except (TypeError, ValueError) as exc:
            raise ValueError("NSE quote has an invalid latestTimestamp") from exc

        data_mode = self._classify_data(timestamp)

        raw_volume = self._number(stock.get("volume"), "volume")
        if not raw_volume.is_integer():
            raise ValueError("NSE volume must be a whole number")
        volume = int(raw_volume)

        snapshot = MarketSnapshot(
            symbol=symbol,
            timestamp=timestamp,
            last_price=self._number(
                stock.get("lastTradedPrice"), "lastTradedPrice"
            ),
            open_price=self._number(stock.get("openPrice"), "openPrice"),
            high_price=self._number(stock.get("highPrice"), "highPrice"),
            low_price=self._number(stock.get("lowPrice"), "lowPrice"),
            previous_close=self._number(
                stock.get("preClosePrice"), "preClosePrice"
            ),
            volume=volume,
            source="NSE MCP",
            data_mode=data_mode,
        )

        snapshot.validate()

        metadata = {
            "series": stock.get("series"),
            "updated_at": response.get("updatedAt"),
            "latest_timestamp": raw_timestamp,
            "data_mode": data_mode,
        }

        return snapshot, metadata

    @staticmethod
    def _serialize_quality_report(report):
        checked_at = getattr(report, "checked_at", None)

        return {
            "symbol": report.symbol,
            "source": report.source,
            "score": report.score,
            "status": report.status,
            "issues": list(report.issues),
            "checked_at": (
                checked_at.isoformat()
                if hasattr(checked_at, "isoformat")
                else None
            ),
        }

    def collect(self):
        symbols = self.load_symbols()

        snapshots = []
        failures = []
        quote_metadata = {}
        quality_reports = []

        quality_counts = {
            "good": 0,
            "warning": 0,
            "rejected": 0,
        }

        bulk_quotes = None

        if hasattr(self.client, "get_equity_stocks"):
            try:
                bulk_response = self.client.get_equity_stocks(limit=500)
                if not isinstance(bulk_response, dict):
                    raise ValueError("Invalid bulk response format")

                records = bulk_response.get("stocks")
                if not isinstance(records, list):
                    raise ValueError("Bulk response missing stocks list")

                updated_at = bulk_response.get("updatedAt")
                bulk_quotes = {}

                for record in records:
                    if not isinstance(record, dict):
                        continue
                    symbol_key = str(record.get("symbol", "")).strip().upper()
                    if symbol_key and symbol_key not in bulk_quotes:
                        bulk_quotes[symbol_key] = {
                            "updatedAt": updated_at,
                            "stock": record,
                        }

            except Exception:
                bulk_quotes = None

        for index, symbol in enumerate(symbols):
            try:
                if bulk_quotes is not None:
                    response = bulk_quotes.get(symbol)
                    if response is None:
                        raise ValueError(
                            f"Symbol {symbol} missing from NSE bulk response"
                        )
                else:
                    if index > 0 and self.delay_seconds:
                        time.sleep(self.delay_seconds)
                    response = self.client.get_stock_quote(symbol)

                snapshot, metadata = self._convert_quote(symbol, response)

                report = self.quality_checker.evaluate_snapshot(snapshot)
                if report.status not in quality_counts:
                    raise ValueError(
                        f"Unknown data quality status: {report.status}"
                    )

                quality_counts[report.status] += 1
                serialized_report = self._serialize_quality_report(report)
                quality_reports.append(serialized_report)

                metadata["quality_status"] = report.status
                metadata["quality_score"] = report.score
                metadata["quality_issues"] = list(report.issues)
                quote_metadata[symbol] = metadata

                if report.status == "rejected":
                    failures.append({
                        "symbol": symbol,
                        "error": "Snapshot rejected by Data Quality Engine",
                        "quality_report": serialized_report,
                    })
                    continue

                snapshots.append(snapshot)

            except Exception as exc:
                failures.append({
                    "symbol": symbol,
                    "error": str(exc),
                })

        mode_counts = {
            "live": 0,
            "delayed": 0,
            "historical": 0,
        }

        for snapshot in snapshots:
            mode_counts[snapshot.data_mode] += 1

        return {
            "source": "NSE MCP",
            "index_name": "NIFTY 50",
            "total_symbols": len(symbols),
            "successful_quotes": len(snapshots),
            "failed_quotes": len(failures),
            "data_mode_counts": mode_counts,
            "snapshots": snapshots,
            "failures": failures,
            "quote_metadata": quote_metadata,
            "quality_counts": quality_counts,
            "quality_reports": quality_reports,
        }
