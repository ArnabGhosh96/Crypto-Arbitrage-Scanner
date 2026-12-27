from __future__ import annotations

import asyncio
from pathlib import Path

from fastapi import FastAPI, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .providers import TRACKED_ASSETS
from .scanner import Filters, ScannerService

BASE_DIR = Path(__file__).resolve().parent
static_dir = BASE_DIR / "static"
app = FastAPI(title="Options Cross Scanner", version="0.1.0")
app.mount("/static", StaticFiles(directory=static_dir), name="static")
scanner = ScannerService()


def parse_filters(
    assets: str = "BTC,ETH,XAUT",
    expiry: str | None = None,
    option_type: str = "all",
    sort: str = "net_edge",
    sort_order: str = "desc",
    min_diff: float = 0.0,
    min_percent: float = 0.0,
    min_price: float = 0.0,
    limit: int = 100,
) -> Filters:
    selected = {item.strip().upper() for item in assets.split(",") if item.strip()}
    selected = selected & TRACKED_ASSETS
    if not selected:
        selected = set(TRACKED_ASSETS)
    normalized_type = option_type.lower()
    if normalized_type not in {"all", "call", "put"}:
        normalized_type = "all"
    return Filters(
        assets=frozenset(selected),
        expiry=expiry or None,
        option_type=normalized_type,
        sort=sort,
        sort_order="asc" if sort_order.lower() == "asc" else "desc",
        min_diff=max(0.0, min_diff),
        min_percent=max(0.0, min_percent),
        min_price=max(0.0, min_price),
        limit=max(1, min(limit, 500)),
    )


@app.get("/", include_in_schema=False)
async def index() -> FileResponse:
    return FileResponse(static_dir / "index.html")


@app.get("/api/health")
async def health() -> dict[str, object]:
    return {"status": "ok", "service": "options-cross-scanner", "mode": "read-only"}


@app.get("/api/scanner")
async def scan(
    assets: str = Query("BTC,ETH,XAUT"),
    expiry: str | None = Query(None),
    option_type: str = Query("all"),
    sort: str = Query("net_edge"),
    sort_order: str = Query("desc"),
    min_diff: float = Query(0.0, ge=0),
    min_percent: float = Query(0.0, ge=0),
    min_price: float = Query(0.0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    refresh: bool = Query(False),
) -> dict[str, object]:
    filters = parse_filters(assets, expiry, option_type, sort, sort_order, min_diff, min_percent, min_price, limit)
    return await scanner.scan(filters, force=refresh)


@app.websocket("/ws/scanner")
async def stream_scanner(websocket: WebSocket) -> None:
    await websocket.accept()
    filters = parse_filters(
        assets=websocket.query_params.get("assets", "BTC,ETH,XAUT"),
        expiry=websocket.query_params.get("expiry") or None,
        option_type=websocket.query_params.get("option_type", "all"),
        sort=websocket.query_params.get("sort", "net_edge"),
        sort_order=websocket.query_params.get("sort_order", "desc"),
        min_diff=float(websocket.query_params.get("min_diff", 0)),
        min_percent=float(websocket.query_params.get("min_percent", 0)),
        min_price=float(websocket.query_params.get("min_price", 0)),
        limit=int(websocket.query_params.get("limit", 100)),
    )
    try:
        while True:
            await websocket.send_json(await scanner.scan(filters))
            await asyncio.sleep(10)
    except WebSocketDisconnect:
        return
