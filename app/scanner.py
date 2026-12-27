from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import httpx

from .config import settings
from .models import Instrument, Opportunity, ProviderPayload, Quote
from .providers import TRACKED_ASSETS, fetch_providers, now_ms


@dataclass(frozen=True)
class Filters:
    assets: frozenset[str]
    expiry: str | None = None
    option_type: str = "all"
    sort: str = "net_edge"
    sort_order: str = "desc"
    min_diff: float = 0.0
    min_percent: float = 0.0
    min_price: float = 0.0
    limit: int = 100


@dataclass
class Universe:
    delta: ProviderPayload
    bybit: ProviderPayload
    created_monotonic: float


class ScannerService:
    def __init__(self) -> None:
        self._universe: Universe | None = None
        self._lock = asyncio.Lock()

    async def _get_universe(self, assets: set[str], force: bool = False) -> Universe:
        universe = self._universe
        fresh = universe and time.monotonic() - universe.created_monotonic < settings.snapshot_ttl_seconds
        # A cached all-asset universe can answer narrower filters safely.
        if fresh and not force:
            return universe
        async with self._lock:
            universe = self._universe
            fresh = universe and time.monotonic() - universe.created_monotonic < settings.snapshot_ttl_seconds
            if fresh and not force:
                return universe
            timeout = httpx.Timeout(settings.request_timeout_seconds)
            async with httpx.AsyncClient(timeout=timeout, headers={"Accept": "application/json"}) as client:
                delta, bybit = await fetch_providers(client, set(TRACKED_ASSETS))
            self._universe = Universe(delta, bybit, time.monotonic())
            return self._universe

    async def scan(self, filters: Filters, force: bool = False) -> dict[str, object]:
        universe = await self._get_universe(set(filters.assets), force=force)
        opportunities, matched = build_opportunities(universe.delta, universe.bybit)
        available_expiries = sorted({opportunity.expiry_date for opportunity in opportunities})
        filtered = [opportunity for opportunity in opportunities if _matches_filter(opportunity, filters)]
        filtered.sort(key=_sort_key(filters.sort), reverse=filters.sort_order != "asc")
        filtered = filtered[: max(1, min(filters.limit, 500))]
        best_net = max((opportunity.net_edge for opportunity in filtered), default=0.0)
        return {
            "updated_at_ms": now_ms(),
            "matching_basis": "asset + UTC expiry date + strike + call/put",
            "time_note": "Exact expiry times are displayed but intentionally not required for a match.",
            "price_basis": "Exchange-reported USD/USDT option premium per underlying unit. Contract-size fields are displayed for execution sizing.",
            "fees": {
                "delta_taker_bps": settings.delta_taker_fee_bps,
                "bybit_taker_bps": settings.bybit_taker_fee_bps,
            },
            "stats": {
                "matched_contracts": matched,
                "executable_edges": len(opportunities),
                "rows_shown": len(filtered),
                "best_net_edge": round(best_net, 6),
            },
            "available_expiries": available_expiries,
            "providers": [universe.delta.health(), universe.bybit.health()],
            "opportunities": [opportunity.as_dict() for opportunity in filtered],
        }


def build_opportunities(delta: ProviderPayload, bybit: ProviderPayload) -> tuple[list[Opportunity], int]:
    """Build directional, executable opportunities from matched live quotes.

    A contract is matched by the user-approved date key. The individual original
    expiry timestamps stay attached to each opportunity so a trader can decide
    whether a time difference is acceptable before acting.
    """
    delta_by_key = _index_instruments(delta.instruments)
    bybit_by_key = _index_instruments(bybit.instruments)
    matched_keys = delta_by_key.keys() & bybit_by_key.keys()
    opportunities: list[Opportunity] = []
    for key in matched_keys:
        delta_instrument = delta_by_key[key]
        bybit_instrument = bybit_by_key[key]
        delta_quote = delta.quotes.get(delta_instrument.symbol)
        bybit_quote = bybit.quotes.get(bybit_instrument.symbol)
        if not delta_quote or not bybit_quote:
            continue
        opportunities.extend(_directional_opportunities(delta_instrument, delta_quote, bybit_instrument, bybit_quote))
    return opportunities, len(matched_keys)


