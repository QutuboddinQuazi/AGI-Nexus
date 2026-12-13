from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Literal


DataMode = Literal["live", "delayed", "historical", "sample"]


def utc_now():
    return datetime.now(timezone.utc)


@dataclass
class Instrument:
    symbol: str
    name: str
    exchange: str = "NSE"
    sector: Optional[str] = None
    instrument_type: str = "EQUITY"
    isin: Optional[str] = None

    def validate(self):
        if not self.symbol.strip():
            raise ValueError("Instrument symbol cannot be empty")

        if self.exchange not in ("NSE", "BSE"):
            raise ValueError("Unsupported exchange")

        return True


@dataclass
class MarketSnapshot:
    symbol: str
    timestamp: datetime
    last_price: float
    open_price: Optional[float] = None
    high_price: Optional[float] = None
    low_price: Optional[float] = None
    previous_close: Optional[float] = None
    volume: int = 0
    turnover: Optional[float] = None
    vwap: Optional[float] = None
    bid_price: Optional[float] = None
    ask_price: Optional[float] = None
    source: str = "unknown"
    data_mode: DataMode = "sample"

    def validate(self):
        if not self.symbol.strip():
            raise ValueError("Symbol cannot be empty")

        if self.last_price <= 0:
            raise ValueError("Last price must be positive")

        if self.volume < 0:
            raise ValueError("Volume cannot be negative")

        if self.timestamp.tzinfo is None:
            raise ValueError("Timestamp must include timezone")

        if self.high_price is not None and self.low_price is not None:
            if self.high_price < self.low_price:
                raise ValueError("High price cannot be below low price")

        if self.bid_price is not None and self.ask_price is not None:
            if self.bid_price > self.ask_price:
                raise ValueError("Bid price cannot exceed ask price")

        return True


@dataclass
class TradeTick:
    symbol: str
    timestamp: datetime
    price: float
    quantity: int
    trade_id: Optional[str] = None
    source: str = "unknown"

    def validate(self):
        if not self.symbol.strip():
            raise ValueError("Symbol cannot be empty")

        if self.price <= 0:
            raise ValueError("Trade price must be positive")

        if self.quantity <= 0:
            raise ValueError("Trade quantity must be positive")

        if self.timestamp.tzinfo is None:
            raise ValueError("Tick timestamp must include timezone")

        return True


@dataclass
class OrderBookLevel:
    price: float
    quantity: int
    orders: Optional[int] = None

    def validate(self):
        if self.price <= 0 or self.quantity < 0:
            raise ValueError("Invalid order book level")

        return True


@dataclass
class OrderBookSnapshot:
    symbol: str
    timestamp: datetime
    bids: list[OrderBookLevel] = field(default_factory=list)
    asks: list[OrderBookLevel] = field(default_factory=list)
    source: str = "unknown"

    def validate(self):
        if not self.symbol.strip():
            raise ValueError("Symbol cannot be empty")

        if self.timestamp.tzinfo is None:
            raise ValueError("Order book timestamp must include timezone")

        for level in self.bids + self.asks:
            level.validate()

        if len(self.bids) > 1:
            if any(
                self.bids[i].price < self.bids[i + 1].price
                for i in range(len(self.bids) - 1)
            ):
                raise ValueError("Bid levels must be descending")

        if len(self.asks) > 1:
            if any(
                self.asks[i].price > self.asks[i + 1].price
                for i in range(len(self.asks) - 1)
            ):
                raise ValueError("Ask levels must be ascending")

        return True
