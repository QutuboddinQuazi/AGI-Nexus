from datetime import datetime, timezone, timedelta

from app.market_intelligence.market_data import MarketSnapshot
from app.market_intelligence.data_quality import DataQualityChecker


def make_snapshot(**overrides):
    data = {
        "symbol": "RELIANCE",
        "timestamp": datetime.now(timezone.utc),
        "last_price": 100.0,
        "previous_close": 98.0,
        "volume": 1000,
        "source": "test",
        "data_mode": "sample",
    }
    data.update(overrides)
    return MarketSnapshot(**data)


def test_valid_snapshot():
    report = DataQualityChecker().evaluate_snapshot(make_snapshot())
    assert report.score == 100.0
    assert report.status == "good"
    assert not report.issues
    print("PASS: Valid snapshot")


def test_stale_timestamp():
    old_time = datetime.now(timezone.utc) - timedelta(seconds=120)
    report = DataQualityChecker().evaluate_snapshot(
        make_snapshot(timestamp=old_time)
    )
    assert "Data is stale" in report.issues
    print("PASS: Stale timestamp detected")


def test_future_timestamp():
    future_time = datetime.now(timezone.utc) + timedelta(seconds=60)
    report = DataQualityChecker().evaluate_snapshot(
        make_snapshot(timestamp=future_time)
    )
    assert "Timestamp is in the future" in report.issues
    print("PASS: Future timestamp detected")


def test_unknown_source():
    report = DataQualityChecker().evaluate_snapshot(
        make_snapshot(source="unknown")
    )
    assert "Source is unknown" in report.issues
    print("PASS: Unknown source detected")


def test_negative_volume():
    report = DataQualityChecker().evaluate_snapshot(
        make_snapshot(volume=-1)
    )
    assert report.status == "rejected"
    print("PASS: Negative volume rejected")


def test_invalid_price():
    report = DataQualityChecker().evaluate_snapshot(
        make_snapshot(last_price=-10)
    )
    assert report.status == "rejected"
    print("PASS: Invalid price rejected")


if __name__ == "__main__":
    tests = [
        test_valid_snapshot,
        test_stale_timestamp,
        test_future_timestamp,
        test_unknown_source,
        test_negative_volume,
        test_invalid_price,
    ]
    for test in tests:
        test()
    print("\nALL DATA QUALITY TESTS PASSED")
    print("TOTAL TESTS:", len(tests))
