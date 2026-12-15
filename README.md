# Arcanum RWA Spread & Weekend Gap Terminal

**CoinGecko API × Superteam Solana "Long Tail" Hackathon — Track: Analytics, Data & Media**  
Data powered by [CoinGecko API](https://www.coingecko.com/en/api).

Arcanum RWA Spread & Weekend Gap Terminal is an original, live Solana RWA analytics terminal that measures how much of global gold, equities, and money is tokenized, compares every issuer of the same underlying stock side by side, quantifies off-hours & weekend price discovery while NYSE is closed, and tracks Solana DEX depth, holder concentration, and live trades.

## Screenshots

### 1. Macro Tokenization Share, Unified Asset Hero & Dual Combined History
![Macro Tokenization Share and Asset Hero](docs/screenshots/01_macro_and_asset.png)

### 2. Cross-Issuer Spread Matrix, Closed-Market Price Discovery & Live Solana Trades
![Cross-Issuer Spread Matrix and Weekend Gap](docs/screenshots/02_spread_and_weekend_gap.png)

### 3. Solana DEX Pools, Global Markets & On-Demand RWA Issuer Leaderboard
![Solana DEX Pools and Global Markets](docs/screenshots/03_pools_and_issuers.png)

---

## What It Does
1. **Macro Tokenization Share:** Live CoinGecko category market caps (`/coins/categories`) divided by public macro benchmarks for above-ground gold (valued at live `/rwas/gold` price), global listed equities, and major-economy M2, plus a full historical Tokenized Gold market cap area chart (`/rwas/gold/market_chart`).
2. **Unified Asset Hero & Dual Combined History:** Aggregates every issuer of NVDA, TSLA, SPY, QQQ, CRCL, or Gold via `/rwas/{id}` and renders side-by-side `Price` and `Market Cap` history charts (`/rwas/{id}/market_chart?days=max&interval=daily`) with `30D / 90D / 1Y / Max` slicing.
3. **Cross-Issuer Spread & Arbitrage Matrix:** Compares every issuer of the same stock side by side (`/rwas/{id}` + `/coins/markets`), showing proportional market-cap bars, live basis-point (`bps`) spread against the aggregated price, and `>=50 bps` dislocation alerts.
4. **Closed-Market & Weekend Price Discovery:** Splits 30 days of hourly `/coins/{id}/market_chart` data into **NYSE Open**, **Weeknight**, and **Weekend** sessions with shaded SVG session bands, `%/hr` average move per session, and a **Recent Weekend Closed** table (`From → To → Move %`).
5. **Solana DEX Depth, Holder Concentration & Live Trades:** Pulls Solana DEX pools (`/pools`), holder distribution + GT Score + Mint/Freeze authority (`/info`), and live 5s-polled DEX trades (`/trades`) with a real-time Buy/Sell USD pressure bar.
6. **Every Market for Every Issuer & On-Demand Issuer Leaderboard:** Combines CEX and DEX venues (`/rwas/{id}/tickers`) with Solana markets pinned first (`All / Solana / CEX / Other DEX` tabs), plus an on-demand RWA issuer leaderboard (`/rwas/issuers/list` + `/rwas/issuers/{id}`, 4 concurrent).
7. **One-Click Shareable Brief & JSON Export:** Generates a deterministic, live-data X/newsletter brief (`Copy Shareable Brief`) and full JSON research export (`Export Research JSON`), backed by a live **CoinGecko API X-Ray** provenance strip.

---

## How CoinGecko API Is Used

All API calls are executed server-side in [`rwa_engine.py`](rwa_engine.py) so `COINGECKO_ANALYSTPLAN_KEY` is never exposed to the browser.

| Endpoint | Purpose in Terminal |
| --- | --- |
| `GET /coins/categories` | Macro market cap for Tokenized Gold, Tokenized Stocks, Stablecoins, and Tokenized Treasuries |
| `GET /rwas/gold` | Live tokenized gold price to value above-ground gold reserves |
| `GET /rwas/gold/market_chart` | Historical Tokenized Gold market cap area chart (`days=max`) |
| `GET /rwas/{id}` | Unified asset metadata, aggregated price/MCap/volume, and per-issuer token list (`tokens=true&tokenized_market_data=true`) |
| `GET /rwas/{id}/market_chart` | Pre-aggregated multi-issuer Price & Market Cap history (`days=max&interval=daily`) |
| `GET /coins/markets` | Per-issuer live price, market cap, and 24h volume for the Cross-Issuer Spread Matrix |
| `GET /rwas/{id}/tickers` | Combined CEX + DEX venues across all issuers with Solana markets pinned first |
| `GET /onchain/networks/solana/tokens/{address}/pools` | Every Solana DEX pool (Raydium, Orca, Meteora, Byreal) with liquidity, volume, and 24h buys/sells |
| `GET /onchain/networks/solana/tokens/{address}/info` | Solana holder count, Top-10 / 11-20 / 21-40 / Rest distribution, GT Score, and Mint/Freeze authority |
| `GET /onchain/networks/solana/tokens/{address}/trades` | Live Solana DEX trade tape (polled every 5s when enabled) + Buy/Sell USD pressure bar |
| `GET /coins/{id}/market_chart` | 30 days of hourly prices split by NYSE session (Open / Weeknight / Weekend) |
| `GET /rwas/issuers/list` | Full list of RWA issuers (loaded on demand) |
| `GET /rwas/issuers/{id}` | Per-issuer tokenized market cap, 24h volume, and Solana asset count (4 concurrent) |

---

## How Solana Is Used

- **Solana Mint Resolution:** Automatically extracts Solana mint addresses from `platforms.solana` in `/rwas/{id}` to identify which issuers trade natively on Solana (e.g., xStocks, Ondo Finance, Backpack Securities, Securitize).
- **Solana DEX Pool Intelligence:** Queries `/onchain/networks/solana/tokens/{mint}/pools` to surface Raydium (CLMM), Orca, Meteora, and Byreal liquidity, 24h volume, and 24h buy/sell counts.
- **Solana Holder & Safety Analytics:** Queries `/onchain/networks/solana/tokens/{mint}/info` for onchain holder counts, concentration tiers (`Top 10 / 11-20 / 21-40 / Rest`), GT Score, and Solana SPL Mint/Freeze authority status.
- **Live Solana Trade Tape:** Streams/polls `/onchain/networks/solana/tokens/{mint}/trades` with direct Solscan transaction links (`https://solscan.io/tx/...`).
- **Solana-First Global Venue Ranking:** Pins Solana DEX venues to the top of the global CEX/DEX venue table and highlights Solana's share of total volume.

---

## Setup & Local Run

```bash
git clone https://github.com/LarynaB/arcanum-rwa-terminal.git
cd arcanum-rwa-terminal
cp .env.example .env
# Add your COINGECKO_ANALYSTPLAN_KEY to .env (never commit .env)
pip install -r requirements.txt
PORT=8020 python3 server.py
# Open http://127.0.0.1:8020
```

## Security & Attribution
- API credentials are read exclusively from `.env` on the server and never sent to the client.
- All data is live from the [CoinGecko API](https://www.coingecko.com/en/api) with full endpoint provenance shown in the in-app API X-Ray panel.
