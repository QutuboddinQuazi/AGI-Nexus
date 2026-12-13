from dataclasses import dataclass
from datetime import datetime, timezone
from math import isfinite
from typing import Optional


@dataclass
class DataSourceStatus:
    source: str
    connected: bool
    data_mode: str
    last_received: Optional[datetime] = None
    latency_ms: Optional[float] = None
    error: Optional[str] = None

    def validate(self):
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("Source name cannot be empty")

        if self.data_mode not in (
            "live", "delayed", "historical", "sample"
        ):
            raise ValueError("Invalid data mode")

        if self.latency_ms is not None:
            if (
                isinstance(self.latency_ms, bool)
                or not isinstance(self.latency_ms, (int, float))
                or not isfinite(self.latency_ms)
                or self.latency_ms < 0
            ):
                raise ValueError("Invalid latency")

        if self.last_received is not None:
            if not isinstance(self.last_received, datetime):
                raise ValueError("Invalid last received timestamp")
            if self.last_received.tzinfo is None:
                raise ValueError("Last received timestamp must include timezone")

        return True


@dataclass
class DataQualityReport:
    symbol: str
    source: str
    score: float
    status: str
    issues: list
    checked_at: datetime


class DataQualityChecker:

    def __init__(self, max_age_seconds=60):
        if (
            isinstance(max_age_seconds, bool)
            or not isinstance(max_age_seconds, (int, float))
            or not isfinite(max_age_seconds)
            or max_age_seconds <= 0
        ):
            raise ValueError("max_age_seconds must be a positive finite number")

        self.max_age_seconds = max_age_seconds

    def check_timestamp(self, timestamp):
        if not isinstance(timestamp, datetime):
            return False, "Invalid timestamp"

        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            return False, "Timezone missing"

        now = datetime.now(timezone.utc)
        age = (now - timestamp.astimezone(timezone.utc)).total_seconds()

        if age < -5:
            return False, "Timestamp is in the future"

        if age > self.max_age_seconds:
            return False, "Data is stale"

        return True, None

    def evaluate_snapshot(self, snapshot):
        issues = []
        score = 100.0

        if not hasattr(snapshot, "validate"):
            issues.append("Snapshot validation method is missing")
            return self._report(snapshot, score - 100, issues)

        try:
            snapshot.validate()
        except (ValueError, TypeError, AttributeError) as error:
            issues.append(f"Snapshot validation failed: {error}")
            return self._report(snapshot, score - 100, issues)

        timestamp_ok, timestamp_issue = self.check_timestamp(
            snapshot.timestamp
        )

        if not timestamp_ok:
            issues.append(timestamp_issue)
            score -= 30

        if not isinstance(snapshot.source, str) or not snapshot.source.strip():
            issues.append("Source is missing")
            score -= 15
        elif snapshot.source == "unknown":
            issues.append("Source is unknown")
            score -= 15

        if (
            isinstance(snapshot.volume, bool)
            or not isinstance(snapshot.volume, int)
            or snapshot.volume < 0
        ):
            issues.append("Invalid volume")
            score -= 20

        if (
            isinstance(snapshot.last_price, bool)
            or not isinstance(snapshot.last_price, (int, float))
            or not isfinite(snapshot.last_price)
            or snapshot.last_price <= 0
        ):
            issues.append("Invalid last price")
            score -= 60

        score = max(0.0, min(100.0, score))

        return self._report(snapshot, score, issues)

    @staticmethod
    def _report(snapshot, score, issues):
        score = max(0.0, min(100.0, score))

        if score >= 90:
            status = "good"
        elif score >= 60:
            status = "warning"
        else:
            status = "rejected"

        symbol = getattr(snapshot, "symbol", "unknown")
        source = getattr(snapshot, "source", "unknown")

        if not isinstance(symbol, str):
            symbol = "unknown"
        if not isinstance(source, str):
            source = "unknown"

        return DataQualityReport(
            symbol=symbol,
            source=source,
            score=score,
            status=status,
            issues=issues,
            checked_at=datetime.now(timezone.utc)
        )
