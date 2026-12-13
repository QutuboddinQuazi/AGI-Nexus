from dataclasses import dataclass
from datetime import date
from typing import Optional


@dataclass
class EquityConstituent:
    symbol: str
    company_name: str
    sector: str
    index_name: str = "NIFTY 50"
    exchange: str = "NSE"
    isin: Optional[str] = None
    effective_from: Optional[date] = None
    effective_to: Optional[date] = None

    def validate(self):
        if not self.symbol.strip():
            raise ValueError("Symbol cannot be empty")

        if not self.company_name.strip():
            raise ValueError("Company name cannot be empty")

        if not self.sector.strip():
            raise ValueError("Sector cannot be empty")

        if self.exchange not in ("NSE", "BSE"):
            raise ValueError("Unsupported exchange")

        if (
            self.effective_from is not None
            and self.effective_to is not None
            and self.effective_to < self.effective_from
        ):
            raise ValueError("Invalid membership date range")

        return True


class UniverseRegistry:

    def __init__(self):
        self._constituents = []

    def add(self, constituent):
        constituent.validate()

        for existing in self._constituents:
            same_instrument = (
                existing.symbol == constituent.symbol
                and existing.index_name == constituent.index_name
                and existing.exchange == constituent.exchange
            )

            if not same_instrument:
                continue

            new_start = constituent.effective_from or date.min
            new_end = constituent.effective_to or date.max
            old_start = existing.effective_from or date.min
            old_end = existing.effective_to or date.max

            if new_start <= old_end and old_start <= new_end:
                raise ValueError(
                    "Overlapping membership record for "
                    + constituent.symbol
                )

        self._constituents.append(constituent)

    def get_constituents(self, index_name="NIFTY 50", as_of=None):
        as_of = as_of or date.today()

        return [
            item for item in self._constituents
            if item.index_name == index_name
            and (item.effective_from is None or item.effective_from <= as_of)
            and (item.effective_to is None or as_of <= item.effective_to)
        ]

    def get_by_sector(self, sector, index_name="NIFTY 50", as_of=None):
        return [
            item for item in self.get_constituents(index_name, as_of)
            if item.sector.casefold() == sector.casefold()
        ]

    def get_sectors(self, index_name="NIFTY 50", as_of=None):
        return sorted({
            item.sector
            for item in self.get_constituents(index_name, as_of)
        })

    def count(self, index_name="NIFTY 50", as_of=None):
        return len(self.get_constituents(index_name, as_of))

    def history(self, symbol, index_name="NIFTY 50"):
        return sorted(
            [
                item for item in self._constituents
                if item.symbol == symbol
                and item.index_name == index_name
            ],
            key=lambda item: item.effective_from or date.min
        )
