
"""Alpaca market-data access with safe batching and pagination."""

from datetime import datetime, timedelta, timezone
import time

import pandas as pd
import requests

from apex_config import (
    ALPACA_API_KEY,
    ALPACA_SECRET_KEY,
    ALPACA_DATA_URL,
    ALPACA_FEED,
    TIMEFRAME,
    LOOKBACK_DAYS,
    BATCH_SIZE,
)

# Never send more than 50 symbols in one request.
MAX_BATCH_SIZE = 50

MAX_RETRIES = 3


def fetch_bars(symbols):
    if not ALPACA_API_KEY or not ALPACA_SECRET_KEY:
        raise RuntimeError(
            "Set ALPACA_API_KEY and ALPACA_SECRET_KEY in GitHub Secrets."
        )

    headers = {
        "APCA-API-KEY-ID": ALPACA_API_KEY,
        "APCA-API-SECRET-KEY": ALPACA_SECRET_KEY,
    }

    start = (
        datetime.now(timezone.utc)
        - timedelta(days=LOOKBACK_DAYS)
    ).isoformat()

    collected = {}

    batch_size = min(
        max(1, int(BATCH_SIZE)),
        MAX_BATCH_SIZE
    )

    total_batches = (
        len(symbols) + batch_size - 1
    ) // batch_size

    print(f"Fetching {len(symbols)} symbols.")
    print(f"Using batches of {batch_size}.")
    print(f"Total batches: {total_batches}")

    for offset in range(0, len(symbols), batch_size):

        batch = symbols[offset:offset + batch_size]
        batch_number = offset // batch_size + 1

        print(
            f"Downloading batch {batch_number}/{total_batches} "
            f"({len(batch)} symbols)"
        )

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

            response = None

            for attempt in range(MAX_RETRIES):
                response = requests.get(
                    f"{ALPACA_DATA_URL}/v2/stocks/bars",
                    headers=headers,
                    params=request_params,
                    timeout=60,
                )

                if response.status_code == 200:
                    break

                if response.status_code in (429, 500, 502, 503, 504):
                    wait = 5 * (attempt + 1)
                    print(
                        f"Temporary Alpaca error "
                        f"{response.status_code}. "
                        f"Retrying in {wait} seconds."
                    )
                    time.sleep(wait)
                    continue

                raise RuntimeError(
                    f"Alpaca request failed: "
                    f"HTTP {response.status_code}\n"
                    f"Batch: {batch}\n"
                    f"Response: {response.text[:2000]}"
                )

            if response is None or response.status_code != 200:
                raise RuntimeError(
                    f"Alpaca failed after {MAX_RETRIES} attempts. "
                    f"Batch {batch_number}."
                )

            payload = response.json()

            for symbol, rows in payload.get("bars", {}).items():

                if not rows:
                    continue

                frame = pd.DataFrame(rows)

                frame["t"] = pd.to_datetime(
                    frame["t"],
                    utc=True
                )

                for col in ("o", "h", "l", "c", "v", "vw", "n"):
                    if col in frame.columns:
                        frame[col] = pd.to_numeric(
                            frame[col],
                            errors="coerce"
                        )

                collected[symbol] = pd.concat(
                    [
                        collected.get(
                            symbol,
                            pd.DataFrame()
                        ),
                        frame,
                    ],
                    ignore_index=True,
                ).drop_duplicates(
                    "t"
                ).sort_values(
                    "t"
                ).reset_index(drop=True)

            page_token = payload.get("next_page_token")

            if not page_token:
                break

            time.sleep(0.2)

        time.sleep(0.2)

    print(
        f"Download complete. "
        f"Received data for {len(collected)} symbols."
    )

    return collected
