import json
import os
import tempfile

from datetime import date
from pathlib import Path

from app.market_intelligence.universe import (
    EquityConstituent,
    UniverseRegistry
)


class UniverseStorage:

    def __init__(self, file_path="data/market_intelligence/universe.json"):
        self.file_path = Path(file_path)

    def save(self, registry):
        self.file_path.parent.mkdir(parents=True, exist_ok=True)

        records = []

        for item in registry._constituents:
            records.append({
                "symbol": item.symbol,
                "company_name": item.company_name,
                "sector": item.sector,
                "index_name": item.index_name,
                "exchange": item.exchange,
                "isin": item.isin,
                "effective_from": (
                    item.effective_from.isoformat()
                    if item.effective_from else None
                ),
                "effective_to": (
                    item.effective_to.isoformat()
                    if item.effective_to else None
                )
            })

        payload = {
            "schema_version": 1,
            "constituents": records
        }

        temp_path = None

        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=str(self.file_path.parent),
                delete=False
            ) as file:
                temp_path = file.name
                json.dump(payload, file, indent=2, ensure_ascii=False)
                file.flush()
                os.fsync(file.fileno())

            os.replace(temp_path, self.file_path)
            temp_path = None

        finally:
            if temp_path and os.path.exists(temp_path):
                os.unlink(temp_path)

    def load(self):
        if not self.file_path.exists():
            return UniverseRegistry()

        with self.file_path.open("r", encoding="utf-8") as file:
            payload = json.load(file)

        if not isinstance(payload, dict):
            raise ValueError("Invalid universe storage format")

        if payload.get("schema_version") != 1:
            raise ValueError("Unsupported universe schema version")

        records = payload.get("constituents")

        if not isinstance(records, list):
            raise ValueError("Invalid constituents data")

        registry = UniverseRegistry()

        for record in records:
            if not isinstance(record, dict):
                raise ValueError("Invalid constituent record")

            item = EquityConstituent(
                symbol=record["symbol"],
                company_name=record["company_name"],
                sector=record["sector"],
                index_name=record.get("index_name", "NIFTY 50"),
                exchange=record.get("exchange", "NSE"),
                isin=record.get("isin"),
                effective_from=(
                    date.fromisoformat(record["effective_from"])
                    if record.get("effective_from") else None
                ),
                effective_to=(
                    date.fromisoformat(record["effective_to"])
                    if record.get("effective_to") else None
                )
            )

            registry.add(item)

        return registry
