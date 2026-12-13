from datetime import datetime, timedelta, timezone

from app.market_intelligence.market_data import MarketSnapshot
from app.market_intelligence.sector_intelligence import SectorIntelligenceEngine
from app.market_intelligence.universe_storage import UniverseStorage


def make_snapshot(symbol, price, previous_close=100, minutes_ago=0):
    return MarketSnapshot(
        symbol=symbol,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=minutes_ago),
        last_price=price,
        open_price=100,
        high_price=max(price, 100),
        low_price=min(price, 100),
        previous_close=previous_close,
        volume=1000,
        source="regression_test",
        data_mode="sample",
    )


def load_engine():
    universe = UniverseStorage().load()
    engine = SectorIntelligenceEngine(universe)
    constituents = universe.get_constituents("NIFTY 50")
    return engine, constituents


def test_calculate_change():
    assert SectorIntelligenceEngine.calculate_change(110, 100) == 10
    assert SectorIntelligenceEngine.calculate_change(90, 100) == -10
    assert SectorIntelligenceEngine.calculate_change(100, 100) == 0

    try:
        SectorIntelligenceEngine.calculate_change(100, 0)
    except ValueError:
        pass
    else:
        raise AssertionError("Zero previous close was not rejected")

    print("PASS: Percentage calculation and validation")


def test_empty_snapshots():
    engine, constituents = load_engine()
    result = engine.analyze([])

    assert result["total_constituents"] == 50
    assert result["stocks_analyzed"] == 0
    assert result["stocks_without_snapshot"] == 50
    assert result["stocks_missing_data"] == 50
    assert result["sectors_analyzed"] == 0

    print("PASS: Empty snapshot handling")


def test_single_stock_analysis():
    engine, constituents = load_engine()
    item = constituents[0]

    result = engine.analyze([
        make_snapshot(item.symbol, 110)
    ])

    assert result["stocks_analyzed"] == 1
    assert result["sectors_analyzed"] == 1
    assert result["all_sectors"][0].stock_count == 1
    assert result["all_sectors"][0].average_change_percent == 10

    print("PASS: Single stock analysis")


def test_latest_snapshot_selection():
    engine, constituents = load_engine()
    item = constituents[0]

    result = engine.analyze([
        make_snapshot(item.symbol, 110, minutes_ago=5),
        make_snapshot(item.symbol, 90, minutes_ago=0),
    ])

    stock = result["all_sectors"][0].top_stocks[0]

    assert stock.last_price == 90
    assert stock.change_percent == -10
    assert result["stocks_analyzed"] == 1

    print("PASS: Latest snapshot selection")


def test_no_fallback_to_old_snapshot():
    engine, constituents = load_engine()
    item = constituents[0]

    result = engine.analyze([
        make_snapshot(item.symbol, 110, previous_close=100, minutes_ago=5),
        make_snapshot(item.symbol, 90, previous_close=None, minutes_ago=0),
    ])

    assert result["stocks_analyzed"] == 0
    assert result["stocks_missing_previous_close"] == 1
    assert result["stocks_without_snapshot"] == 49

    print("PASS: No fallback to older snapshot")


def test_invalid_snapshot_rejection():
    engine, constituents = load_engine()
    item = constituents[0]

    result = engine.analyze([
        make_snapshot(item.symbol, -10)
    ])

    assert result["stocks_analyzed"] == 0
    assert result["snapshots_rejected"] == 1
    assert result["stocks_rejected_data"] == 1

    print("PASS: Invalid snapshot rejection")


def test_outside_universe_ignored():
    engine, constituents = load_engine()

    result = engine.analyze([
        make_snapshot("NOT_A_NIFTY50_STOCK", 110)
    ])

    assert result["stocks_analyzed"] == 0
    assert result["stocks_without_snapshot"] == 50
    assert result["snapshots_rejected"] == 0

    print("PASS: Outside-universe symbol ignored")


def test_top_and_worst_sectors_do_not_overlap():
    engine, constituents = load_engine()

    selected = []
    used_sectors = set()

    for item in constituents:
        if item.sector not in used_sectors:
            selected.append(item)
            used_sectors.add(item.sector)

        if len(selected) == 5:
            break

    changes = [5, 3, 1, -2, -4]
    snapshots = [
        make_snapshot(item.symbol, 100 + change)
        for item, change in zip(selected, changes)
    ]

    result = engine.analyze(snapshots)

    top = {item.sector for item in result["top_sectors"]}
    worst = {item.sector for item in result["worst_sectors"]}

    assert len(top) == 2
    assert len(worst) == 2
    assert top.isdisjoint(worst)

    print("PASS: Top and worst sector ranking")



def test_sector_stock_ranking_and_aggregates():
    universe = UniverseStorage().load()
    engine = SectorIntelligenceEngine(universe)
    stocks = universe.get_by_sector("Financial Services", "NIFTY 50")

    changes = [5, 4, 3, 2, 1, 0, -1, -2, -3, -4, -5, -6]
    now = datetime.now(timezone.utc)

    snapshots = [
        MarketSnapshot(
            symbol=stock.symbol,
            timestamp=now + timedelta(seconds=i),
            last_price=100 + change,
            previous_close=100,
            volume=(i + 1) * 1000,
            source="regression_test",
            data_mode="sample",
        )
        for i, (stock, change) in enumerate(zip(stocks, changes))
    ]

    result = engine.analyze(snapshots)
    sector = next(
        item for item in result["all_sectors"]
        if item.sector == "Financial Services"
    )

    assert sector.stock_count == 12
    assert sector.average_change_percent == -0.5
    assert sector.total_volume == 78000
    assert [(x.symbol, x.change_percent) for x in sector.top_stocks] == [
        (stocks[0].symbol, 5.0),
        (stocks[1].symbol, 4.0),
    ]
    assert [(x.symbol, x.change_percent) for x in sector.bottom_stocks] == [
        (stocks[11].symbol, -6.0),
        (stocks[10].symbol, -5.0),
    ]

    print("PASS: Sector stock ranking and aggregate calculations")

def run_all():
    tests = [
        test_calculate_change,
        test_empty_snapshots,
        test_single_stock_analysis,
        test_latest_snapshot_selection,
        test_no_fallback_to_old_snapshot,
        test_invalid_snapshot_rejection,
        test_outside_universe_ignored,
        test_top_and_worst_sectors_do_not_overlap,
        test_sector_stock_ranking_and_aggregates,
    ]

    for test in tests:
        test()

    print("\nALL SECTOR INTELLIGENCE REGRESSION TESTS PASSED")
    print("TOTAL TESTS:", len(tests))


if __name__ == "__main__":
    run_all()
