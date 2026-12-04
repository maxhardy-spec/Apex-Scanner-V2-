
"""Apex Scanner V2 — Signal Lifecycle, Breakout Timing and Statistics."""

import json
from pathlib import Path
from datetime import datetime, timezone

import pandas as pd

from apex_config import (
    HISTORY_FILE,
    STATE_FILE,
    OUTCOME_HORIZON_BARS,
    HISTORICAL_MIN_MATCHES,
    FAILED_BREAKOUT_BARS,
)

HISTORY_COLUMNS = [
    "signal_id",
    "symbol",
    "signal_time",
    "signal_price",
    "score",
    "distance_pct",
    "atr_pct",
    "rvol",
    "status",
    "breakout_time",
    "breakout_price",
    "bars_to_breakout",
    "failed",
    "max_favorable_pct",
    "max_adverse_pct",
    "evaluated",
]


def load_state():
    try:
        state = json.loads(Path(STATE_FILE).read_text())

        state.setdefault("sent", {})
        state.setdefault("active_signals", {})
        state.setdefault("last_run", None)

        return state

    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "sent": {},
            "active_signals": {},
            "last_run": None,
        }


def save_state(state):
    Path(STATE_FILE).write_text(
        json.dumps(state, indent=2, sort_keys=True)
    )


def load_history():
    path = Path(HISTORY_FILE)

    if not path.exists():
        return pd.DataFrame(columns=HISTORY_COLUMNS)

    history = pd.read_csv(path)

    for column in HISTORY_COLUMNS:
        if column not in history.columns:
            history[column] = None

    return history[HISTORY_COLUMNS]


def save_history(history):
    history.to_csv(HISTORY_FILE, index=False)


def estimate_time_to_breakout(
    history,
    score,
    distance_pct,
    atr_pct,
):
    """
    Estimate potential breakout timing from comparable
    completed historical setups.

    Each bar represents five minutes.
    """

    empty_result = {
        "matches": 0,
        "median_minutes": None,
        "range_minutes": None,
    }

    if history.empty:
        return empty_result

    h = history.copy()

    numeric_columns = [
        "bars_to_breakout",
        "score",
        "distance_pct",
        "atr_pct",
    ]

    for column in numeric_columns:
        h[column] = pd.to_numeric(
            h[column],
            errors="coerce",
        )

    h["status"] = h["status"].astype(str).str.upper()

    # Only completed successful breakouts.
    h = h[
        (h["status"] == "BREAKOUT")
        & (h["bars_to_breakout"] > 0)
        & h["bars_to_breakout"].notna()
    ]

    if h.empty:
        return empty_result

    # Find historically similar setups.
    h = h[
        (h["score"].between(score - 12, score + 12))
        & (
            (h["distance_pct"] - distance_pct).abs()
            <= 1.0
        )
        & (
            (h["atr_pct"] - atr_pct).abs()
            <= max(0.75, atr_pct * 0.5)
        )
    ]

    matches = len(h)

    if matches < HISTORICAL_MIN_MATCHES:
        return {
            "matches": int(matches),
            "median_minutes": None,
            "range_minutes": None,
        }

    # Five-minute timeframe.
    minutes = h["bars_to_breakout"] * 5

    return {
        "matches": int(matches),
        "median_minutes": int(round(minutes.median())),
        "range_minutes": [
            int(round(minutes.quantile(0.25))),
            int(round(minutes.quantile(0.75))),
        ],
    }


def register_signal(state, result):
    """Register one active setup per symbol."""

    active = state.setdefault("active_signals", {})
    symbol = result["symbol"]

    # Prevent duplicate active signals.
    for signal_id, signal in active.items():
        if signal.get("symbol") == symbol:
            return signal_id

    signal_id = f'{symbol}|{result["bar_time"]}'

    active[signal_id] = {
        "symbol": symbol,
        "signal_time": result["bar_time"],
        "signal_price": float(result["price"]),
        "score": int(result["score"]),
        "distance_pct": float(result["distance_pct"]),
        "atr_pct": float(result["atr_pct"]),
        "rvol": float(result["rvol"]),
        "resistance": float(result["resistance"]),
        "status": "PREBREAKOUT",
        "bars_seen": 0,
        "last_bar_time": result["bar_time"],
        "high_after": float(result["price"]),
        "low_after": float(result["price"]),
        "below_resistance_bars": 0,
    }

    return signal_id


