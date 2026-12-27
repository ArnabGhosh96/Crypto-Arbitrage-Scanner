from __future__ import annotations

import os
from dataclasses import dataclass


def _float_env(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # Fee assumptions are deliberately configurable: actual fees depend on an account tier.
    delta_taker_fee_bps: float = _float_env("DELTA_TAKER_FEE_BPS", 0.0)
    bybit_taker_fee_bps: float = _float_env("BYBIT_TAKER_FEE_BPS", 0.0)
    snapshot_ttl_seconds: int = int(os.getenv("SNAPSHOT_TTL_SECONDS", "10"))
    request_timeout_seconds: float = _float_env("REQUEST_TIMEOUT_SECONDS", 20.0)


settings = Settings()
