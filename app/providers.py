from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx

from .models import Instrument, ProviderPayload, Quote

DELTA_API = "https://api.india.delta.exchange/v2"
BYBIT_API = "https://api.bybit.com/v5/market"
TRACKED_ASSETS = {"BTC", "ETH", "XAUT"}


def now_ms() -> int:
    return int(datetime.now(UTC).timestamp() * 1000)


def as_float(value: Any) -> float | None:
    if value in (None, "", "null"):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def iso_to_ms(value: Any) -> int | None:
    if not value:
        return None
    try:
        return int(datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp() * 1000)
    except ValueError:
        return None


def expiry_date(expiry_ms: int) -> str:
    return datetime.fromtimestamp(expiry_ms / 1000, UTC).date().isoformat()


def normalize_timestamp(value: Any) -> int | None:
    numeric = as_float(value)
    if numeric is None:
        return None
    # Delta currently emits ticker timestamps in microseconds; Bybit uses milliseconds.
    if numeric > 10_000_000_000_000:
        numeric /= 1000
    if numeric < 1_000_000_000_000:
        return None
    return int(numeric)


async def _json(client: httpx.AsyncClient, url: str, params: dict[str, Any]) -> dict[str, Any]:
    response = await client.get(url, params=params)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError("Exchange returned a non-object JSON payload")
    return payload


async def fetch_delta(client: httpx.AsyncClient, assets: set[str]) -> ProviderPayload:
    fetched_at = now_ms()
    products: list[dict[str, Any]] = []
    after: str | None = None
    try:
        # Product discovery is paginated; do not assume the first response contains all options.
        for _ in range(20):
            params: dict[str, Any] = {
                "contract_types": "call_options,put_options",
                "states": "live",
                "page_size": 200,
            }
            if after:
                params["after"] = after
            page = await _json(client, f"{DELTA_API}/products", params)
            rows = page.get("result", [])
            if not isinstance(rows, list) or not rows:
                break
            products.extend(row for row in rows if isinstance(row, dict))
            next_after = (page.get("meta") or {}).get("after")
            if not next_after or next_after == after:
                break
            after = str(next_after)

        instruments: list[Instrument] = []
        for product in products:
            asset = str((product.get("underlying_asset") or {}).get("symbol", "")).upper()
            kind = product.get("contract_type")
            expiry_ms = iso_to_ms(product.get("settlement_time"))
            strike = as_float(product.get("strike_price"))
            if asset not in assets or kind not in {"call_options", "put_options"} or expiry_ms is None or strike is None:
                continue
            instruments.append(
                Instrument(
                    exchange="delta",
                    symbol=str(product["symbol"]),
                    asset=asset,
                    expiry_ms=expiry_ms,
                    expiry_date=expiry_date(expiry_ms),
                    strike=strike,
                    side="call" if kind == "call_options" else "put",
                    quote_currency=str((product.get("quoting_asset") or {}).get("symbol", "")),
                    settlement_currency=str((product.get("settling_asset") or {}).get("symbol", "")),
                    contract_size=as_float(product.get("contract_value")),
                )
            )

        ticker_data = await _json(
            client,
            f"{DELTA_API}/tickers",
            {"contract_types": "call_options,put_options"},
        )
        tickers = ticker_data.get("result", [])
        requested_symbols = {instrument.symbol for instrument in instruments}
        quotes: dict[str, Quote] = {}
        for ticker in tickers if isinstance(tickers, list) else []:
            if not isinstance(ticker, dict) or ticker.get("symbol") not in requested_symbols:
                continue
            book = ticker.get("quotes") or {}
            symbol = str(ticker["symbol"])
            greeks = ticker.get("greeks") or {}
            quotes[symbol] = Quote(
                exchange="delta",
                symbol=symbol,
                bid=as_float(book.get("best_bid")),
                ask=as_float(book.get("best_ask")),
                bid_size=as_float(book.get("bid_size")),
                ask_size=as_float(book.get("ask_size")),
                mark=as_float(ticker.get("mark_price")),
                last=as_float(ticker.get("close")),
                iv=as_float(book.get("mark_iv") or ticker.get("mark_vol")),
                delta=as_float(greeks.get("delta")),
                open_interest=as_float(ticker.get("oi_contracts")),
                quote_at_ms=normalize_timestamp(ticker.get("timestamp")),
            )
        return ProviderPayload("delta", instruments, quotes, fetched_at)
    except Exception as exc:  # keep the other venue usable if one public API is unavailable
        return ProviderPayload("delta", [], {}, fetched_at, str(exc))


