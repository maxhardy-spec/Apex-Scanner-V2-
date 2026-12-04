
"""Apex Scanner V2 — Stock Universe Refresh"""

import re
import requests
import pandas as pd

from io import StringIO
from pathlib import Path

HEADERS = {
    "User-Agent": "Mozilla/5.0 ApexScanner/2.0"
}

SP500_URL = (
    "https://en.wikipedia.org/wiki/"
    "List_of_S%26P_500_companies"
)

NASDAQ_URL = (
    "https://en.wikipedia.org/wiki/"
    "List_of_NASDAQ-100_companies"
)

OUTPUT_FILE = Path("apex_v2_symbols.txt")


def download_tables(url):
    response = requests.get(
        url,
        headers=HEADERS,
        timeout=30
    )

    response.raise_for_status()

    return pd.read_html(StringIO(response.text))


def clean_symbols(values):
    symbols = set()

    for value in values:
        value = str(value).strip().upper()

        # Remove Wikipedia reference markers.
        value = re.sub(r"\[.*?\]", "", value)

        # Convert share-class tickers to Alpaca format.
        # Examples: BF-B -> BF.B, BRK-B -> BRK.B
        value = value.replace("-", ".")
        
        # Accept standard US stock ticker formats.
        if re.fullmatch(r"[A-Z][A-Z0-9]*(?:\.[A-Z])?", value):
            symbols.add(value)

    return symbols


def find_ticker_table(tables, source, minimum, maximum):
    for table in tables:

        for column in table.columns:

            column_name = str(column).lower()

            if isinstance(column, tuple):
                column_name = " ".join(
                    str(part).lower()
                    for part in column
                )

            if "ticker" in column_name or "symbol" in column_name:

                symbols = clean_symbols(
                    table[column].dropna()
                )

                if minimum <= len(symbols) <= maximum:
                    print(
                        f"{source}: identified ticker column "
                        f"with {len(symbols)} symbols"
                    )

                    return symbols

    raise RuntimeError(
        f"Could not identify ticker data for {source}. "
        "Check whether the source webpage changed."
    )


def get_sp500():
    print("Downloading S&P 500...")

    tables = download_tables(SP500_URL)

    return find_ticker_table(
        tables,
        "S&P 500",
        400,
        600
    )


def get_nasdaq100():
    print("Downloading Nasdaq-100...")

    tables = download_tables(NASDAQ_URL)

    return find_ticker_table(
        tables,
        "Nasdaq-100",
        80,
        120
    )


def main():
    print("Starting Apex V2 universe refresh")

    sp500 = get_sp500()
    nasdaq100 = get_nasdaq100()

    symbols = sorted(sp500 | nasdaq100)

    if len(sp500) < 400:
        raise RuntimeError("S&P 500 list is incomplete.")

    if len(nasdaq100) < 80:
        raise RuntimeError("Nasdaq-100 list is incomplete.")

    if len(symbols) < 450:
        raise RuntimeError(
            f"Combined universe unexpectedly small: {len(symbols)}"
        )

    OUTPUT_FILE.write_text(
        "\n".join(symbols) + "\n",
        encoding="utf-8"
    )

    print("--------------------------------")
    print("APEX V2 UNIVERSE REFRESH COMPLETE")
    print(f"S&P 500 symbols: {len(sp500)}")
    print(f"Nasdaq-100 symbols: {len(nasdaq100)}")
    print(f"Combined unique symbols: {len(symbols)}")
    print(f"Saved to: {OUTPUT_FILE}")
    print("--------------------------------")


if __name__ == "__main__":
    main()