def update_active_signals(state, current_results):
    """Track active signals and record completed outcomes."""

    history = load_history()
    active = state.setdefault("active_signals", {})
    completed_rows = []

    for signal_id, signal in list(active.items()):

        symbol = signal["symbol"]
        result = current_results.get(symbol)

        if not result:
            continue

        bar_time = result["bar_time"]

        # Count each completed bar only once.
        if signal.get("last_bar_time") == bar_time:
            continue

        signal["last_bar_time"] = bar_time
        signal["bars_seen"] = int(signal.get("bars_seen", 0)) + 1

        price = float(result["price"])

        signal["high_after"] = max(
            float(signal["high_after"]),
            price,
        )

        signal["low_after"] = min(
            float(signal["low_after"]),
            price,
        )

        resistance = float(
            signal.get("resistance", result["resistance"])
        )

        # Detect first breakout.
        if signal["status"] == "PREBREAKOUT":

            if price > resistance:
                signal["status"] = "BREAKOUT"
                signal["breakout_time"] = bar_time
                signal["breakout_price"] = price
                signal["bars_to_breakout"] = signal["bars_seen"]
                signal["below_resistance_bars"] = 0

        # Continue monitoring after breakout.
        elif signal["status"] == "BREAKOUT":

            if price < resistance:
                signal["below_resistance_bars"] = (
                    int(signal.get("below_resistance_bars", 0)) + 1
                )
            else:
                signal["below_resistance_bars"] = 0

            if (
                signal["below_resistance_bars"]
                >= FAILED_BREAKOUT_BARS
            ):
                signal["status"] = "FAILED"

        # Finish only when the outcome is determined.
        finished = (
            signal["status"] == "FAILED"
            or signal["bars_seen"] >= OUTCOME_HORIZON_BARS
        )

        if not finished:
            continue

        if signal["status"] == "PREBREAKOUT":
            signal["status"] = "EXPIRED"

        entry = float(signal["signal_price"])

        favorable = (
            float(signal["high_after"]) / entry - 1
        ) * 100

        adverse = (
            float(signal["low_after"]) / entry - 1
        ) * 100

        completed_rows.append({
            "signal_id": signal_id,
            "symbol": symbol,
            "signal_time": signal["signal_time"],
            "signal_price": entry,
            "score": signal["score"],
            "distance_pct": signal["distance_pct"],
            "atr_pct": signal["atr_pct"],
            "rvol": signal["rvol"],
            "status": signal["status"],
            "breakout_time": signal.get("breakout_time", ""),
            "breakout_price": signal.get("breakout_price", ""),
            "bars_to_breakout": signal.get("bars_to_breakout", ""),
            "failed": signal["status"] == "FAILED",
            "max_favorable_pct": round(favorable, 3),
            "max_adverse_pct": round(adverse, 3),
            "evaluated": datetime.now(timezone.utc).isoformat(),
        })

        del active[signal_id]

    if completed_rows:

        history = pd.concat(
            [history, pd.DataFrame(completed_rows)],
            ignore_index=True,
        )

        history = history.drop_duplicates(
            subset=["signal_id"],
            keep="last",
        )

        save_history(history)

    return history


def performance_summary(history):

    if history.empty:
        return "No completed historical signals yet."

    total = len(history)

    breakout = int(
        (history["status"] == "BREAKOUT").sum()
    )

    failed = int(
        (history["status"] == "FAILED").sum()
    )

    expired = int(
        (history["status"] == "EXPIRED").sum()
    )

    percentage = breakout / total * 100

    return (
        f"Historical sample: {total} completed setups | "
        f"{breakout} successful breakouts ({percentage:.1f}%) | "
        f"{failed} failed breakouts | "
        f"{expired} expired without breakout"
    )