async def fetch_bybit(client: httpx.AsyncClient, assets: set[str]) -> ProviderPayload:
    fetched_at = now_ms()
    instruments: list[Instrument] = []
    quotes: dict[str, Quote] = {}
    failures: list[str] = []
    for asset in sorted(assets):
        try:
            cursor: str | None = None
            instrument_rows: list[dict[str, Any]] = []
            for _ in range(20):
                params: dict[str, Any] = {"category": "option", "baseCoin": asset, "limit": 1000}
                if cursor:
                    params["cursor"] = cursor
                page = await _json(client, f"{BYBIT_API}/instruments-info", params)
                if page.get("retCode") != 0:
                    raise ValueError(page.get("retMsg", "Bybit instruments request failed"))
                result = page.get("result") or {}
                rows = result.get("list", [])
                instrument_rows.extend(row for row in rows if isinstance(row, dict))
                cursor = result.get("nextPageCursor") or None
                if not cursor:
                    break

            current: dict[str, Instrument] = {}
            for row in instrument_rows:
                expiry_ms = normalize_timestamp(row.get("deliveryTime"))
                strike = _bybit_strike(row.get("symbol"))
                side = str(row.get("optionsType", "")).lower()
                if row.get("status") != "Trading" or expiry_ms is None or strike is None or side not in {"call", "put"}:
                    continue
                instrument = Instrument(
                    exchange="bybit",
                    symbol=str(row["symbol"]),
                    asset=asset,
                    expiry_ms=expiry_ms,
                    expiry_date=expiry_date(expiry_ms),
                    strike=strike,
                    side=side,  # type: ignore[arg-type]
                    quote_currency=str(row.get("quoteCoin", "")),
                    settlement_currency=str(row.get("settleCoin", "")),
                    contract_size=1.0,
                )
                current[instrument.symbol] = instrument

            ticker_data = await _json(client, f"{BYBIT_API}/tickers", {"category": "option", "baseCoin": asset})
            if ticker_data.get("retCode") != 0:
                raise ValueError(ticker_data.get("retMsg", "Bybit tickers request failed"))
            timestamp = normalize_timestamp(ticker_data.get("time"))
            for ticker in (ticker_data.get("result") or {}).get("list", []):
                if not isinstance(ticker, dict) or ticker.get("symbol") not in current:
                    continue
                symbol = str(ticker["symbol"])
                quotes[symbol] = Quote(
                    exchange="bybit",
                    symbol=symbol,
                    bid=as_float(ticker.get("bid1Price")),
                    ask=as_float(ticker.get("ask1Price")),
                    bid_size=as_float(ticker.get("bid1Size")),
                    ask_size=as_float(ticker.get("ask1Size")),
                    mark=as_float(ticker.get("markPrice")),
                    last=as_float(ticker.get("lastPrice")),
                    iv=as_float(ticker.get("markIv")),
                    delta=as_float(ticker.get("delta")),
                    open_interest=as_float(ticker.get("openInterest")),
                    quote_at_ms=timestamp,
                )
            instruments.extend(current.values())
        except Exception as exc:
            failures.append(f"{asset}: {exc}")
    return ProviderPayload("bybit", instruments, quotes, fetched_at, "; ".join(failures) or None)


def _bybit_strike(symbol: Any) -> float | None:
    # Examples: BTC-24SEP27-35000-P-USDT and BTC-24SEP27-35000-P
    parts = str(symbol or "").split("-")
    return as_float(parts[2]) if len(parts) >= 4 else None


async def fetch_providers(client: httpx.AsyncClient, assets: set[str]) -> tuple[ProviderPayload, ProviderPayload]:
    delta, bybit = await asyncio.gather(fetch_delta(client, assets), fetch_bybit(client, assets))
    return delta, bybit
