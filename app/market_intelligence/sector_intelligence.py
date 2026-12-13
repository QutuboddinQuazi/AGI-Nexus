from collections import defaultdict
from dataclasses import dataclass
from typing import Optional

from app.market_intelligence.market_data import MarketSnapshot
from app.market_intelligence.universe import UniverseRegistry


@dataclass
class StockPerformance:
    symbol: str
    company_name: str
    sector: str
    last_price: float
    previous_close: float
    change_percent: float
    volume: int


@dataclass
class SectorPerformance:
    sector: str
    stock_count: int
    average_change_percent: float
    total_volume: int
    top_stocks: list
    bottom_stocks: list


class SectorIntelligenceEngine:

    def __init__(self, universe: UniverseRegistry):
        self.universe = universe

    @staticmethod
    def calculate_change(last_price, previous_close):
        if previous_close is None or previous_close <= 0:
            raise ValueError("Previous close must be positive")

        if last_price <= 0:
            raise ValueError("Last price must be positive")

        return ((last_price - previous_close) / previous_close) * 100

    def analyze(
        self,
        snapshots: list[MarketSnapshot],
        as_of=None,
        index_name="NIFTY 50",
    ):
        constituents = self.universe.get_constituents(
            index_name=index_name,
            as_of=as_of,
        )

        constituent_map = {
            item.symbol: item for item in constituents
        }

        latest_by_symbol = {}
        rejected_snapshots = 0
        seen_symbols = set()
        rejected_symbols = set()
        missing_previous_close_symbols = set()

        for snapshot in snapshots:
            if snapshot.symbol not in constituent_map:
                continue

            seen_symbols.add(snapshot.symbol)

            current = latest_by_symbol.get(snapshot.symbol)

            if current is None or snapshot.timestamp > current.timestamp:
                latest_by_symbol[snapshot.symbol] = snapshot

        valid_latest_by_symbol = {}

        for symbol, snapshot in latest_by_symbol.items():
            try:
                snapshot.validate()
            except (ValueError, TypeError, AttributeError):
                rejected_snapshots += 1
                rejected_symbols.add(symbol)
                continue

            if snapshot.previous_close is None or snapshot.previous_close <= 0:
                missing_previous_close_symbols.add(symbol)
                continue

            valid_latest_by_symbol[symbol] = snapshot

        latest_by_symbol = valid_latest_by_symbol
        grouped = defaultdict(list)

        for symbol, snapshot in latest_by_symbol.items():
            constituent = constituent_map[symbol]

            change = self.calculate_change(
                snapshot.last_price,
                snapshot.previous_close,
            )

            stock = StockPerformance(
                symbol=symbol,
                company_name=constituent.company_name,
                sector=constituent.sector,
                last_price=snapshot.last_price,
                previous_close=snapshot.previous_close,
                change_percent=change,
                volume=snapshot.volume,
            )

            grouped[constituent.sector].append(stock)

        sector_results = []

        for sector, stocks in grouped.items():
            stocks.sort(
                key=lambda item: item.change_percent,
                reverse=True,
            )

            average_change = sum(
                item.change_percent for item in stocks
            ) / len(stocks)

            sector_results.append(
                SectorPerformance(
                    sector=sector,
                    stock_count=len(stocks),
                    average_change_percent=average_change,
                    total_volume=sum(item.volume for item in stocks),
                    top_stocks=stocks[:2],
                    bottom_stocks=list(reversed(stocks[-2:])),
                )
            )

        sector_results.sort(
            key=lambda item: item.average_change_percent,
            reverse=True,
        )

        sector_count = len(sector_results)

        if sector_count == 1:
            top_sectors = sector_results[:1]
            worst_sectors = []
        else:
            rank_limit = min(3, sector_count // 2)
            top_sectors = sector_results[:rank_limit]
            worst_sectors = (
                list(reversed(sector_results[-rank_limit:]))
                if rank_limit else []
            )

        return {
            "index_name": index_name,
            "total_constituents": len(constituents),
            "stocks_analyzed": sum(
                item.stock_count for item in sector_results
            ),
            "stocks_missing_data": (
                len(constituents) -
                sum(item.stock_count for item in sector_results)
            ),
            "stocks_without_snapshot": (
                len(constituent_map) - len(seen_symbols)
            ),
            "stocks_missing_previous_close": len(
                missing_previous_close_symbols
                - set(latest_by_symbol)
                - rejected_symbols
            ),
            "stocks_rejected_data": len(
                rejected_symbols - set(latest_by_symbol)
            ),
            "snapshots_rejected": rejected_snapshots,
            "sectors_analyzed": len(sector_results),
            "top_sectors": top_sectors,
            "worst_sectors": worst_sectors,
            "all_sectors": sector_results,
        }
