from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Literal


Exchange = Literal["delta", "bybit"]
OptionSide = Literal["call", "put"]


@dataclass(frozen=True)
class Instrument:
    exchange: Exchange
    symbol: str
    asset: str
    expiry_ms: int
    expiry_date: str
    strike: float
    side: OptionSide
    quote_currency: str
    settlement_currency: str
    contract_size: float | None

    @property
    def match_key(self) -> tuple[str, str, float, OptionSide]:
        """A deliberately date-based key, as requested by the dashboard owner.

        Expiry times remain in the returned instruments for transparent review, but are
        not a matching condition. Prices are only compared where the asset, date,
        strike, and option side are identical.
        """
        return (self.asset, self.expiry_date, self.strike, self.side)


@dataclass(frozen=True)
class Quote:
    exchange: Exchange
    symbol: str
    bid: float | None
    ask: float | None
    bid_size: float | None
    ask_size: float | None
    mark: float | None
    last: float | None
    iv: float | None
    delta: float | None
    open_interest: float | None
    quote_at_ms: int | None


@dataclass
class ProviderPayload:
    exchange: Exchange
    instruments: list[Instrument]
    quotes: dict[str, Quote]
    fetched_at_ms: int
    error: str | None = None

    def health(self) -> dict[str, object]:
        return {
            "exchange": self.exchange,
            "status": "ok" if self.error is None else "degraded",
            "error": self.error,
            "instruments": len(self.instruments),
            "quotes": len(self.quotes),
            "fetched_at_ms": self.fetched_at_ms,
        }


@dataclass(frozen=True)
class Opportunity:
    asset: str
    expiry_date: str
    strike: float
    side: OptionSide
    buy_exchange: Exchange
    sell_exchange: Exchange
    buy_price: float
    sell_price: float
    gross_edge: float
    net_edge: float
    edge_percent: float
    buy_size: float | None
    sell_size: float | None
    delta_bid: float | None
    delta_ask: float | None
    delta_mark: float | None
    bybit_bid: float | None
    bybit_ask: float | None
    bybit_mark: float | None
    delta_symbol: str
    bybit_symbol: str
    delta_expiry_ms: int
    bybit_expiry_ms: int
    delta_contract_size: float | None
    bybit_contract_size: float | None

    def as_dict(self) -> dict[str, object]:
        return asdict(self)
