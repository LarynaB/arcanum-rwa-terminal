# Arcanum RWA Spread & Weekend Gap Terminal

**CoinGecko API × Superteam Solana "Long Tail" Hackathon — Track: Analytics, Data & Media**  
**Live App:** [https://arcanumfleet.tech/rwa](https://arcanumfleet.tech/rwa) · **Demo Video:** [https://youtu.be/WwA89jVJ66c](https://youtu.be/WwA89jVJ66c) · Not financial advice. Data may be delayed. Powered by [CoinGecko API](https://www.coingecko.com/en/api).

Arcanum RWA Spread & Weekend Gap Terminal is a live Solana tokenized-RWA analytics terminal built on Python 3.9+ / FastAPI. The base endpoint set follows CoinGecko's [Long Tail Builder Kit](https://docs.coingecko.com/) RWA analytics recipe (credited), extended with original cross-issuer spread analytics, weekend gap tracking, live trade pressure, liquidity-ranked mint selection, and one-click shareable briefs.

## Quickstart (Launch Locally in 60 Seconds)

Requires **Python 3.9+** and a **CoinGecko Analyst plan** (or higher) API credential for `/rwas/*` endpoints.

```bash
git clone https://github.com/LarynaB/arcanum-rwa-terminal.git
cd arcanum-rwa-terminal
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and set COINGECKO_ANALYSTPLAN_KEY=<your_analyst_key> (COINGECKO_API_KEY is also accepted as a fallback alias; never commit .env)
PORT=8020 python3 server.py
# Open http://127.0.0.1:8020
```

## Screenshots

### 1. Macro Tokenization Share, Unified Asset Hero & Dual Combined History
![Macro Tokenization Share and Asset Hero](docs/screenshots/01_macro_and_asset.png)

### 2. Cross-Issuer Spread Matrix, Closed-Market Price Discovery & Live Solana Trades
![Cross-Issuer Spread Matrix and Weekend Gap](docs/screenshots/02_spread_and_weekend_gap.png)

### 3. Solana DEX Pools, Global Markets & On-Demand RWA Issuer Leaderboard
![Solana DEX Pools and Global Markets](docs/screenshots/03_pools_and_issuers.png)

### 4. Weekend Gap vs Monday Open Scorecard (Original Feature)
![Weekend Gap vs Monday Open Scorecard](docs/screenshots/04_weekend_scorecard.png)

---

## What's New vs the Builder Kit Recipe

The underlying CoinGecko `/rwas/*`, `/coins/*`, and `/onchain/networks/solana/*` endpoint set follows CoinGecko's Builder Kit RWA analytics recipe (credited). On top of that foundation, this terminal adds:

1. **Weekend Gap vs Monday Open Scorecard (`/api/rwa/weekend-scorecard/{asset_id}`) — Headline Original Feature:** Answers *"does weekend price discovery on Solana hold 1 hour after Monday NYSE open?"* using DST-aware `America/New_York` session boundaries (`zoneinfo`), scoring each Solana issuer over the last 8 weekends (skipping any weekend with missing points, never faking data) and flagging the **Most reliable weekend signal** (minimum 4 scored weekends, otherwise `"not enough data"`).
2. **bps cross-issuer spread + 50 bps dislocation alerts:** Computes live basis-point (`bps`) deviations for every issuer against the aggregated RWA price (filtering `>20%` outliers) and flags `>=50 bps` dislocations.
3. **Weekend gap table:** Extracts each recent NYSE closed-weekend window (`From → To → Move %`) alongside the shaded 30-day hourly session chart.
4. **Buy/Sell USD pressure bar:** Aggregates live Solana DEX trade flow into a real-time green/red USD pressure bar above the trade tape.
5. **Liquidity-ranked primary mint:** Probes Solana DEX pools across Solana-minted issuers and selects the primary Solana mint by highest total pool liquidity rather than first-listed order.
6. **Shareable Brief & Cross-Asset 6-RWA Scanner (`/api/rwa/matrix`):** One-click deterministic X/newsletter brief (including weekend hold rate) plus an on-demand 6-asset comparison table.

---

## How CoinGecko API Is Used

All API calls are executed server-side in [`rwa_engine.py`](rwa_engine.py) with a 60s in-memory cache and concurrency limit in [`server.py`](server.py). If no Analyst-plan credential is configured (or CoinGecko returns `401`), the API returns `ok: false` and the UI displays a clear banner (`CoinGecko Analyst key required for /rwas endpoints`) with zero fabricated fallback data.

| Endpoint | Purpose in Terminal |
| --- | --- |
| `GET /coins/categories` | Macro market cap for Tokenized Gold, Tokenized Stocks, Stablecoins, and Tokenized Treasuries |
| `GET /rwas/gold` | Live tokenized gold price to value above-ground gold reserves |
| `GET /rwas/gold/market_chart` | Historical Tokenized Gold market cap area chart (`days=max`) |
| `GET /rwas/{id}` | Unified asset metadata, aggregated price/MCap/volume, and per-issuer list (`tokens=true&tokenized_market_data=true`) |
| `GET /rwas/{id}/market_chart` | Pre-aggregated multi-issuer Price & Market Cap history (`days=max&interval=daily`) |
| `GET /coins/markets` | Per-issuer live price, market cap, and 24h volume for the Cross-Issuer Spread Matrix |
| `GET /rwas/{id}/tickers` | Combined CEX + DEX venues across all issuers with Solana markets pinned first |
| `GET /onchain/networks/solana/tokens/{address}/pools` | Solana DEX pools (Raydium, Orca, Meteora, Byreal) used for liquidity-ranked primary mint selection and pool depth |
| `GET /onchain/networks/solana/tokens/{address}/info` | Solana holder count, Top-10 / 11-20 / 21-40 / Rest distribution, GT Score, and Mint/Freeze authority |
| `GET /onchain/networks/solana/tokens/{address}/trades` | Live Solana DEX trade tape (polled every 5s when enabled) + Buy/Sell USD pressure bar |
| `GET /coins/{id}/market_chart` | 30 days of hourly prices split by NYSE session (Open / Weeknight / Weekend) |
| `GET /rwas/issuers/list` | Full list of RWA issuers (loaded on demand) |
| `GET /rwas/issuers/{id}` | Per-issuer tokenized market cap, 24h volume, and Solana asset count (4 concurrent) |

---

## How Solana Is Used

- **Liquidity-Ranked Solana Mint Resolution:** Extracts Solana mints from `platforms.solana` in `/rwas/{id}` and selects the primary mint with the highest total Solana DEX pool liquidity.
- **Solana DEX Pool Intelligence:** Queries `/onchain/networks/solana/tokens/{mint}/pools` for Raydium (CLMM), Orca, Meteora, and Byreal liquidity, 24h volume, and 24h buy/sell counts.
- **Solana Holder & Authority Analytics:** Queries `/onchain/networks/solana/tokens/{mint}/info` for holder counts, concentration tiers, GT Score, and SPL Mint/Freeze authority status.
- **Live Solana Trade Tape:** Polls `/onchain/networks/solana/tokens/{mint}/trades` with Solscan transaction links (`https://solscan.io/tx/...`).
- **Solana-First Global Venue Ranking:** Pins Solana DEX venues to the top of the global CEX/DEX table.

---

## Setup & Local Run (Python 3.9+)

Requires **Python 3.9+** and a **CoinGecko Analyst plan** (or higher) API credential for `/rwas/*` endpoints.

```bash
git clone https://github.com/LarynaB/arcanum-rwa-terminal.git
cd arcanum-rwa-terminal
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and set COINGECKO_ANALYSTPLAN_KEY=<your_analyst_key> (COINGECKO_API_KEY is also accepted as a fallback alias; never commit .env)
PORT=8020 python3 server.py
# Open http://127.0.0.1:8020
```

### Run Unit Tests
```bash
python3 -m unittest discover -s tests -v
```

## License
MIT License — see [LICENSE](LICENSE).
