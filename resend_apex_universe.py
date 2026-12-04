"""Refresh the combined S&P 500 and Nasdaq-100 ticker universe."""
import pandas as pd

def get_sp500():
    tables = pd.read_html(
        "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies",
        storage_options={"User-Agent": "Mozilla/5.0 ApexScanner/2.0"},
    )
    return set(tables[0]["Symbol"].astype(str).str.replace(".", "-", regex=False))

def get_nasdaq100():
    tables = pd.read_html(
        "https://en.wikipedia.org/wiki/Nasdaq-100",
        storage_options={"User-Agent": "Mozilla/5.0 ApexScanner/2.0"},
    )
    for table in tables:
        for col in table.columns:
            values = table[col].astype(str)
            matches = values.str.fullmatch(r"[A-Z][A-Z0-9.-]{0,9}")
            if matches.sum() >= 80:
                return set(values[matches].str.replace(".", "-", regex=False))
    raise RuntimeError("Could not identify Nasdaq-100 ticker column.")

def main():
    symbols = sorted(get_sp500() | get_nasdaq100())
    if len(symbols) < 450:
        raise RuntimeError(f"Universe unexpectedly small ({len(symbols)}); refusing to overwrite.")
    with open("apex_v2_symbols.txt", "w", encoding="utf-8") as f:
        f.write("\n".join(symbols) + "\n")
    print(f"Saved {len(symbols)} unique S&P 500 + Nasdaq-100 tickers.")

if __name__ == "__main__":
    main()
