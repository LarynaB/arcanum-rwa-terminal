"""
Arcanum RWA Spread & Weekend Gap Terminal — Backend Engine (Python 3.9 typing).
Built for CoinGecko API x Superteam Solana "Long Tail" Hackathon (Analytics, Data & Media Track).
Data powered by CoinGecko API (server-side proxy; zero secrets in client code).
"""

import asyncio
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import httpx

NY_TZ = ZoneInfo("America/New_York")

ATTRIBUTION = "Data powered by CoinGecko API"
PRO_API_ROOT = "https://pro-api.coingecko.com/api/v3"

# Public macro benchmarks (sources shown in UI)
BENCHMARKS: Dict[str, Dict[str, Any]] = {
    "gold_oz_above_ground": {"value": 6_950_000_000, "unit": "troy oz", "source": "World Gold Council (end-2025)"},
    "global_listed_equity_usd": {"value": 124_000_000_000_000, "unit": "USD", "source": "SIFMA Capital Markets Fact Book (2026)"},
    "major_m2_usd": {"value": 93_000_000_000_000, "unit": "USD", "source": "US+CN+EU+JP M2 estimate (Nov 2026)"},
}

SUPPORTED_ASSETS: List[Dict[str, str]] = [
    {"id": "nvidia", "label": "NVIDIA (NVDA)", "kind": "equity"},
    {"id": "tesla", "label": "Tesla (TSLA)", "kind": "equity"},
    {"id": "spdr-s-p-500-etf-trust", "label": "S&P 500 (SPY)", "kind": "etf"},
    {"id": "invesco-qqq-trust-series-1", "label": "Nasdaq 100 (QQQ)", "kind": "etf"},
    {"id": "circle-internet-group", "label": "Circle (CRCL)", "kind": "equity"},
    {"id": "gold", "label": "Gold (XAU)", "kind": "commodity"},
]


def _load_cg_cred() -> str:
    val = os.getenv("COINGECKO_API_KEY", "").strip() or os.getenv("COINGECKO_ANALYSTPLAN_KEY", "").strip()
    if val:
        return val
    env_path = Path(__file__).resolve().parent / ".env"
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            s = line.strip()
            if s.startswith("COINGECKO_API_KEY=") or s.startswith("COINGECKO_ANALYSTPLAN_KEY="):
                out = s.split("=", 1)[1].strip().strip('"').strip("'")
                if out:
                    return out
    return ""


def compute_spread_bps(item_price: float, agg_price: float) -> Tuple[Optional[float], bool]:
    """Return (gap_bps, dislocation_alert) vs aggregated price; ignores >20% outliers."""
    if agg_price <= 0 or item_price <= 0:
        return None, False
    pct_gap = ((item_price - agg_price) / agg_price) * 100.0
    if abs(pct_gap) > 20.0:
        return None, False
    gap_bps = round(pct_gap * 100.0, 1)
    return gap_bps, abs(gap_bps) >= 50.0


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None:
            return default
        return float(val)
    except (TypeError, ValueError):
        return default


def _extract_usd(val: Any, default: float = 0.0) -> float:
    if isinstance(val, dict):
        return _safe_float(val.get("usd"), default)
    return _safe_float(val, default)


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _classify_nyse_session(ts_ms: float) -> str:
    """Tag hourly UTC timestamp as nyse_open, weeknight, or weekend using America/New_York (DST-aware)."""
    dt_ny = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).astimezone(NY_TZ)
    if dt_ny.weekday() >= 5:
        return "weekend"
    hour_ny = dt_ny.hour + dt_ny.minute / 60.0
    if 9.5 <= hour_ny < 16.0:
        return "nyse_open"
    return "weeknight"


