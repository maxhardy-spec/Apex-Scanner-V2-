"""Signal lifecycle tracking, analog-based timing estimates, and outcome statistics."""
import csv
import json
from pathlib import Path
from datetime import datetime, timezone
import pandas as pd

from apex_config import (
    HISTORY_FILE, STATE_FILE, OUTCOME_HORIZON_BARS,
    HISTORICAL_MIN_MATCHES, FAILED_BREAKOUT_BARS,
)

HISTORY_COLUMNS = [
    "signal_id", "symbol", "signal_time", "signal_price", "score",
    "distance_pct", "atr_pct", "rvol", "status", "breakout_time",
    "breakout_price", "bars_to_breakout", "failed", "max_favorable_pct",
    "max_adverse_pct", "evaluated",
]

def load_state():
    try:
        return json.loads(Path(STATE_FILE).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {"sent": {}, "active_signals": {}, "last_run": None}

def save_state(state):
    Path(STATE_FILE).write_text(json.dumps(state, indent=2, sort_keys=True))

def load_history():
    p = Path(HISTORY_FILE)
    if not p.exists():
        return pd.DataFrame(columns=HISTORY_COLUMNS)
    return pd.read_csv(p)

def save_history(df):
    df.to_csv(HISTORY_FILE, index=False)

def estimate_time_to_breakout(history, score, distance_pct, atr_pct):
    """Median time from comparable past pre-breakout alerts; returns an estimate only."""
    if history.empty or "bars_to_breakout" not in history:
        return None
    h = history.copy()
    h["bars_to_breakout"] = pd.to_numeric(h["bars_to_breakout"], errors="coerce")
    h["score"] = pd.to_numeric(h["score"], errors="coerce")
    h["distance_pct"] = pd.to_numeric(h["distance_pct"], errors="coerce")
    h["atr_pct"] = pd.to_numeric(h["atr_pct"], errors="coerce")
    h = h[
        (h["status"] == "BREAKOUT") &
        (h["failed"].astype(str).str.lower().isin(["false", "0", "nan"])) &
        h["bars_to_breakout"].notna()
    ]
    if h.empty:
        return None
    h = h[
        (h["score"].between(score - 12, score + 12)) &
        ((h["distance_pct"] - distance_pct).abs() <= 1.0) &
        ((h["atr_pct"] - atr_pct).abs() <= max(0.75, atr_pct * 0.5))
    ]
    if len(h) < HISTORICAL_MIN_MATCHES:
        return {"matches": int(len(h)), "median_minutes": None, "range_minutes": None}
    minutes = h["bars_to_breakout"] * 5
    return {
        "matches": int(len(h)),
        "median_minutes": int(minutes.median()),
        "range_minutes": [int(minutes.quantile(0.25)), int(minutes.quantile(0.75))],
    }

def register_signal(state, result):
    signal_id = f'{result["symbol"]}|{result["bar_time"]}'
    active = state.setdefault("active_signals", {})
    if signal_id not in active:
        active[signal_id] = {
            "symbol": result["symbol"],
            "signal_time": result["bar_time"],
            "signal_price": result["price"],
            "score": result["score"],
            "distance_pct": result["distance_pct"],
            "atr_pct": result["atr_pct"],
            "rvol": result["rvol"],
            "status": "PREBREAKOUT",
            "bars_seen": 0,
            "post_signal_closes": [],
            "high_after": result["price"],
            "low_after": result["price"],
        }
    return signal_id

def update_active_signals(state, current_results):
    """Update pending signals and classify confirmed/failed outcomes without look-ahead."""
    history = load_history()
    active = state.setdefault("active_signals", {})
    changed = False
    for signal_id, sig in list(active.items()):
        symbol = sig["symbol"]
        result = current_results.get(symbol)
        if not result:
            continue
        # Only count a new completed bar once.
        if sig.get("last_bar_time") == result["bar_time"]:
            continue
        sig["last_bar_time"] = result["bar_time"]
        sig["bars_seen"] = int(sig.get("bars_seen", 0)) + 1
        price = result["price"]
        sig["high_after"] = max(float(sig["high_after"]), price)
        sig["low_after"] = min(float(sig["low_after"]), price)
        sig.setdefault("post_signal_closes", []).append(price)

        resistance = float(sig.get("resistance", result["resistance"]))
        if price > resistance:
            sig["status"] = "BREAKOUT"
            sig["breakout_time"] = result["bar_time"]
            sig["breakout_price"] = price
            sig["bars_to_breakout"] = sig["bars_seen"]
        elif sig["status"] == "BREAKOUT":
            closes = sig["post_signal_closes"]
            if len(closes) >= FAILED_BREAKOUT_BARS and all(x < resistance for x in closes[-FAILED_BREAKOUT_BARS:]):
                sig["status"] = "FAILED"
                sig["failed"] = True

        if sig["status"] in ("FAILED", "BREAKOUT") or sig["bars_seen"] >= OUTCOME_HORIZON_BARS:
            entry = float(sig["signal_price"])
            favourable = (float(sig["high_after"]) / entry - 1) * 100
            adverse = (float(sig["low_after"]) / entry - 1) * 100
            row = {
                "signal_id": signal_id,
                "symbol": symbol,
                "signal_time": sig["signal_time"],
                "signal_price": entry,
                "score": sig["score"],
                "distance_pct": sig["distance_pct"],
                "atr_pct": sig["atr_pct"],
                "rvol": sig["rvol"],
                "status": sig["status"],
                "breakout_time": sig.get("breakout_time", ""),
                "breakout_price": sig.get("breakout_price", ""),
                "bars_to_breakout": sig.get("bars_to_breakout", ""),
                "failed": bool(sig.get("status") == "FAILED"),
                "max_favorable_pct": round(favourable, 3),
                "max_adverse_pct": round(adverse, 3),
                "evaluated": datetime.now(timezone.utc).isoformat(),
            }
            history = pd.concat([history, pd.DataFrame([row])], ignore_index=True)
            del active[signal_id]
            changed = True
    if changed:
        save_history(history)
    return history

def performance_summary(history):
    if history.empty:
        return "No completed historical signals yet."
    total = len(history)
    breakout = int((history["status"] == "BREAKOUT").sum())
    failed = int((history["status"] == "FAILED").sum())
    pct = breakout / total * 100 if total else 0
    return (
        f"Historical sample: {total} completed setups | "
        f"{breakout} reached breakout ({pct:.1f}%) | {failed} failed"
    )
