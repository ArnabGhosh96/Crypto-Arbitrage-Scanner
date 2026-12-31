from app.models import Instrument, ProviderPayload, Quote
from app.scanner import Filters, _matches_filter, build_opportunities


def instrument(exchange: str, expiry_ms: int) -> Instrument:
    return Instrument(
        exchange=exchange,  # type: ignore[arg-type]
        symbol=f"{exchange}-contract",
        asset="BTC",
        expiry_ms=expiry_ms,
        expiry_date="2027-01-29",
        strike=28000.0,
        side="put",
        quote_currency="USD",
        settlement_currency="USD",
        contract_size=0.001 if exchange == "delta" else 1.0,
    )


def quote(exchange: str, symbol: str, bid: float, ask: float) -> Quote:
    return Quote(
        exchange=exchange,  # type: ignore[arg-type]
        symbol=symbol,
        bid=bid,
        ask=ask,
        bid_size=1.0,
        ask_size=1.0,
        mark=(bid + ask) / 2,
        last=None,
        iv=None,
        delta=None,
        open_interest=None,
        quote_at_ms=None,
    )


def test_matches_expiry_date_not_time_and_uses_executable_prices() -> None:
    delta = instrument("delta", 1_800_000_000_000)
    bybit = instrument("bybit", 1_800_014_400_000)  # four hours later on the requested date
    delta_payload = ProviderPayload("delta", [delta], {delta.symbol: quote("delta", delta.symbol, 78, 80)}, 0)
    bybit_payload = ProviderPayload("bybit", [bybit], {bybit.symbol: quote("bybit", bybit.symbol, 155, 160)}, 0)

    opportunities, matches = build_opportunities(delta_payload, bybit_payload)

    assert matches == 1
    assert len(opportunities) == 1
    assert opportunities[0].buy_exchange == "delta"
    assert opportunities[0].sell_exchange == "bybit"
    assert opportunities[0].gross_edge == 75
    assert opportunities[0].edge_percent == 93.75


def test_excludes_buy_on_bybit_sell_on_delta() -> None:
    delta = instrument("delta", 1)
    bybit = instrument("bybit", 2)

    opportunities, matches = build_opportunities(
        ProviderPayload("delta", [delta], {delta.symbol: quote("delta", delta.symbol, 155, 160)}, 0),
        ProviderPayload("bybit", [bybit], {bybit.symbol: quote("bybit", bybit.symbol, 78, 80)}, 0),
    )

    assert matches == 1
    assert opportunities == []


def test_filter_applies_minimums() -> None:
    filters = Filters(assets=frozenset({"BTC"}), min_diff=76)
    delta = instrument("delta", 1)
    bybit = instrument("bybit", 2)
    candidate, _ = build_opportunities(
        ProviderPayload("delta", [delta], {delta.symbol: quote("delta", delta.symbol, 78, 80)}, 0),
        ProviderPayload("bybit", [bybit], {bybit.symbol: quote("bybit", bybit.symbol, 155, 160)}, 0),
    )
    assert not _matches_filter(candidate[0], filters)
