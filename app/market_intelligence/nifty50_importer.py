import argparse
import csv
from collections import Counter
from datetime import date
from pathlib import Path

from app.market_intelligence.universe import EquityConstituent, UniverseRegistry
from app.market_intelligence.universe_storage import UniverseStorage


CSV_PATH = Path("data/market_intelligence/nifty50_constituents.csv")
JSON_PATH = Path("data/market_intelligence/universe.json")

REQUIRED_COLUMNS = [
    "Company Name",
    "Industry",
    "Symbol",
    "Series",
    "ISIN Code",
]


def import_nifty50(effective_from, dry_run=False):
    if not CSV_PATH.is_file():
        raise FileNotFoundError(f"CSV not found: {CSV_PATH}")

    if not dry_run and JSON_PATH.exists():
        raise FileExistsError(
            f"{JSON_PATH} already exists. Refusing to overwrite it."
        )

    with CSV_PATH.open("r", encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)

        if reader.fieldnames != REQUIRED_COLUMNS:
            raise ValueError(
                f"Unexpected CSV columns: {reader.fieldnames}"
            )

        rows = list(reader)

    if len(rows) != 50:
        raise ValueError(f"Expected 50 records, found {len(rows)}")

    symbols = []
    isins = []
    registry = UniverseRegistry()

    for row_number, row in enumerate(rows, start=2):
        values = {
            key: (row.get(key) or "").strip()
            for key in REQUIRED_COLUMNS
        }

        if not all(values.values()):
            raise ValueError(f"Empty field found at CSV row {row_number}")

        if values["Series"] != "EQ":
            raise ValueError(
                f"Unexpected series at row {row_number}: {values['Series']}"
            )

        symbols.append(values["Symbol"].upper())
        isins.append(values["ISIN Code"].upper())

        constituent = EquityConstituent(
            symbol=values["Symbol"].upper(),
            company_name=values["Company Name"],
            sector=values["Industry"],
            index_name="NIFTY 50",
            exchange="NSE",
            isin=values["ISIN Code"].upper(),
            effective_from=effective_from,
        )

        registry.add(constituent)

    duplicate_symbols = [
        value for value, count in Counter(symbols).items() if count > 1
    ]
    duplicate_isins = [
        value for value, count in Counter(isins).items() if count > 1
    ]

    if duplicate_symbols:
        raise ValueError(f"Duplicate symbols: {duplicate_symbols}")

    if duplicate_isins:
        raise ValueError(f"Duplicate ISINs: {duplicate_isins}")

    if registry.count() != 50:
        raise ValueError("Universe Registry count validation failed")

    print("IMPORT VALIDATION: PASSED")
    print("Snapshot date:", effective_from)
    print("Index: NIFTY 50")
    print("Exchange: NSE")
    print("Total constituents:", registry.count())
    print("Unique symbols:", len(set(symbols)))
    print("Unique ISINs:", len(set(isins)))
    print("Sectors:", len(registry.get_sectors()))

    if dry_run:
        print("MODE: DRY RUN — no database file written")
        return

    UniverseStorage(str(JSON_PATH)).save(registry)
    print("MODE: IMPORT COMPLETE")
    print("Saved to:", JSON_PATH)


def main():
    parser = argparse.ArgumentParser(
        description="Import validated NIFTY 50 constituents."
    )
    parser.add_argument(
        "--effective-from",
        required=True,
        help="Snapshot effective date in YYYY-MM-DD format",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate without writing the database",
    )
    args = parser.parse_args()

    effective_from = date.fromisoformat(args.effective_from)
    import_nifty50(effective_from, args.dry_run)


if __name__ == "__main__":
    main()