def _index_instruments(instruments: list[Instrument]) -> dict[tuple[str, str, float, str], Instrument]:
    # If an exchange has duplicate listings for a contract, keep the latest expiry timestamp.
    indexed: dict[tuple[str, str, float, str], Instrument] = {}
    for instrument in instruments:
        existing = indexed.get(instrument.match_key)
        if existing is None or instrument.expiry_ms > existing.expiry_ms:
            indexed[instrument.match_key] = instrument
    return indexed


def _directional_opportunities(
    delta_instrument: Instrument,
    delta_quote: Quote,
    bybit_instrument: Instrument,
    bybit_quote: Quote,
) -> list[Opportunity]:
    candidates: list[Opportunity] = []
    scenarios = (
        ("delta", delta_quote.ask, delta_quote.ask_size, "bybit", bybit_quote.bid, bybit_quote.bid_size),
        ("bybit", bybit_quote.ask, bybit_quote.ask_size, "delta", delta_quote.bid, delta_quote.bid_size),
    )
    for buy_exchange, buy_price, buy_size, sell_exchange, sell_price, sell_size in scenarios:
        if buy_price is None or sell_price is None or buy_price <= 0 or sell_price <= 0:
            continue
        gross = sell_price - buy_price
        if gross <= 0:
            continue
        fees = buy_price * _fee_rate(buy_exchange) + sell_price * _fee_rate(sell_exchange)
        candidates.append(
            Opportunity(
                asset=delta_instrument.asset,
                expiry_date=delta_instrument.expiry_date,
                strike=delta_instrument.strike,
                side=delta_instrument.side,
                buy_exchange=buy_exchange,  # type: ignore[arg-type]
                sell_exchange=sell_exchange,  # type: ignore[arg-type]
                buy_price=buy_price,
                sell_price=sell_price,
                gross_edge=gross,
                net_edge=gross - fees,
                edge_percent=(gross / buy_price) * 100,
                buy_size=buy_size,
                sell_size=sell_size,
                delta_bid=delta_quote.bid,
                delta_ask=delta_quote.ask,
                delta_mark=delta_quote.mark,
                bybit_bid=bybit_quote.bid,
                bybit_ask=bybit_quote.ask,
                bybit_mark=bybit_quote.mark,
                delta_symbol=delta_instrument.symbol,
                bybit_symbol=bybit_instrument.symbol,
                delta_expiry_ms=delta_instrument.expiry_ms,
                bybit_expiry_ms=bybit_instrument.expiry_ms,
                delta_contract_size=delta_instrument.contract_size,
                bybit_contract_size=bybit_instrument.contract_size,
            )
        )
    return candidates


def _fee_rate(exchange: str) -> float:
    bps = settings.delta_taker_fee_bps if exchange == "delta" else settings.bybit_taker_fee_bps
    return bps / 10_000


def _matches_filter(opportunity: Opportunity, filters: Filters) -> bool:
    if opportunity.asset not in filters.assets:
        return False
    if filters.expiry and opportunity.expiry_date != filters.expiry:
        return False
    if filters.option_type != "all" and opportunity.side != filters.option_type:
        return False
    if opportunity.gross_edge < filters.min_diff or opportunity.edge_percent < filters.min_percent:
        return False
    return min(opportunity.buy_price, opportunity.sell_price) >= filters.min_price


def _sort_key(sort: str):
    return {
        "gross_edge": lambda opportunity: opportunity.gross_edge,
        "edge_percent": lambda opportunity: opportunity.edge_percent,
        "strike": lambda opportunity: opportunity.strike,
    }.get(sort, lambda opportunity: opportunity.net_edge)
