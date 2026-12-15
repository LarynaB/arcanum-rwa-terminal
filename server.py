"""Standalone FastAPI server for Arcanum RWA Spread & Weekend Gap Terminal."""

import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
import uvicorn

from rwa_engine import fetch_all_issuers, fetch_rwa_asset_detail, fetch_rwa_overview, fetch_solana_trades

app = FastAPI(title="Arcanum RWA Spread & Weekend Gap Terminal", version="1.0.0")
INDEX_PATH = Path(__file__).resolve().parent / "index.html"


@app.get("/", response_class=HTMLResponse)
async def home():
    return INDEX_PATH.read_text(encoding="utf-8")


@app.get("/api/rwa/overview")
async def api_overview():
    return await fetch_rwa_overview()


@app.get("/api/rwa/asset/{asset_id}")
async def api_asset(asset_id: str = "nvidia"):
    return await fetch_rwa_asset_detail(asset_id)


@app.get("/api/rwa/trades/{mint}")
async def api_trades(mint: str):
    return await fetch_solana_trades(mint)


@app.get("/api/rwa/issuers")
async def api_issuers():
    return await fetch_all_issuers()


@app.get("/health")
async def health():
    return {"ok": True, "service": "arcanum-rwa-terminal"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8020")))
