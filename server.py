"""Standalone FastAPI server for Arcanum RWA Spread & Weekend Gap Terminal."""

import asyncio
import os
import re
import time
from pathlib import Path
from typing import Any, Awaitable, Callable, Dict, Tuple

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
import uvicorn

try:
    from rwa_engine import (
        SUPPORTED_ASSETS,
        fetch_all_assets_matrix,
        fetch_all_issuers,
        fetch_rwa_asset_detail,
        fetch_rwa_overview,
        fetch_solana_trades,
        weekend_gap_scorecard,
    )
except ImportError:
    from .rwa_engine import (
        SUPPORTED_ASSETS,
        fetch_all_assets_matrix,
        fetch_all_issuers,
        fetch_rwa_asset_detail,
        fetch_rwa_overview,
        fetch_solana_trades,
        weekend_gap_scorecard,
    )

app = FastAPI(title="Arcanum RWA Spread & Weekend Gap Terminal", version="1.0.0")
INDEX_PATH = Path(__file__).resolve().parent / "index.html"

VALID_ASSET_IDS = {a["id"] for a in SUPPORTED_ASSETS}
BASE58_MINT_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

CACHE_TTL_SEC = 60.0
_CACHE: Dict[str, Tuple[float, Any]] = {}
_CONCURRENCY = asyncio.Semaphore(6)


async def _cached_call(cache_id: str, ttl: float, fn: Callable[[], Awaitable[Dict[str, Any]]]) -> Dict[str, Any]:
    now = time.monotonic()
    hit = _CACHE.get(cache_id)
    if hit and (now - hit[0]) < ttl:
        return hit[1]
    async with _CONCURRENCY:
        now = time.monotonic()
        hit = _CACHE.get(cache_id)
        if hit and (now - hit[0]) < ttl:
            return hit[1]
        res = await fn()
        if isinstance(res, dict) and res.get("ok"):
            _CACHE[cache_id] = (time.monotonic(), res)
        return res


@app.get("/", response_class=HTMLResponse)
async def home() -> str:
    return INDEX_PATH.read_text(encoding="utf-8")


@app.get("/api/rwa/overview")
async def api_overview() -> Dict[str, Any]:
    return await _cached_call("overview", CACHE_TTL_SEC, fetch_rwa_overview)


@app.get("/api/rwa/asset/{asset_id}")
async def api_asset(asset_id: str = "nvidia") -> Dict[str, Any]:
    clean_id = (asset_id or "").strip().lower()
    if clean_id not in VALID_ASSET_IDS:
        raise HTTPException(status_code=400, detail=f"Unsupported asset_id '{asset_id}'. Allowed: {sorted(VALID_ASSET_IDS)}")
    return await _cached_call(f"asset:{clean_id}", CACHE_TTL_SEC, lambda: fetch_rwa_asset_detail(clean_id))


@app.get("/api/rwa/trades/{mint}")
async def api_trades(mint: str) -> Dict[str, Any]:
    clean_mint = (mint or "").strip()
    if not BASE58_MINT_RE.match(clean_mint):
        raise HTTPException(status_code=400, detail="Invalid Solana mint address (expected base58, 32-44 chars).")
    return await _cached_call(f"trades:{clean_mint}", 5.0, lambda: fetch_solana_trades(clean_mint))


@app.get("/api/rwa/issuers")
async def api_issuers() -> Dict[str, Any]:
    return await _cached_call("issuers", CACHE_TTL_SEC, fetch_all_issuers)


@app.get("/api/rwa/matrix")
async def api_matrix() -> Dict[str, Any]:
    return await _cached_call("matrix", 120.0, fetch_all_assets_matrix)


@app.get("/api/rwa/weekend-scorecard/{asset_id}")
async def api_weekend_scorecard(asset_id: str = "nvidia", weekends: int = 8) -> Dict[str, Any]:
    clean_id = (asset_id or "").strip().lower()
    if clean_id not in VALID_ASSET_IDS:
        raise HTTPException(status_code=400, detail=f"Unsupported asset_id '{asset_id}'. Allowed: {sorted(VALID_ASSET_IDS)}")
    wk = max(1, min(12, int(weekends)))
    return await _cached_call(f"scorecard:{clean_id}:{wk}", CACHE_TTL_SEC, lambda: weekend_gap_scorecard(clean_id, wk))


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {"ok": True, "service": "arcanum-rwa-terminal"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8020")))
