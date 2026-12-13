import asyncio
from dataclasses import asdict
from datetime import datetime

from starlette.responses import JSONResponse

from app.market_intelligence.market_data import MarketSnapshot
from app.market_intelligence.sector_intelligence import SectorIntelligenceEngine
from app.market_intelligence.universe_storage import UniverseStorage
from app.market_intelligence.nifty50_data_collector import NIFTY50DataCollector


async def market_health(request):
    return JSONResponse({
        "module": "Market Intelligence",
        "status": "ready",
        "data_source": "not_connected",
        "trading_enabled": False
    })


async def market_universe(request):
    try:
        registry = UniverseStorage().load()
        constituents = registry.get_constituents("NIFTY 50")
        sectors = registry.get_sectors("NIFTY 50")

        return JSONResponse({
            "status": "success",
            "index": "NIFTY 50",
            "total_constituents": len(constituents),
            "total_sectors": len(sectors),
            "constituents": [
                {
                    "symbol": item.symbol,
                    "company_name": item.company_name,
                    "sector": item.sector,
                    "exchange": item.exchange
                }
                for item in constituents
            ]
        })

    except Exception:
        return JSONResponse({
            "status": "error",
            "message": "Unable to load market universe"
        }, status_code=500)


async def market_sectors(request):
    try:
        registry = UniverseStorage().load()
        sectors = registry.get_sectors("NIFTY 50")
        sector_data = []

        for sector in sectors:
            stocks = registry.get_by_sector(sector, "NIFTY 50")
            sector_data.append({
                "sector": sector,
                "stock_count": len(stocks),
                "stocks": [item.symbol for item in stocks]
            })

        return JSONResponse({
            "status": "success",
            "index": "NIFTY 50",
            "total_sectors": len(sector_data),
            "sectors": sector_data
        })

    except Exception:
        return JSONResponse({
            "status": "error",
            "message": "Unable to load sector information"
        }, status_code=500)


async def market_sector_analysis(request):
    try:
        payload = await request.json()
    except Exception:
        return JSONResponse({
            "status": "error",
            "message": "Invalid JSON request body"
        }, status_code=400)

    if not isinstance(payload, dict):
        return JSONResponse({
            "status": "error",
            "message": "Request body must be a JSON object"
        }, status_code=400)

    snapshots_data = payload.get("snapshots")

    if not isinstance(snapshots_data, list):
        return JSONResponse({
            "status": "error",
            "message": "'snapshots' must be a list"
        }, status_code=400)

    snapshots = []

    for item in snapshots_data:
        if not isinstance(item, dict):
            return JSONResponse({
                "status": "error",
                "message": "Every snapshot must be a JSON object"
            }, status_code=400)

        if not all(key in item for key in ("symbol", "timestamp", "last_price")):
            return JSONResponse({
                "status": "error",
                "message": "Each snapshot requires symbol, timestamp and last_price"
            }, status_code=400)

        timestamp_value = item["timestamp"]

        if not isinstance(timestamp_value, str):
            return JSONResponse({
                "status": "error",
                "message": "Timestamp must be an ISO-8601 string"
            }, status_code=400)

        try:
            timestamp = datetime.fromisoformat(
                timestamp_value.replace("Z", "+00:00")
            )
        except ValueError:
            return JSONResponse({
                "status": "error",
                "message": "Invalid ISO-8601 timestamp"
            }, status_code=400)

        if timestamp.tzinfo is None:
            return JSONResponse({
                "status": "error",
                "message": "Timestamp must include a timezone"
            }, status_code=400)

        snapshot_data = dict(item)
        snapshot_data["timestamp"] = timestamp

        try:
            snapshots.append(MarketSnapshot(**snapshot_data))
        except (TypeError, ValueError):
            return JSONResponse({
                "status": "error",
                "message": "Invalid snapshot fields"
            }, status_code=400)

    try:
        registry = UniverseStorage().load()
        engine = SectorIntelligenceEngine(registry)
        result = engine.analyze(snapshots)

        analysis = dict(result)

        for field in ("top_sectors", "worst_sectors", "all_sectors"):
            analysis[field] = [
                asdict(sector) for sector in result[field]
            ]

        return JSONResponse({
            "status": "success",
            "analysis": analysis,
            "data_mode": "supplied_snapshots",
            "live_data_connected": False,
            "trading_enabled": False
        })

    except Exception:
        return JSONResponse({
            "status": "error",
            "message": "Unable to process sector analysis request"
        }, status_code=500)



async def market_collect(request):
    try:
        collector = NIFTY50DataCollector()
        collection = await asyncio.to_thread(collector.collect)

        snapshots = collection["snapshots"]
        registry = UniverseStorage().load()
        engine = SectorIntelligenceEngine(registry)
        result = engine.analyze(snapshots)

        analysis = dict(result)
        for field in ("top_sectors", "worst_sectors", "all_sectors"):
            analysis[field] = [
                asdict(sector) for sector in result[field]
            ]

        serialized_snapshots = []
        for snapshot in snapshots:
            item = asdict(snapshot)
            item["timestamp"] = snapshot.timestamp.isoformat()
            serialized_snapshots.append(item)

        return JSONResponse({
            "status": "success",
            "source": collection["source"],
            "index_name": collection["index_name"],
            "total_symbols": collection["total_symbols"],
            "successful_quotes": collection["successful_quotes"],
            "failed_quotes": collection["failed_quotes"],
            "data_mode_counts": collection["data_mode_counts"],
            "quality_counts": collection["quality_counts"],
            "quality_reports": collection["quality_reports"],
            "failures": collection["failures"],
            "snapshots": serialized_snapshots,
            "analysis": analysis,
            "data_source_connected": collection["successful_quotes"] > 0,
            "live_data_connected": (
                collection["data_mode_counts"]["live"] > 0
            ),
            "trading_enabled": False,
        })

    except Exception as exc:
        return JSONResponse({
            "status": "error",
            "message": "Market data collection or analysis failed",
            "error": str(exc),
            "trading_enabled": False,
        }, status_code=502)