def score_weekend_series(pts: List[List[float]], max_weekends: int = 8) -> Dict[str, Any]:
    """Evaluate whether weekend price discovery holds 1 hour after Monday NYSE open (America/New_York)."""
    parsed: List[Tuple[datetime, float]] = []
    for pt in pts:
        if len(pt) >= 2:
            ts_v = _safe_float(pt[0])
            px_v = _safe_float(pt[1])
            if ts_v > 0 and px_v > 0:
                dt_ny = datetime.fromtimestamp(ts_v / 1000.0, tz=timezone.utc).astimezone(NY_TZ)
                parsed.append((dt_ny, px_v))
    parsed.sort(key=lambda x: x[0])

    # Identify unique Friday dates present in the series
    fridays = sorted({dt.date() for dt, _ in parsed if dt.weekday() == 4})
    scored: List[Dict[str, Any]] = []
    for fri_date in fridays:
        mon_date = fri_date + timedelta(days=3)
        fri_close_cutoff = datetime(fri_date.year, fri_date.month, fri_date.day, 16, 0, tzinfo=NY_TZ)
        mon_open_dt = datetime(mon_date.year, mon_date.month, mon_date.day, 9, 30, tzinfo=NY_TZ)
        mon_target_dt = datetime(mon_date.year, mon_date.month, mon_date.day, 10, 30, tzinfo=NY_TZ)

        fri_pts = [
            (dt, px) for dt, px in parsed
            if dt.date() == fri_date and 13.0 <= (dt.hour + dt.minute / 60.0) <= 16.0
        ]
        wkd_pts = [(dt, px) for dt, px in parsed if fri_close_cutoff < dt < mon_open_dt]
        mon_pts = [
            (dt, px) for dt, px in parsed
            if dt.date() == mon_date and 10.0 <= (dt.hour + dt.minute / 60.0) <= 11.5
        ]
        if not fri_pts or not wkd_pts or not mon_pts:
            continue

        fri_close = fri_pts[-1][1]
        wkd_last = wkd_pts[-1][1]
        mon_1h = min(mon_pts, key=lambda x: abs((x[0] - mon_target_dt).total_seconds()))[1]
        if fri_close <= 0:
            continue

        wkd_bps = ((wkd_last - fri_close) / fri_close) * 10000.0
        open_bps = ((mon_1h - fri_close) / fri_close) * 10000.0
        held = (wkd_bps * open_bps > 0) and (abs(open_bps) >= 0.5 * abs(wkd_bps))
        scored.append({
            "friday": fri_date.isoformat(),
            "weekend_move_bps": round(wkd_bps, 1),
            "open_move_bps": round(open_bps, 1),
            "held": held,
        })

    recent = scored[-max_weekends:] if max_weekends > 0 else scored
    n = len(recent)
    if n == 0:
        return {
            "weekends_scored": 0,
            "held_count": 0,
            "hold_rate_pct": None,
            "avg_abs_weekend_bps": None,
            "avg_abs_open_bps": None,
            "sufficient_sample": False,
        }
    held_cnt = sum(1 for r in recent if r["held"])
    return {
        "weekends_scored": n,
        "held_count": held_cnt,
        "hold_rate_pct": round((held_cnt / n) * 100.0, 1),
        "avg_abs_weekend_bps": round(sum(abs(r["weekend_move_bps"]) for r in recent) / n, 1),
        "avg_abs_open_bps": round(sum(abs(r["open_move_bps"]) for r in recent) / n, 1),
        "sufficient_sample": n >= 4,
    }


async def _cg_get(
    client: httpx.AsyncClient,
    headers: Dict[str, str],
    call_id: str,
    label: str,
    path: str,
    api_calls: List[Dict[str, Any]],
) -> Tuple[int, Any]:
    t0 = time.perf_counter()
    try:
        resp = await client.get(f"{PRO_API_ROOT}{path}", headers=headers)
        lat = int((time.perf_counter() - t0) * 1000)
        data = resp.json() if resp.status_code == 200 else None
        api_calls.append({
            "id": call_id,
            "label": label,
            "path": path,
            "status": resp.status_code,
            "latency_ms": lat,
        })
        return resp.status_code, data
    except Exception as exc:
        api_calls.append({"id": call_id, "label": label, "path": path, "status": 0, "latency_ms": 0, "error": str(exc)})
        return 0, None


