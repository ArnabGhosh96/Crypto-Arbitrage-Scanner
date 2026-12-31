# Options Cross Scanner

A read-only dashboard that scans public BTC, ETH, and XAUT option data from Delta Exchange India and Bybit. It never asks for exchange credentials and includes no trading, order, or account endpoints.

## What it does

- Discovers live option instruments from both exchanges.
- Matches contracts by **underlying asset, UTC expiry date, strike, and call/put side**.
- Shows only **buy on Delta → sell on Bybit** opportunities, using executable prices: `Bybit bid − Delta ask`. The reverse route is excluded.
- Calculates a configurable net edge after the two exchange fee assumptions.
- Includes a **quantity calculator** for selling BTC on CoinDCX, Shark Exchange, or CoinSwitch and buying on Delta. It adjusts for each exchange's INR-per-dollar rate: `Delta lots = BTC sold × (sell-side ₹/$ ÷ Delta ₹/$) × Delta lots per BTC`. For example, 1 BTC at ₹106 against Delta's ₹85 needs 1,247 lots. Rates and lot sizes are editable and remembered in the browser.
- Displays marks, the originating symbols, original expiry timestamps, and contract sizes for each result.
- Refreshes the dashboard every 10 seconds through the backend. The backend caches an upstream snapshot for the same interval to avoid unnecessary public-API traffic.

The user requested date-level expiry matching. The dashboard therefore does **not** reject an otherwise matching contract because the two venues' expiry timestamps differ; it keeps both timestamps visible in the expanded row for review.

## Start locally

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --reload
```

If PowerShell blocks the activation script, skip activation and use the virtual
environment's Python explicitly instead:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000).

No API keys are required. Copy `.env.example` to `.env` only if you want to set your own effective account-tier taker fee assumptions, then export those variables before starting the server.

## Run with Docker

This project ships with a production-oriented `Dockerfile` and `compose.yml`.
Install and start Docker Desktop first, then run:

```powershell
docker compose up --build
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Docker Compose reads the optional `.env` file automatically, so you can set fee assumptions and snapshot timing there without rebuilding.

For a background container:

```powershell
docker compose up --build --detach
docker compose logs --follow
docker compose down
```

To publish the scanner on a different host port, set `PORT` in `.env`, for example `PORT=8080`.

## Verification

```powershell
python -m pytest
python -m compileall app
```

## Important trading caveats

The scanner is market intelligence, not an execution engine. A positive displayed edge is not guaranteed arbitrage. Before acting, check contract multiplier, quote currency, settlement specification, available size, fees, slippage, hedging costs, venue/account availability, and the visible expiry timestamps. The default fee assumptions are 0 bps because the correct fees are account-tier specific; configure them before treating the **net** edge as a decision metric.

## Exchange data sources

- [Delta India REST API](https://docs.delta.exchange/) — product discovery and tickers.
- [Bybit V5 instruments](https://bybit-exchange.github.io/docs/v5/market/instrument) and [option tickers](https://bybit-exchange.github.io/docs/v5/market/tickers).
