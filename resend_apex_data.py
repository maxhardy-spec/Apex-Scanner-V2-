"""Alpaca market-data access with batching and pagination."""
from datetime import datetime, timedelta, timezone
import time
import pandas as pd
import requests

from apex_config import (
    ALPACA_API_KEY, ALPACA_SECRET_KEY, ALPACA_DATA_URL,
    ALPACA_FEED, TIMEFRAME, LOOKBACK_DAYS, BATCH_SIZE,
)

def fetch_bars(symbols):
    if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
        raise RuntimeError("Set ALPACA_API_KEY and ALPACA_SECRET_KEY in GitHub Secrets.")
    headers = {
        "APCA-API-KEY-ID": ALPACA_API_KEY,
        "APCA-API-SECRET-KEY": ALPACA_SECRET_KEY,
    }
    start = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).isoformat()
    collected = {}

    for offset in range(0, len(symbols), BATCH_SIZE):
        batch = symbols[offset:offset + BATCH_SIZE]
        params = {
            "symbols": ",".join(batch),
            "timeframe": TIMEFRAME,
            "start": start,
            "limit": 10000,
            "adjustment": "split",
            "feed": ALPACA_FEED,
            "sort": "asc",
        }
        page_token = None
        while True:
            request_params = dict(params)
            if page_token:
                request_params["page_token"] = page_token
            response = requests.get(
                f"{ALPACA_DATA_URL}/v2/stocks/bars",
                headers=headers,
                params=request_params,
                timeout=60,
            )
            if response.status_code == 429:
                time.sleep(10)
                response = requests.get(
                    f"{ALPACA_DATA_URL}/v2/stocks/bars",
                    headers=headers,
                    params=request_params,
                    timeout=60,
                )
            response.raise_for_status()
            payload = response.json()
            for symbol, rows in payload.get("bars", {}).items():
                if not rows:
                    continue
                frame = pd.DataFrame(rows)
                frame["t"] = pd.to_datetime(frame["t"], utc=True)
                for col in ("o", "h", "l", "c", "v", "vw", "n"):
                    if col in frame:
                        frame[col] = pd.to_numeric(frame[col], errors="coerce")
                collected[symbol] = pd.concat(
                    [collected.get(symbol, pd.DataFrame()), frame],
                    ignore_index=True,
                ).drop_duplicates("t").sort_values("t").reset_index(drop=True)
            page_token = payload.get("next_page_token")
            if not page_token:
                break
            time.sleep(0.2)
        time.sleep(0.2)
    return collected