async def fetch_rwa_overview() -> Dict[str, Any]:
    """Macro tokenization share: gold, equities, and money (stablecoins + treasuries)."""
    cred = _load_cg_cred()
    if not cred:
        return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": 401, "api_calls": []}
    headers = {"x-cg-pro-api-key": cred, "Accept": "application/json"}
    api_calls: List[Dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=15.0) as client:
        st_c, cats = await _cg_get(client, headers, "c1", "Category market caps", "/coins/categories", api_calls)
        st_g, gold_rwa = await _cg_get(client, headers, "c2", "Gold RWA live price", "/rwas/gold?tokenized_market_data=true", api_calls)
        _, gold_hist = await _cg_get(client, headers, "c3", "Gold RWA market cap history", "/rwas/gold/market_chart?days=max", api_calls)

    if st_c in (401, 403) or st_g in (401, 403):
        return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": 401, "api_calls": api_calls}

    cat_map: Dict[str, Dict[str, Any]] = {}
    rwa_total_mc = 0.0
    if isinstance(cats, list):
        for c in cats:
            cid = str(c.get("id") or "")
            if cid in ("real-world-assets-rwa", "rwa"):
                rwa_total_mc = max(rwa_total_mc, _safe_float(c.get("market_cap")))
            if cid in ("tokenized-gold", "tokenized-stock", "stablecoins", "tokenized-treasuries"):
                cat_map[cid] = {
                    "id": cid,
                    "name": c.get("name") or cid,
                    "market_cap": _safe_float(c.get("market_cap")),
                    "volume_24h": _safe_float(c.get("volume_24h")),
                    "change_24h": round(_safe_float(c.get("market_cap_change_24h")), 2),
                }

    gold_mc_pts: List[List[float]] = []
    raw_mc = (gold_hist or {}).get("tokenized_market_caps") or (gold_hist or {}).get("market_caps") or (gold_hist or {}).get("tokenized_prices") or (gold_hist or {}).get("prices") or []
    if raw_mc:
        step = max(1, len(raw_mc) // 80)
        gold_mc_pts = [[_safe_float(pt[0]), round(_safe_float(pt[1]), 2)] for pt in raw_mc[::step] if len(pt) >= 2 and _safe_float(pt[1]) > 0]

    gold_px = _extract_usd(((gold_rwa or {}).get("tokenized_market_data") or {}).get("current_price"), 0.0)
    if gold_px <= 0 or not cat_map:
        return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": st_g or st_c, "api_calls": api_calls}
    above_ground_gold_usd = BENCHMARKS["gold_oz_above_ground"]["value"] * gold_px

    tok_gold_mc = cat_map.get("tokenized-gold", {}).get("market_cap", 0.0)
    tok_stock_mc = cat_map.get("tokenized-stock", {}).get("market_cap", 0.0)
    stable_mc = cat_map.get("stablecoins", {}).get("market_cap", 0.0)
    treasury_mc = cat_map.get("tokenized-treasuries", {}).get("market_cap", 0.0)
    money_mc = stable_mc + treasury_mc

    shares = [
        {
            "slug": "gold",
            "title": "Tokenized Gold Share",
            "onchain_usd": round(tok_gold_mc, 2),
            "benchmark_usd": round(above_ground_gold_usd, 2),
            "share_pct": round((tok_gold_mc / above_ground_gold_usd) * 100, 5) if above_ground_gold_usd else 0.0,
            "benchmark_note": f"Above-ground gold @ ${gold_px:,.0f}/oz ({BENCHMARKS['gold_oz_above_ground']['source']})",
        },
        {
            "slug": "equities",
            "title": "Tokenized Equities Share",
            "onchain_usd": round(tok_stock_mc, 2),
            "benchmark_usd": BENCHMARKS["global_listed_equity_usd"]["value"],
            "share_pct": round((tok_stock_mc / BENCHMARKS["global_listed_equity_usd"]["value"]) * 100, 6),
            "benchmark_note": BENCHMARKS["global_listed_equity_usd"]["source"],
        },
        {
            "slug": "money",
            "title": "Onchain Money (Stables + Treasuries)",
            "onchain_usd": round(money_mc, 2),
            "benchmark_usd": BENCHMARKS["major_m2_usd"]["value"],
            "share_pct": round((money_mc / BENCHMARKS["major_m2_usd"]["value"]) * 100, 4),
            "benchmark_note": BENCHMARKS["major_m2_usd"]["source"],
        },
    ]

    return {
        "ok": True,
        "attribution": ATTRIBUTION,
        "scanned_at": _utc_now(),
        "gold_price_usd": round(gold_px, 2),
        "rwa_category_mcap_usd": round(rwa_total_mc, 2),
        "gold_history_mcap": gold_mc_pts,
        "shares": shares,
        "categories": cat_map,
        "assets": SUPPORTED_ASSETS,
        "api_calls": api_calls,
    }


async def fetch_solana_trades(mint: str) -> Dict[str, Any]:
    """Lightweight live-poll endpoint for latest Solana RWA DEX trades."""
    cred = _load_cg_cred()
    if not cred:
        return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": 401, "trades": []}
    headers = {"x-cg-pro-api-key": cred, "Accept": "application/json"}
    api_calls: List[Dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=12.0) as client:
        st, tr_raw = await _cg_get(
            client, headers, "c_live", "Live Solana trades",
            f"/onchain/networks/solana/tokens/{mint}/trades?per_page=25", api_calls,
        )
    if st in (401, 403):
        return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": st, "trades": []}
    trades: List[Dict[str, Any]] = []
    for tr in ((tr_raw or {}).get("data") or [])[:15]:
        ta = tr.get("attributes") or {}
        trades.append({
            "kind": ta.get("kind") or "swap",
            "volume_usd": round(_safe_float(ta.get("volume_in_usd")), 2),
            "ts": ta.get("block_timestamp") or "",
            "tx_hash": ta.get("tx_hash") or "",
        })
    return {"ok": True, "mint": mint, "trades": trades, "scanned_at": _utc_now()}


async def fetch_all_issuers() -> Dict[str, Any]:
    """On-demand ranking of all RWA issuers by tokenized market cap (4 concurrent calls)."""
    cred = _load_cg_cred()
    if not cred:
        return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": 401, "issuers": [], "api_calls": []}
    headers = {"x-cg-pro-api-key": cred, "Accept": "application/json"}
    api_calls: List[Dict[str, Any]] = []
    async with httpx.AsyncClient(timeout=15.0) as client:
        st, raw_list = await _cg_get(client, headers, "i0", "RWA issuers list", "/rwas/issuers/list", api_calls)
        if st in (401, 403):
            return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": st, "issuers": [], "api_calls": api_calls}
        if st != 200 or not isinstance(raw_list, list):
            return {"ok": False, "error": f"Failed to load issuers list (HTTP {st})", "issuers": [], "api_calls": api_calls}

        sem = asyncio.Semaphore(4)

        async def _one(item: Dict[str, Any]) -> Optional[Dict[str, Any]]:
            iid = str(item.get("id") or "")
            if not iid:
                return None
            async with sem:
                try:
                    resp = await client.get(f"{PRO_API_ROOT}/rwas/issuers/{iid}", headers=headers)
                    if resp.status_code != 200:
                        return None
                    d = resp.json()
                    md = d.get("tokenized_market_data") or d.get("market_data") or {}
                    mc = _extract_usd(d.get("market_cap") if d.get("market_cap") is not None else md.get("market_cap"))
                    vol = _extract_usd(d.get("volume_24h") if d.get("volume_24h") is not None else md.get("total_volume"))
                    chg = round(_safe_float(d.get("market_cap_change_24h") or md.get("market_cap_change_percentage_24h") or md.get("price_change_percentage_24h")), 2)
                    toks = d.get("tokens") or []
                    sol_cnt = sum(1 for t in toks if isinstance(t.get("platforms"), dict) and t["platforms"].get("solana"))
                    return {
                        "id": iid,
                        "name": d.get("name") or item.get("name") or iid,
                        "market_cap_usd": round(mc, 2),
                        "volume_24h_usd": round(vol, 2),
                        "change_24h_pct": chg,
                        "asset_count": len(toks),
                        "solana_count": sol_cnt,
                    }
                except Exception:
                    return None

        results = await asyncio.gather(*[_one(it) for it in raw_list[:40]])
    rows = [r for r in results if r and r["market_cap_usd"] > 0]
    rows.sort(key=lambda x: x["market_cap_usd"], reverse=True)
    return {"ok": True, "count": len(rows), "issuers": rows, "scanned_at": _utc_now(), "api_calls": api_calls}


async def fetch_rwa_asset_detail(asset_id: str = "nvidia") -> Dict[str, Any]:
    """Cross-issuer spread matrix, Solana DEX liquidity, holder concentration, and weekend gap analytics."""
    asset_id = (asset_id or "nvidia").strip().lower()
    cred = _load_cg_cred()
    if not cred:
        return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": 401, "api_calls": []}
    headers = {"x-cg-pro-api-key": cred, "Accept": "application/json"}
    api_calls: List[Dict[str, Any]] = []

    async with httpx.AsyncClient(timeout=15.0) as client:
        st_rwa, rwa = await _cg_get(
            client, headers, "c1", f"RWA asset {asset_id}",
            f"/rwas/{asset_id}?tokens=true&tokenized_market_data=true", api_calls,
        )
        if st_rwa in (401, 403):
            return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": st_rwa, "api_calls": api_calls}
        _, tickers_raw = await _cg_get(
            client, headers, "c2", f"RWA tickers {asset_id}",
            f"/rwas/{asset_id}/tickers?order=volume_desc", api_calls,
        )

        if st_rwa != 200 or not isinstance(rwa, dict):
            return {"ok": False, "error": f"RWA asset '{asset_id}' not returned by CoinGecko (HTTP {st_rwa})", "api_calls": api_calls}

        agg_price = _extract_usd(((rwa.get("tokenized_market_data") or {}).get("current_price")))
        agg_mcap = _extract_usd(((rwa.get("tokenized_market_data") or {}).get("market_cap")))
        agg_vol = _extract_usd(((rwa.get("tokenized_market_data") or {}).get("total_volume")))
        agg_chg_24h = round(_safe_float(((rwa.get("tokenized_market_data") or {}).get("price_change_percentage_24h"))), 2)
        _, rwa_hist = await _cg_get(
            client, headers, "c8", f"RWA combined history {asset_id}",
            f"/rwas/{asset_id}/market_chart?days=max&interval=daily", api_calls,
        )
        hist_prices = [[pt[0], round(_safe_float(pt[1]), 4)] for pt in ((rwa_hist or {}).get("tokenized_prices") or (rwa_hist or {}).get("prices") or []) if len(pt) >= 2]
        hist_mcaps = [[pt[0], round(_safe_float(pt[1]), 2)] for pt in ((rwa_hist or {}).get("tokenized_market_caps") or (rwa_hist or {}).get("market_caps") or []) if len(pt) >= 2]
        raw_issuers = rwa.get("tokens") or []
        coin_ids = [str(x.get("id")) for x in raw_issuers if x.get("id")][:25]

        markets_map: Dict[str, Dict[str, Any]] = {}
        if coin_ids:
            _, mkts = await _cg_get(
                client, headers, "c3", "Issuer market prices",
                f"/coins/markets?vs_currency=usd&ids={','.join(coin_ids)}", api_calls,
            )
            if isinstance(mkts, list):
                for m in mkts:
                    markets_map[str(m.get("id") or "")] = m

        issuers: List[Dict[str, Any]] = []
        primary_sol_mint: Optional[str] = None
        primary_coin_id: Optional[str] = None
        for item in raw_issuers:
            cid = str(item.get("id") or "")
            mkt = markets_map.get(cid) or {}
            px = _safe_float(mkt.get("current_price"))
            mc = _safe_float(mkt.get("market_cap"))
            vol = _safe_float(mkt.get("total_volume"))
            platforms = item.get("platforms") or {}
            sol_mint = platforms.get("solana") or None
            gap_bps, dislocation = compute_spread_bps(px, agg_price)
            raw_iss = item.get("issuer")
            issuer_name = (
                item.get("issuer_name")
                or (raw_iss.get("name") if isinstance(raw_iss, dict) else raw_iss)
                or (item.get("name", "").split()[0] if item.get("name") else "Issuer")
            )
            issuers.append({
                "id": cid,
                "name": item.get("name") or cid,
                "symbol": str(item.get("symbol") or "").upper(),
                "issuer": str(issuer_name),
                "price_usd": round(px, 4),
                "market_cap_usd": round(mc, 2),
                "volume_24h_usd": round(vol, 2),
                "gap_bps": gap_bps,
                "dislocation_alert": dislocation,
                "solana_mint": sol_mint,
                "image": mkt.get("image") or "",
            })
        issuers.sort(key=lambda x: x["market_cap_usd"], reverse=True)

        # Pick primary Solana mint by highest total Solana DEX pool liquidity
        sol_candidates = [x for x in issuers if x.get("solana_mint")][:4]
        best_p_raw: Any = None
        best_liq = -1.0
        if sol_candidates:
            async def _probe_pools(cand: Dict[str, Any]) -> Tuple[Dict[str, Any], Any, float]:
                m_addr = str(cand["solana_mint"])
                _, raw = await _cg_get(
                    client, headers, f"c4_{cand['symbol']}", f"Solana pools {cand['symbol']}",
                    f"/onchain/networks/solana/tokens/{m_addr}/pools?include=base_token,quote_token,dex", api_calls,
                )
                tot = sum(_safe_float((p.get("attributes") or {}).get("reserve_in_usd")) for p in ((raw or {}).get("data") or []))
                return cand, raw, tot

            probed = await asyncio.gather(*[_probe_pools(c) for c in sol_candidates])
            for cand, raw, tot in probed:
                if tot > best_liq:
                    best_liq = tot
                    best_p_raw = raw
                    primary_sol_mint = str(cand["solana_mint"])
                    primary_coin_id = str(cand["id"])
        if not primary_coin_id and issuers:
            primary_coin_id = issuers[0]["id"]

        # Solana pools, holder info, and latest trades for the primary Solana mint
        sol_pools: List[Dict[str, Any]] = []
        holder_stats: Dict[str, Any] = {}
        recent_trades: List[Dict[str, Any]] = []
        if primary_sol_mint:
            p_raw = best_p_raw
            dex_map: Dict[str, str] = {}
            for inc in ((p_raw or {}).get("included") or []):
                if inc.get("type") == "dex":
                    dex_map[str(inc.get("id") or "")] = str(((inc.get("attributes") or {}).get("name")) or inc.get("id") or "DEX")
            for p in ((p_raw or {}).get("data") or [])[:15]:
                a = p.get("attributes") or {}
                liq = round(_safe_float(a.get("reserve_in_usd")), 2)
                if liq < 100.0:
                    continue
                dex_id = str((((p.get("relationships") or {}).get("dex") or {}).get("data") or {}).get("id") or "")
                tx24 = (a.get("transactions") or {}).get("h24") or {}
                sol_pools.append({
                    "name": a.get("name") or "Pool",
                    "dex": dex_map.get(dex_id) or dex_id or "Solana DEX",
                    "address": a.get("address") or "",
                    "liquidity_usd": liq,
                    "volume_24h_usd": round(_safe_float((a.get("volume_usd") or {}).get("h24")), 2),
                    "buys_24h": int(tx24.get("buys") or 0),
                    "sells_24h": int(tx24.get("sells") or 0),
                    "change_24h_pct": round(_safe_float((a.get("price_change_percentage") or {}).get("h24")), 2),
                })
                if len(sol_pools) >= 10:
                    break

            _, info_raw = await _cg_get(
                client, headers, "c5", "Solana RWA holder info",
                f"/onchain/networks/solana/tokens/{primary_sol_mint}/info", api_calls,
            )
            ia = ((info_raw or {}).get("data") or {}).get("attributes") or {}
            holders = ia.get("holders") or {}
            dist = holders.get("distribution_percentage") or {}
            holder_stats = {
                "mint": primary_sol_mint,
                "holder_count": holders.get("count"),
                "top_10_pct": round(_safe_float(dist.get("top_10")), 1),
                "mid_11_20_pct": round(_safe_float(dist.get("11_20")), 1),
                "mid_21_40_pct": round(_safe_float(dist.get("21_40")), 1),
                "rest_pct": round(_safe_float(dist.get("rest")), 1),
                "gt_score": round(_safe_float(ia.get("gt_score")), 1),
                "mint_authority": ia.get("mint_authority"),
                "freeze_authority": ia.get("freeze_authority"),
            }

            _, tr_raw = await _cg_get(
                client, headers, "c6", "Solana RWA recent trades",
                f"/onchain/networks/solana/tokens/{primary_sol_mint}/trades?per_page=15", api_calls,
            )
            for tr in ((tr_raw or {}).get("data") or [])[:12]:
                ta = tr.get("attributes") or {}
                recent_trades.append({
                    "kind": ta.get("kind") or "swap",
                    "volume_usd": round(_safe_float(ta.get("volume_in_usd")), 2),
                    "ts": ta.get("block_timestamp") or "",
                    "tx_hash": ta.get("tx_hash") or "",
                })

        # Closed-market weekend gap analytics (30d hourly)
        session_moves = {"nyse_open": 0.0, "weeknight": 0.0, "weekend": 0.0}
        session_counts = {"nyse_open": 0, "weeknight": 0, "weekend": 0}
        weekend_windows: List[Dict[str, Any]] = []
        chart_series: List[Dict[str, Any]] = []
        if primary_coin_id:
            _, ch_raw = await _cg_get(
                client, headers, "c7", "30d hourly session chart",
                f"/coins/{primary_coin_id}/market_chart?vs_currency=usd&days=30", api_calls,
            )
            pts = (ch_raw or {}).get("prices") or []
            in_wknd = False
            wk_start_ts, wk_start_px = 0.0, 0.0
            for idx in range(1, len(pts)):
                prev_px = _safe_float(pts[idx - 1][1])
                curr_ts, curr_px = _safe_float(pts[idx][0]), _safe_float(pts[idx][1])
                sess = _classify_nyse_session(curr_ts)
                if prev_px > 0 and curr_px > 0:
                    abs_ret = abs((curr_px - prev_px) / prev_px) * 100.0
                    session_moves[sess] += abs_ret
                    session_counts[sess] += 1
                if sess == "weekend" and not in_wknd and prev_px > 0:
                    in_wknd = True
                    wk_start_ts, wk_start_px = curr_ts, prev_px
                elif sess != "weekend" and in_wknd and wk_start_px > 0:
                    in_wknd = False
                    s_lbl = datetime.fromtimestamp(wk_start_ts / 1000.0, tz=timezone.utc).strftime("%b %d")
                    e_lbl = datetime.fromtimestamp(curr_ts / 1000.0, tz=timezone.utc).strftime("%b %d")
                    mv = round(((curr_px - wk_start_px) / wk_start_px) * 100.0, 2)
                    weekend_windows.append({"window": f"{s_lbl} -> {e_lbl} (Weekend)", "from_usd": round(wk_start_px, 2), "to_usd": round(curr_px, 2), "move_pct": mv})
            step = max(1, len(pts) // 80)
            for pt in pts[::step]:
                if len(pt) >= 2:
                    chart_series.append({"ts": pt[0], "price": round(_safe_float(pt[1]), 4), "session": _classify_nyse_session(_safe_float(pt[0]))})

        total_move = sum(session_moves.values()) or 1.0
        nyse_pct = round((session_moves["nyse_open"] / total_move) * 100, 1)
        wknd_pct = round((session_moves["weekend"] / total_move) * 100, 1)
        wknt_pct = round(max(0.0, 100.0 - nyse_pct - wknd_pct), 1)
        session_split = {
            "nyse_open_pct": nyse_pct,
            "weeknight_pct": wknt_pct,
            "weekend_pct": wknd_pct,
            "closed_market_pct": round(100.0 - nyse_pct, 1),
            "avg_hr_open": round(session_moves["nyse_open"] / max(1, session_counts["nyse_open"]), 3),
            "avg_hr_weeknight": round(session_moves["weeknight"] / max(1, session_counts["weeknight"]), 3),
            "avg_hr_weekend": round(session_moves["weekend"] / max(1, session_counts["weekend"]), 3),
        }

        # Top venues (Solana pinned first, with venue_type & clean symbol pairs)
        mint_to_sym: Dict[str, str] = {
            "epjfwdd5aufqssqem2qn1xzybapc8g4weggkzwytdt1v": "USDC",
            "so11111111111111111111111111111111111111112": "SOL",
            "es9vmfrzacermjfrf4h2fyd4kconky11mcce8benwnyb": "USDT",
        }
        for x in issuers:
            if x.get("solana_mint"):
                mint_to_sym[str(x["solana_mint"]).lower()] = str(x.get("symbol") or "RWA")
        sol_mints_lower = {str(x["solana_mint"]).lower() for x in issuers if x.get("solana_mint")}
        venues: List[Dict[str, Any]] = []
        for tk in ((tickers_raw or {}).get("tickers") or [])[:60]:
            base_raw = str(tk.get("base") or "")
            target_raw = str(tk.get("target") or "")
            base_l, target_l = base_raw.lower(), target_raw.lower()
            mkt_name = str((tk.get("market") or {}).get("name") or "Exchange")
            is_sol = (base_l in sol_mints_lower) or (target_l in sol_mints_lower) or ("solana" in mkt_name.lower()) or any(d in mkt_name.lower() for d in ("raydium", "orca", "meteora", "byreal"))
            is_dex = is_sol or base_l.startswith("0x") or target_l.startswith("0x") or any(d in mkt_name.lower() for d in ("uniswap", "pancake", "aero", "curve", "swap"))
            vtype = "solana" if is_sol else ("other_dex" if is_dex else "cex")
            b_disp = mint_to_sym.get(base_l) or (base_raw[:6] if len(base_raw) > 12 else base_raw)
            t_disp = mint_to_sym.get(target_l) or (target_raw[:6] if len(target_raw) > 12 else target_raw)
            venues.append({
                "market": mkt_name,
                "pair": f"{b_disp} / {t_disp}",
                "price_usd": round(_safe_float((tk.get("converted_last") or {}).get("usd")), 4),
                "volume_usd": round(_safe_float((tk.get("converted_volume") or {}).get("usd")), 2),
                "spread_pct": round(_safe_float(tk.get("bid_ask_spread_percentage")), 2),
                "is_solana": is_sol,
                "venue_type": vtype,
            })
        venues.sort(key=lambda v: (not v["is_solana"], -v["volume_usd"]))

    return {
        "ok": True,
        "attribution": ATTRIBUTION,
        "scanned_at": _utc_now(),
        "asset": {
            "id": asset_id,
            "name": rwa.get("name") or asset_id,
            "aggregated_price_usd": round(agg_price, 4),
            "aggregated_mcap_usd": round(agg_mcap, 2),
            "aggregated_volume_usd": round(agg_vol, 2),
            "change_24h_pct": agg_chg_24h,
            "issuer_count": len(issuers),
            "dislocation_count": sum(1 for x in issuers if x["dislocation_alert"]),
        },
        "history_prices": hist_prices,
        "history_mcaps": hist_mcaps,
        "issuers": issuers,
        "solana_pools": sol_pools,
        "holder_stats": holder_stats,
        "recent_trades": recent_trades,
        "session_split": session_split,
        "weekend_windows": list(reversed(weekend_windows))[:4],
        "chart_series": chart_series,
        "venues": venues[:20],
        "api_calls": api_calls,
    }


async def fetch_all_assets_matrix() -> Dict[str, Any]:
    """Cross-asset scanner comparing all 6 RWAs on bps dislocation, weekend gap, and Solana depth."""
    cred = _load_cg_cred()
    if not cred:
        return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": 401, "rows": []}
    sem = asyncio.Semaphore(2)

    async def _scan_one(meta: Dict[str, str]) -> Optional[Dict[str, Any]]:
        async with sem:
            d = await fetch_rwa_asset_detail(meta["id"])
            if not d.get("ok"):
                return None
            a = d.get("asset") or {}
            iss = d.get("issuers") or []
            sp = d.get("session_split") or {}
            wks = d.get("weekend_windows") or []
            pools = d.get("solana_pools") or []
            venues = d.get("venues") or []
            gaps = [x["gap_bps"] for x in iss if x.get("gap_bps") is not None]
            max_gap = max(gaps, key=lambda v: abs(v)) if gaps else 0.0
            sol_liq = sum(_safe_float(p.get("liquidity_usd")) for p in pools)
            tot_v = sum(_safe_float(v.get("volume_usd")) for v in venues)
            sol_v = sum(_safe_float(v.get("volume_usd")) for v in venues if v.get("is_solana"))
            sol_share = round((sol_v / tot_v) * 100.0, 1) if tot_v > 0 else 0.0
            return {
                "id": meta["id"],
                "label": meta["label"],
                "price_usd": a.get("aggregated_price_usd", 0.0),
                "change_24h_pct": a.get("change_24h_pct", 0.0),
                "mcap_usd": a.get("aggregated_mcap_usd", 0.0),
                "issuer_count": a.get("issuer_count", 0),
                "max_gap_bps": round(max_gap, 1),
                "dislocation_count": a.get("dislocation_count", 0),
                "closed_market_pct": sp.get("closed_market_pct", 0.0),
                "last_weekend_pct": wks[0]["move_pct"] if wks else None,
                "solana_pools": len(pools),
                "solana_liq_usd": round(sol_liq, 2),
                "solana_vol_share_pct": sol_share,
            }

    results = await asyncio.gather(*[_scan_one(m) for m in SUPPORTED_ASSETS])
    rows = [r for r in results if r]
    rows.sort(key=lambda r: abs(r["max_gap_bps"]), reverse=True)
    return {"ok": True, "count": len(rows), "rows": rows, "scanned_at": _utc_now()}


async def weekend_gap_scorecard(asset_id: str = "nvidia", weekends: int = 8) -> Dict[str, Any]:
    """Score whether weekend price discovery holds 1h after Monday NYSE open per Solana issuer."""
    asset_id = (asset_id or "nvidia").strip().lower()
    cred = _load_cg_cred()
    if not cred:
        return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": 401, "issuers": []}
    headers = {"x-cg-pro-api-key": cred, "Accept": "application/json"}
    api_calls: List[Dict[str, Any]] = []
    days_req = min(90, max(30, weekends * 8))

    async with httpx.AsyncClient(timeout=15.0) as client:
        st, rwa = await _cg_get(
            client, headers, "sc0", f"RWA asset {asset_id}",
            f"/rwas/{asset_id}?tokens=true&tokenized_market_data=true", api_calls,
        )
        if st in (401, 403):
            return {"ok": False, "error": "CoinGecko Analyst key required for /rwas endpoints", "code": st, "issuers": []}
        if st != 200 or not isinstance(rwa, dict):
            return {"ok": False, "error": f"RWA asset '{asset_id}' not returned (HTTP {st})", "issuers": []}

        sol_items = [
            x for x in (rwa.get("tokens") or [])
            if isinstance(x.get("platforms"), dict) and x["platforms"].get("solana") and x.get("id")
        ][:6]

        sem = asyncio.Semaphore(3)

        async def _eval_issuer(item: Dict[str, Any]) -> Dict[str, Any]:
            cid = str(item.get("id") or "")
            raw_iss = item.get("issuer")
            iss_name = (
                item.get("issuer_name")
                or (raw_iss.get("name") if isinstance(raw_iss, dict) else raw_iss)
                or item.get("name")
                or cid
            )
            async with sem:
                _, ch = await _cg_get(
                    client, headers, f"sc_{cid}", f"Hourly chart {cid}",
                    f"/coins/{cid}/market_chart?vs_currency=usd&days={days_req}", api_calls,
                )
            pts = (ch or {}).get("prices") or []
            stats = score_weekend_series(pts, max_weekends=weekends)
            return {
                "id": cid,
                "issuer": str(iss_name),
                "symbol": str(item.get("symbol") or "").upper(),
                "solana_mint": str((item.get("platforms") or {}).get("solana") or ""),
                "weekends_scored": stats["weekends_scored"],
                "held_count": stats["held_count"],
                "hold_rate_pct": stats["hold_rate_pct"],
                "avg_abs_weekend_bps": stats["avg_abs_weekend_bps"],
                "avg_abs_open_bps": stats["avg_abs_open_bps"],
                "sufficient_sample": stats["sufficient_sample"],
                "most_reliable": False,
            }

        rows = list(await asyncio.gather(*[_eval_issuer(it) for it in sol_items]))

    eligible = [r for r in rows if r["sufficient_sample"] and r["hold_rate_pct"] is not None]
    if eligible:
        best = max(eligible, key=lambda r: (r["hold_rate_pct"], r["weekends_scored"]))
        best["most_reliable"] = True
    rows.sort(key=lambda r: (not r["sufficient_sample"], -(r["hold_rate_pct"] or -1.0)))
    return {
        "ok": True,
        "asset_id": asset_id,
        "weekends_requested": weekends,
        "issuers": rows,
        "scanned_at": _utc_now(),
        "api_calls": api_calls,
    }
